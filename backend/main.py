"""SLT Excel & Social Lead Qualification API — Modular Architecture.

Updated for BRD BPMS IAP 089 / BPMS IET 060:
- POST /api/webhook/facebook, /instagram, /linkedin, /social — background queue + Meta Graph API leadgen_id lookup + SQLite persistence
- GET  /api/webhook/leads & /api/webhook/social/leads — SQLite retrieval per platform with timestamps
- Excel uploads & social leads → auto-qualified (feedback filtering bypassed) → RTOM lookup → CRM payload → duplicate check → CRM creation
"""

import asyncio
import datetime
import json
import logging
import os
import re
import sys
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from typing import Annotated, Optional

# ── Load backend/.env BEFORE importing engine / scoring modules ──────────────
_BASE_DIR = Path(__file__).resolve().parent
for _candidate in (_BASE_DIR / ".env", _BASE_DIR.parent / ".env"):
    if _candidate.exists():
        for _line in _candidate.read_text(encoding="utf-8").splitlines():
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _, _v = _line.partition("=")
                os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))
        break

from dotenv import load_dotenv
load_dotenv(_BASE_DIR / ".env", override=True)

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from openpyxl import Workbook
from openpyxl.reader.excel import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, str(_BASE_DIR))
from engine import _GEMINI_AVAILABLE, _get_model
from parsers import (
    parse_broadband_sheet,
    parse_business_sheet,
    parse_education_sheet,
)
from parsers.common import (
    as_text,
    excel_col,
    first,
)

# ── BRD integration modules ─────────────────────────────────────────────────
from crm_mapper import build_crm_payload, derive_priority
from integrations import get_rtom_client, get_crm_client
from dedup import get_dedup_store
from social_db import (
    init_social_db,
    save_social_lead,
    list_social_leads,
    get_social_counts,
    normalize_platform,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="SLT Lead Qualifier", version="2.0.0")

# ── Background Queue State for Social Webhooks ──────────────────────────────
SOCIAL_PENDING_QUEUE: list[dict] = []
_SOCIAL_WORKER_STARTED: bool = False


def _fetch_meta_lead_details(leadgen_id: str) -> dict:
    """Fetch full customer details from Meta Graph API using leadgen_id + META_PAGE_ACCESS_TOKEN."""
    token = os.environ.get("META_PAGE_ACCESS_TOKEN", "").strip()
    version = os.environ.get("META_GRAPH_VERSION", "v21.0").strip() or "v21.0"
    if not leadgen_id or not token:
        return {}

    url = (
        f"https://graph.facebook.com/{version}/"
        f"{urllib.parse.quote(leadgen_id)}?access_token={urllib.parse.quote(token)}"
    )
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        fields: dict[str, str] = {}
        for item in data.get("field_data", []):
            fname = str(item.get("name", "")).strip().lower()
            vals = item.get("values") or []
            if fname and vals:
                fields[fname] = str(vals[0]).strip()

        return {
            "name": fields.get("full_name") or fields.get("name") or "",
            "phone": fields.get("phone_number") or fields.get("phone") or "",
            "email": fields.get("email") or "",
            "city": fields.get("city") or fields.get("town") or fields.get("district") or "",
            "feedback": (
                fields.get("feedback")
                or fields.get("message")
                or fields.get("enquiry")
                or fields.get("comments")
                or ""
            ),
            "category": fields.get("category") or "",
            "created_time": str(data.get("created_time", "")),
        }
    except Exception as exc:
        logger.warning("Failed to fetch Meta lead %s from Graph API: %s", leadgen_id, exc)
        return {}


async def _social_background_worker(interval_seconds: int = 10):
    """Background worker that drains queued social leads, enriches Meta leadgen_id via Graph API,
    auto-qualifies leads without feedback filtering, stores them in SQLite, and creates CRM records.
    """
    while True:
        try:
            while SOCIAL_PENDING_QUEUE:
                lead = SOCIAL_PENDING_QUEUE.pop(0)

                leadgen_id = str(lead.get("leadgen_id") or "").strip()
                if leadgen_id and (not lead.get("name") or not lead.get("phone")):
                    fetched = await asyncio.to_thread(_fetch_meta_lead_details, leadgen_id)
                    for k in ("name", "phone", "email", "city", "feedback", "category", "created_time"):
                        if not lead.get(k) and fetched.get(k):
                            lead[k] = fetched[k]

                result = await asyncio.to_thread(_process_single_lead, lead)
                save_social_lead(result)
        except Exception as exc:
            logger.error("Social background worker error: %s", exc)

        await asyncio.sleep(interval_seconds)


