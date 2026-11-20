"""SLT Excel Lead Qualification API - Modular Architecture."""

import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from typing import Annotated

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
load_dotenv(_BASE_DIR / ".env")

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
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
from parsers.common import as_text, excel_col

app = FastAPI(title="SLT Lead Qualifier", version="1.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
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
        key = (record["sheet"], record["key"]) if category == "education" else record["key"]
        previous = uniques.get(key)

        if previous is None or (
            int(record["selected"]),
            record["score"],
            len(record["feedback"]),
        ) > (
            int(previous["selected"]),
            previous["score"],
            len(previous["feedback"]),
        ):
            uniques[key] = record

    items = list(uniques.values())
    selected = [r for r in items if r["selected"]]
    selected.sort(key=lambda r: r["score"], reverse=True)

    return {
        "records": selected,
        "total_rows": len(all_rows),
        "unique_rows": len(items),
        "excluded_rows": len(items) - len(selected),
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
        title = (sheet_name[:19] + " - Top Leads")[:31]
        ws = wb.create_sheet(title=title)

        original_headers = []
        for item in group:
            for h in item["original"].keys():
                if h not in original_headers:
                    original_headers.append(h)

        front_headers = [
            "Student / Customer Name",
            "Phone Number",
            "Why Top Lead?",
            "Disposition",
            "Original Feedback",
            "Source Row",
        ]

        headers = front_headers + original_headers
        ws.append(headers)

        for item in group:
            values = [
                item["name"],
                item["phone"],
                item["reason"],
                item.get("disposition", "Potential Lead"),
                item["feedback"],
                item["row"],
            ]
            values += [item["original"].get(h, "") for h in original_headers]
            ws.append([safe_excel_value(v) for v in values])

        ws.freeze_panes = "C2"
        ws.auto_filter.ref = ws.dimensions

        for cell in ws[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = PatternFill("solid", fgColor="163A5F")
            cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")

        widths = {1: 30, 2: 22, 3: 65, 4: 25, 5: 70, 6: 14}
        for index, header in enumerate(headers, 1):
            width = widths.get(index, min(36, max(15, len(header) + 3)))
            ws.column_dimensions[excel_col(index)].width = width

        for row in ws.iter_rows(min_row=2):
            row[0].alignment = Alignment(wrap_text=True, vertical="top")
            row[1].number_format = "@"
            row[2].alignment = Alignment(wrap_text=True, vertical="top")
            row[3].alignment = Alignment(wrap_text=True, vertical="top")
            ws.row_dimensions[row[0].row].height = 45

    if not grouped:
        ws = wb.create_sheet("Top Leads")
        ws.append(["Result"])
        ws.append(["No leads met the evidence-based selection rules."])

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


@app.get("/api/health")
def health():
    gemini_key_set = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    gemini_sdk_ok = _GEMINI_AVAILABLE
    gemini_model_ok = _get_model() is not None
    return {
        "ok": True,
        "categories": sorted(PARSERS.keys()),
        "ai_engine": {
            "sdk_installed": gemini_sdk_ok,
            "api_key_set": gemini_key_set,
            "ready": gemini_model_ok,
            "model": "gemini-2.5-flash" if gemini_model_ok else None,
            "fallback": "rule-based engine active" if not gemini_model_ok else None,
        },
    }


# ── Meta Facebook Webhook Verification Endpoint ─────────────────────────────
@app.get("/api/webhook/facebook")
async def verify_facebook_webhook(
    mode: str = Query(None, alias="hub.mode"),
    token: str = Query(None, alias="hub.verify_token"),
    challenge: str = Query(None, alias="hub.challenge")
):
    if mode == "subscribe" and token == "slt_secure_verify_token":
        return PlainTextResponse(challenge)
    raise HTTPException(status_code=403, detail="Verification token mismatch")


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
        "excluded_rows": result["excluded_rows"],
        "warnings": result["warnings"],
        "rows": [
            {
                "sheet": r["sheet"],
                "row": r["row"],
                "score": r["score"],
                "name": r["name"],
                "phone": r["phone"],
                "reason": r["reason"],
                "disposition": r["disposition"],
                "original": r["original"],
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