@app.on_event("startup")
async def _startup_init():
    """Initialize SQLite DB, log config, and start the social background worker."""
    global _SOCIAL_WORKER_STARTED
    init_social_db()

    import logging as _log
    _log.getLogger("startup").warning(
        "SQLite DB initialized | META_TOKEN_SET=%s | SMTP HOST=%s PORT=%s USER=%s FROM=%s TO=%s",
        bool(os.environ.get("META_PAGE_ACCESS_TOKEN", "").strip()),
        os.environ.get("SMTP_HOST", "(empty)"),
        os.environ.get("SMTP_PORT", "587"),
        os.environ.get("SMTP_USER", "(empty)"),
        os.environ.get("SMTP_FROM", "(empty)"),
        os.environ.get("NOTIFICATION_EMAIL_TO", "(empty)"),
    )

    if not _SOCIAL_WORKER_STARTED:
        _SOCIAL_WORKER_STARTED = True
        asyncio.create_task(_social_background_worker(interval_seconds=10))


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5175",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

PARSERS = {
    "education": parse_education_sheet,
    "business": parse_business_sheet,
    "broadband": parse_broadband_sheet,
}
MAX_BYTES = 15 * 1024 * 1024
RESULTS = {}


# ═════════════════════════════════════════════════════════════════════════════
# Excel Analysis Flow — Auto-Qualify All Uploaded Leads (No Feedback Check)
# ═════════════════════════════════════════════════════════════════════════════

def _parse_single_sheet(content: bytes, sheet_name: str, category: str) -> tuple[str, list[dict], str | None]:
    """Open an isolated read-only workbook handle per worker thread for safe parallel parsing."""
    wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    try:
        ws = wb[sheet_name]
        rows = PARSERS[category](ws)
        return sheet_name, rows, None
    except ValueError as exc:
        return sheet_name, [], f"{sheet_name}: {exc}"
    finally:
        wb.close()


def extract_lead_city(record: dict, sheet_name: str = "") -> str:
    """Extract city or location from a lead record or sheet name."""
    orig = record.get("original", {}) if isinstance(record.get("original"), dict) else record
    cand = first(
        orig,
        [
            "city", "town", "location", "area", "district", "address",
            "select_your_nearest_slt-mobitel_branch:", "branch",
            "nearest_slt_teleshop_regional_office", "teleshop",
            "regional_office", "center", "centre", "region"
        ]
    )
    if cand:
        cand_str = as_text(cand)
        clean = re.sub(r"(?i)\b(region|teleshop|branch|office|centre|center)\b", "", cand_str).strip(" ,-")
        if clean:
            return clean

    if sheet_name:
        clean_sheet = re.sub(r"(?i)\b(region|teleshop|branch|office|top leads|sheet)\b", "", sheet_name).strip(" ,-")
        if clean_sheet:
            return clean_sheet

    return ""


def process_crm_for_leads(leads: list[dict], category: str) -> None:
    """Run RTOM lookup and CRM creation pipeline for all uploaded Excel leads (all qualified)."""
    rtom_client = get_rtom_client()
    crm_client = get_crm_client()
    dedup = get_dedup_store()

    for r in leads:
        r["selected"] = True
        r["qualified"] = True
        r["feedback"] = ""
        if not r.get("score") or r.get("score", 0) < 60:
            r["score"] = 75
        r["disposition"] = "Qualified Lead"
        r["reason"] = "Qualified from Excel campaign upload"
        r["priority"] = derive_priority(r.get("score", 75))

        city = extract_lead_city(r, r.get("sheet", ""))
        r["city"] = city
        rtom_area = rtom_client.lookup(city) if city else None

        if not rtom_area:
            r["rtom_area"] = None
            r["crm_status"] = "Not Created — RTOM Unmapped"
            r["crm_lead_id"] = None
            r["crm_reference"] = None
            r["crm_message"] = f"City '{city or 'Unknown'}' has no RTOM area mapping (Section 6.0)"
            continue

        r["rtom_area"] = rtom_area

        lead_ident = {
            "name": r.get("name", ""),
            "phone": r.get("phone", ""),
            "email": r.get("email", ""),
            "city": city,
        }
        if dedup.is_duplicate(lead_ident):
            existing = dedup.get_existing(lead_ident)
            prev_outcome = existing.get("outcome", {}) if existing else {}
            ref = prev_outcome.get("lead_reference")
            r["crm_status"] = "Skipped — Duplicate"
            r["crm_lead_id"] = ref
            r["crm_reference"] = ref
            r["crm_message"] = "Lead already processed (BR-12 duplicate prevention)"
            continue

        crm_payload_res = build_crm_payload(
            phone=r.get("phone", ""),
            full_name=r.get("name", ""),
            description=f"Qualified lead from {category} campaign ({r.get('sheet', '')}).",
            score=r.get("score", 75),
            source_platform="Excel Upload",
            source_data=r.get("original", {}),
            rtom_area=rtom_area,
        )

        if not crm_payload_res["valid"]:
            r["crm_status"] = "Not Created — Missing Mandatory Fields"
            r["crm_lead_id"] = None
            r["crm_reference"] = None
            r["crm_message"] = f"Missing mandatory CRM fields: {', '.join(crm_payload_res['missing'])}"
            dedup.register(lead_ident, {"status": "exception", "lead_reference": None})
            continue

        creation = crm_client.create_lead(crm_payload_res["payload"])
        if creation.get("success"):
            ref = creation.get("lead_reference")
            r["crm_status"] = "Created in CRM"
            r["crm_lead_id"] = ref
            r["crm_reference"] = ref
            r["crm_message"] = f"CRM lead created successfully (Ref: {ref})"
            dedup.register(lead_ident, {"status": "created", "lead_reference": ref})
        else:
            r["crm_status"] = "CRM Creation Failed"
            r["crm_lead_id"] = None
            r["crm_reference"] = None
            r["crm_message"] = f"CRM creation failed: {creation.get('error')}"
            dedup.register(lead_ident, {"status": "crm_failure", "lead_reference": None})


def analyze(content: bytes, category: str) -> dict:
    try:
        book = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise HTTPException(422, f"Cannot read workbook: {exc}")

    sheet_names = [ws.title for ws in book.worksheets]
    book.close()

    all_rows = []
    warnings = []

    regional_exists = any(
        title.strip().lower() != "master list" for title in sheet_names
    )

    target_sheets = []
    for title in sheet_names:
        if (
            category == "business"
            and regional_exists
            and title.strip().lower() == "master list"
        ):
            warnings.append("Business Master List skipped to prevent duplicates.")
            continue
        target_sheets.append(title)

    if target_sheets:
        workers = min(4, len(target_sheets))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(_parse_single_sheet, content, title, category)
                for title in target_sheets
            ]
            for future in futures:
                _, rows, warn = future.result()
                if warn:
                    warnings.append(warn)
                all_rows.extend(rows)

    if not all_rows:
        raise HTTPException(
            422,
            "No recognized customer rows found. Check category and Excel headers.",
        )

    uniques = {}
    for record in all_rows:
        record["selected"] = True
        record["qualified"] = True
        record["feedback"] = ""
        if not record.get("score") or record.get("score", 0) < 60:
            record["score"] = 75
        record["disposition"] = "Qualified Lead"
        record["reason"] = "Qualified from Excel campaign upload"

        key = (record["sheet"], record["key"]) if category == "education" else record["key"]
        if key not in uniques:
            uniques[key] = record

    selected = list(uniques.values())
    selected.sort(key=lambda r: r["score"], reverse=True)

    process_crm_for_leads(selected, category)

    return {
        "records": selected,
        "total_rows": len(all_rows),
        "unique_rows": len(selected),
        "excluded_rows": 0,
        "warnings": warnings,
    }


def safe_excel_value(value):
    text = as_text(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def build_export(result):
    wb = Workbook()
    wb.remove(wb.active)

    grouped = {}
    for item in result["records"]:
        grouped.setdefault(item["sheet"], []).append(item)

    for sheet_name, group in grouped.items():
        title = (sheet_name[:22] + " - Leads")[:31]
        ws = wb.create_sheet(title=title)

        headers = [
            "Name",
            "Phone Number",
            "City",
            "Priority",
        ]
        ws.append(headers)

        for item in group:
            priority = item.get("priority") or derive_priority(item.get("score", 75))
            city = item.get("city") or extract_lead_city(item, item.get("sheet", "")) or "—"
            values = [
                item.get("name", "Unknown"),
                item.get("phone", "—"),
                city,
                priority,
            ]
            ws.append([safe_excel_value(v) for v in values])

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        for cell in ws[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = PatternFill("solid", fgColor="163A5F")
            cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")

        widths = {1: 30, 2: 22, 3: 24, 4: 18}
        for col_idx, width in widths.items():
            ws.column_dimensions[excel_col(col_idx)].width = width

        for row in ws.iter_rows(min_row=2):
            row[0].alignment = Alignment(wrap_text=True, vertical="top")
            row[1].number_format = "@"
            row[2].alignment = Alignment(wrap_text=True, vertical="top")
            row[3].alignment = Alignment(wrap_text=True, vertical="top")
            ws.row_dimensions[row[0].row].height = 28

    if not grouped:
        ws = wb.create_sheet("Leads")
        ws.append(["Name", "Phone Number", "City", "Priority"])
        ws.append(["No valid lead rows found", "—", "—", "—"])

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


# ═════════════════════════════════════════════════════════════════════════════
# API Endpoints
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/api/health")
def health():
    gemini_key_set = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    gemini_sdk_ok = _GEMINI_AVAILABLE
    gemini_model_ok = _get_model() is not None
    rtom_client = get_rtom_client()
    crm_client = get_crm_client()
    counts = get_social_counts()
    return {
        "ok": True,
        "categories": sorted(PARSERS.keys()),
        "ai_engine": {
            "sdk_installed": gemini_sdk_ok,
            "api_key_set": gemini_key_set,
            "ready": gemini_model_ok,
            "model": "gemini-3.0-flash" if gemini_model_ok else None,
            "fallback": "rule-based engine active" if not gemini_model_ok else None,
        },
        "crm_integration": {
            "rtom_mock_mode": rtom_client.mock_mode,
            "crm_mock_mode": crm_client.mock_mode,
        },
        "meta_graph_token_set": bool(os.environ.get("META_PAGE_ACCESS_TOKEN", "").strip()),
        "dedup_entries": get_dedup_store().size,
        "social_db_counts": counts,
        "pending_queue": len(SOCIAL_PENDING_QUEUE),
    }


def _enqueue_social_payload(payload: dict, forced_source: str | None = None) -> dict:
    """Extract incoming social leads, stamp arrival time, and queue for background processing."""
    leads = _extract_webhook_leads(payload)
    arrival_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    queued_count = 0

    for ld in leads:
        src = forced_source or ld.get("source") or ld.get("platform") or "Facebook"
        ld["source"] = normalize_platform(src)
        ld["received_at"] = arrival_ts
        SOCIAL_PENDING_QUEUE.append(ld)
        queued_count += 1

    return {
        "status": "queued",
        "queued": queued_count,
        "pending_queue_size": len(SOCIAL_PENDING_QUEUE),
        "received_at": arrival_ts,
    }


# ── Meta Facebook Webhook Verification & Intake ─────────────────────────────
@app.get("/api/webhook/facebook")
async def verify_facebook_webhook(
    mode: str = Query(None, alias="hub.mode"),
    token: str = Query(None, alias="hub.verify_token"),
    challenge: str = Query(None, alias="hub.challenge")
):
    expected = os.environ.get("FACEBOOK_VERIFY_TOKEN", "slt_secure_verify_token")
    if mode == "subscribe" and token == expected:
        return PlainTextResponse(challenge)
    raise HTTPException(status_code=403, detail="Verification token mismatch")


@app.post("/api/webhook/facebook")
def process_facebook_webhook(payload: dict):
    """Queue incoming Facebook lead(s) for Graph API enrichment, auto-qualification & SQLite storage."""
    return _enqueue_social_payload(payload, forced_source="Facebook")


def _extract_webhook_leads(payload: dict) -> list[dict]:
    """Normalise a Meta/Social webhook payload into a list of lead dicts,
    filtering Meta webhook entries strictly by OFFICIAL_SLT_PAGE_ID when set.
    """
    leads = []

    if "entry" in payload:
        meta_obj = str(payload.get("object", "")).strip().lower()
        default_meta_src = "Instagram" if "insta" in meta_obj else "Facebook"
        expected_page_id = os.environ.get("OFFICIAL_SLT_PAGE_ID", "").strip()

        for entry in payload.get("entry", []):
            page_id = str(entry.get("id", "")).strip()

            # Filter strictly by Official SLT Facebook Page ID when configured
            if expected_page_id:
                if not page_id or page_id != expected_page_id:
                    logger.info(
                        "Ignored webhook entry for page_id=%s (expected OFFICIAL_SLT_PAGE_ID=%s)",
                        page_id,
                        expected_page_id,
                    )
                    continue

            for change in entry.get("changes", []):
                value = change.get("value", {})
                fd = value.get("form_data", {}) if isinstance(value.get("form_data"), dict) else {}
                leads.append({
                    "leadgen_id": str(value.get("leadgen_id", "")),
                    "form_id": str(value.get("form_id", "")),
                    "ad_id": str(value.get("ad_id", "")),
                    "page_id": page_id,
                    "created_time": str(value.get("created_time", "")),
                    "name": value.get("full_name") or value.get("name") or fd.get("full_name") or fd.get("name", ""),
                    "phone": value.get("phone_number") or value.get("phone") or fd.get("phone_number") or fd.get("phone", ""),
                    "email": value.get("email") or fd.get("email", ""),
                    "city": value.get("city") or fd.get("city", ""),
                    "feedback": value.get("feedback") or value.get("message") or fd.get("feedback") or fd.get("notes") or fd.get("message", ""),
                    "source": default_meta_src,
                    "category": value.get("category") or fd.get("category", "broadband"),
                    "gender": value.get("gender") or fd.get("gender", ""),
                })
    elif isinstance(payload, dict) and not payload.get("entry"):
        raw_list = (
            payload.get("leads", [payload])
            if "leads" not in payload or not isinstance(payload.get("leads"), list)
            else payload["leads"]
        )
        if not isinstance(raw_list, list):
            raw_list = [raw_list]
        for item in raw_list:
            leads.append({
                "leadgen_id": str(item.get("leadgen_id", item.get("id", ""))),
                "form_id": str(item.get("form_id", "")),
                "ad_id": str(item.get("ad_id", "")),
                "page_id": str(item.get("page_id", "")),
                "created_time": str(item.get("created_time", item.get("created_at", ""))),
                "name": item.get("full_name", item.get("name", "")),
                "phone": item.get("phone_number", item.get("phone", "")),
                "email": item.get("email", ""),
                "city": item.get("city", ""),
                "feedback": item.get("feedback", item.get("message", "")),
                "source": item.get("source", item.get("platform", "Facebook")),
                "category": item.get("category", "broadband"),
                "gender": item.get("gender", ""),
            })

    return leads


def _process_single_lead(lead: dict, defer_unqualified_email: bool = False) -> dict:
    """Auto-qualify incoming social leads without filtering by feedback and run CRM pipeline."""
    dedup = get_dedup_store()
    lead_id = lead.get("leadgen_id", "") or str(uuid.uuid4())
    received_at = lead.get("received_at") or datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    base_result = {
        "leadgen_id": lead_id,
        "name": lead.get("name", "Unknown"),
        "phone": lead.get("phone", ""),
        "email": lead.get("email", ""),
        "city": lead.get("city", ""),
        "source": normalize_platform(lead.get("source", "Facebook")),
        "category": lead.get("category", "broadband"),
        "feedback": lead.get("feedback", ""),
        "received_at": received_at,
    }

    # ── Duplicate check BEFORE CRM creation ──────────────────────────────
    if dedup.is_duplicate(lead):
        existing = dedup.get_existing(lead)
        prev_ref = existing.get("outcome", {}).get("lead_reference") if existing else None
        return {
            **base_result,
            "status": "duplicate",
            "crm_status": "Skipped — Duplicate",
            "message": "Lead already processed (duplicate prevention — BR-12)",
            "previous_outcome": existing.get("outcome", {}) if existing else {},
            "qualified": True,
            "score": 75,
            "priority": derive_priority(75),
            "disposition": "Qualified Lead",
            "reason": "Qualified automatically from social intake (feedback filter bypassed)",
            "rtom_area": None,
            "crm_reference": prev_ref,
            "crm_lead_id": prev_ref,
        }

    # ── Auto-qualify every social lead without feedback filtering ─────────
    score = 75
    priority = derive_priority(score)
    reason = "Qualified automatically from social intake (feedback filter bypassed)"
    disposition = "Qualified Lead"

    base_result["score"] = score
    base_result["reason"] = reason
    base_result["disposition"] = disposition
    base_result["priority"] = priority
    base_result["qualified"] = True

    # ── RTOM Area Lookup ─────────────────────────────────────────────────
    city = (lead.get("city") or "").strip()
    rtom_client = get_rtom_client()
    rtom_area = rtom_client.lookup(city) if city else None

    if not rtom_area:
        outcome = {
            "status": "exception",
            "exception": "RTOM area unmapped",
            "lead_reference": None,
        }
        dedup.register(lead, outcome)

        return {
            **base_result,
            "status": "qualified",
            "crm_status": "Not Created — RTOM Unmapped",
            "message": f"City '{city or 'Unknown'}' has no RTOM area mapping. "
                       "Cannot create incomplete CRM lead (Section 6.0).",
            "rtom_area": None,
            "crm_reference": None,
            "crm_lead_id": None,
        }

    base_result["rtom_area"] = rtom_area

    # ── Build CRM payload ────────────────────────────────────────────────
    crm_result = build_crm_payload(
        phone=lead.get("phone", ""),
        full_name=lead.get("name", ""),
        description=f"Qualified lead from {base_result['source']}.",
        score=score,
        source_platform=base_result["source"],
        source_data=lead,
        rtom_area=rtom_area,
    )

    if not crm_result["valid"]:
        outcome = {
            "status": "exception",
            "exception": f"Missing mandatory CRM fields: {crm_result['missing']}",
            "lead_reference": None,
        }
        dedup.register(lead, outcome)

        return {
            **base_result,
            "status": "qualified",
            "crm_status": "Not Created — Missing Mandatory Fields",
            "message": f"Missing mandatory CRM fields: {', '.join(crm_result['missing'])}",
            "rtom_area": rtom_area,
            "crm_reference": None,
            "crm_lead_id": None,
        }

    # ── Create CRM Lead ──────────────────────────────────────────────────
    crm_client = get_crm_client()
    creation_result = crm_client.create_lead(crm_result["payload"])

    outcome = {
        "status": "created" if creation_result["success"] else "crm_failure",
        "lead_reference": creation_result.get("lead_reference"),
        "crm_response": creation_result.get("crm_response"),
        "error": creation_result.get("error"),
    }
    dedup.register(lead, outcome)

    if creation_result["success"]:
        return {
            **base_result,
            "status": "created",
            "crm_status": "Created in CRM",
            "message": f"CRM lead created successfully (Ref: {creation_result.get('lead_reference', 'N/A')})",
            "rtom_area": rtom_area,
            "crm_reference": creation_result.get("lead_reference"),
            "crm_lead_id": creation_result.get("lead_reference"),
            "crm_payload": crm_result["payload"],
        }

    return {
        **base_result,
        "status": "crm_failure",
        "crm_status": "CRM Creation Failed",
        "message": f"CRM lead creation failed: {creation_result.get('error', 'Unknown error')}",
        "rtom_area": rtom_area,
        "crm_reference": None,
        "crm_lead_id": None,
        "crm_error": creation_result.get("error"),
    }


# ── Instagram Webhook ───────────────────────────────────────────────────────
@app.get("/api/webhook/instagram")
async def verify_instagram_webhook(
    mode: str = Query(None, alias="hub.mode"),
    token: str = Query(None, alias="hub.verify_token"),
    challenge: str = Query(None, alias="hub.challenge"),
):
    expected = os.environ.get("INSTAGRAM_VERIFY_TOKEN", "slt_instagram_verify_token")
    if mode == "subscribe" and token == expected:
        return PlainTextResponse(challenge)
    raise HTTPException(status_code=403, detail="Verification token mismatch")


@app.post("/api/webhook/instagram")
def process_instagram_webhook(payload: dict):
    """Queue incoming Instagram lead(s) for Graph API enrichment, auto-qualification & SQLite storage."""
    return _enqueue_social_payload(payload, forced_source="Instagram")


# ── LinkedIn Ingest ─────────────────────────────────────────────────────────
@app.post("/api/webhook/linkedin")
def process_linkedin_webhook(
    payload: dict,
    authorization: Optional[str] = Header(None),
    api_key: Optional[str] = Query(None),
):
    """Queue incoming LinkedIn lead(s) for auto-qualification & SQLite storage."""
    expected_key = os.environ.get("LINKEDIN_INGEST_API_KEY", "").strip()
    if expected_key:
        provided = (api_key or "").strip()
        if authorization and authorization.startswith("Bearer "):
            provided = authorization[7:].strip()
        if provided != expected_key:
            raise HTTPException(status_code=403, detail="Invalid LinkedIn ingest API key")

    return _enqueue_social_payload(payload, forced_source="LinkedIn")


# ── Unified Social Intake ───────────────────────────────────────────────────
@app.post("/api/webhook/social")
def process_unified_social_webhook(payload: dict):
    """Accept leads from Facebook, Instagram, or LinkedIn into the background queue."""
    return _enqueue_social_payload(payload, forced_source=None)


# ── Retrieve SQLite-stored social leads (for Facebook/Instagram/LinkedIn tabs) ──
@app.get("/api/webhook/facebook/leads")
def get_facebook_webhook_leads():
    leads = list_social_leads(source="Facebook")
    return {"leads": leads, "count": len(leads), "counts": get_social_counts()}


@app.get("/api/webhook/leads")
@app.get("/api/webhook/social/leads")
def get_all_webhook_leads(source: Optional[str] = Query(None)):
    """Return SQLite-stored social leads with timestamps and per-platform counts."""
    leads = list_social_leads(source=source)
    counts = get_social_counts()
    return {
        "leads": leads,
        "count": len(leads),
        "counts": counts,
        "queued_count": len(SOCIAL_PENDING_QUEUE),
        "unqualified_emailed_count": 0,
        "worker_active": _SOCIAL_WORKER_STARTED,
    }


# ── Existing Excel endpoints ────────────────────────────────────────────────

@app.post("/api/analyze")
def analyze_file(
    category: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
):
    if category not in PARSERS:
        raise HTTPException(400, "Select Education, Business, or Broadband")

    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(400, "Please upload an .xlsx Excel file")

    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "File too large; maximum is 15 MB")

    result = analyze(content, category)

    token = str(uuid.uuid4())
    RESULTS[token] = result
    if len(RESULTS) > 15:
        del RESULTS[next(iter(RESULTS))]

    return {
        "analysis_id": token,
        "category": category,
        "total_rows": result["total_rows"],
        "unique_rows": result["unique_rows"],
        "top_leads": len(result["records"]),
        "excluded_rows": 0,
        "warnings": result["warnings"],
        "rows": [
            {
                "sheet": r["sheet"],
                "row": r["row"],
                "score": r["score"],
                "name": r["name"],
                "phone": r["phone"],
                "qualified": True,
                "reason": r["reason"],
                "disposition": r["disposition"],
                "priority": r.get("priority") or derive_priority(r["score"]),
                "rtom_area": r.get("rtom_area"),
                "crm_status": r.get("crm_status"),
                "crm_lead_id": r.get("crm_lead_id") or r.get("crm_reference"),
                "crm_reference": r.get("crm_reference") or r.get("crm_lead_id"),
                "original": {
                    k: v for k, v in r["original"].items()
                    if "feedback" not in str(k).lower()
                },
            }
            for r in result["records"]
        ],
    }


@app.get("/api/export/{analysis_id}")
def export(analysis_id: str):
    result = RESULTS.get(analysis_id)
    if result is None:
        raise HTTPException(404, "Analysis expired. Upload the file again.")

    return StreamingResponse(
        build_export(result),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="SLT_Top_Leads.xlsx"'},
    )