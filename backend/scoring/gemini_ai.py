import os
import re
import json
import logging
from functools import lru_cache

logger = logging.getLogger(__name__)

try:
    import google.generativeai as genai
    GEMINI_AVAILABLE = True
except ImportError:
    GEMINI_AVAILABLE = False
    logger.warning("google-generativeai not installed — using rule-based fallback.")

# Best Gemini models ordered by accuracy + speed for structured lead qualification
PRIMARY_MODEL = "gemini-2.5-flash"
BACKUP_MODEL = "gemini-2.5-flash-lite"

_GEMINI_DISABLED = False

# Explicit non-converting / low-intent signals that should not pass as strict Top Leads
STRICT_DISQUALIFIER_PATTERNS = [
    r"\bnot\s+interest(?:ed)?\b",
    r"\bgov(?:ernment|enrment)?\s*uni(?:versity)?\b",
    r"\bapplied\s+for\s+visa\b",
    r"\bnot\s+on\s+wtsp\b",
    r"\bnumber\s+is\s+not\s+on\s+wtsp\b",
    r"\bproblem\s+with\s+the\s+class(?:es)?\s+time\b",
    r"\b(?:only\s+looking\s+for|requested\s+only)\s+details\b",
    r"\balready\s+registered\b",
    r"\bregistered\s+elsewhere\b",
]


def _has_strict_disqualifier(text: str) -> bool:
    if not text:
        return False
    lowered = text.lower()
    return any(re.search(pattern, lowered) for pattern in STRICT_DISQUALIFIER_PATTERNS)


@lru_cache(maxsize=2)
def get_model(model_name: str = PRIMARY_MODEL):
    """Initialise and cache the requested Gemini model."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or not GEMINI_AVAILABLE:
        return None
    genai.configure(api_key=api_key)
    return genai.GenerativeModel(
        model_name=model_name,
        generation_config={
            "temperature": 0.1,
            "response_mime_type": "application/json",
        },
    )


SYSTEM_PROMPT = """
You are an expert lead-qualification analyst for SLT (Sri Lanka Telecom).
Analyse the customer feedback text provided (including English, Sinhala, or Singlish)
and decide whether this is a qualified top lead. Reply ONLY with valid JSON.

SCORING RULES (apply in order, stop at first match):

EDUCATION category
  Score 90  → customer made a payment, paid deposit, admission confirmed at SLT.
  Score 70  → will register, ready to register, intends to apply, transcripts submitted, NVQ/AL
              eligibility with clear course interest, top-up degree interest.
  Score 50  → answered call with specific course interest (CAIT/HND/UH/Hertfordshire), next-intake inquiry,
              callback requested for counselling (ONLY if genuine enrollment intent exists).
  Score 20  → details sent via WhatsApp only, requested only details / just looking for details, or call was not answered.
  Score 0   → not interested, wrong number, job inquiry, school-age student, Masters or Management degree inquiry,
              already applied for government university (gov uni applied), applied for visa / going abroad,
              class time duration conflict, busy / number not on WhatsApp,
              already registered/enrolled elsewhere (other university/course), or already registered at SLT.

BUSINESS category
  Score 90  → payment collected, deposit paid, application submitted, order confirmed, contract signed.
  Score 70  → site survey arranged, visit scheduled, quotation requested, feasibility approved.
  Score 60  → specific enterprise product or wiring requested (DIA, IP-VPN, leased line, PABX, fiber, FTTH, FTTB, LAN/network cabling).
  Score 0   → not interested, technical fault/billing issue, call not answered without response, infrastructure blocker (DP full, FDP pending, no coverage).

BROADBAND category
  Score 90  → payment collected, application submitted, order placed.
  Score 70  → migration requested (copper→fiber), customer ready to connect, feasibility approved.
  Score 60  → fiber/FTTH/PeoTV/5G router/new connection requested.
  Score 0   → not interested, FTTH/line fault, billing issue, call not answered without response, infrastructure blocker (DP full, FDP pending, no fiber, out of coverage).

GLOBAL RULES (all categories)
- If feedback contains BOTH positive AND negative signals → score 25, disposition "Manual Review - Conflicting Evidence", selected false.
- If feedback contains undecided/callback language (call back later, will decide, need to ask family, will inform) WITHOUT a confirmed payment → score 35, disposition "Follow-up Required", selected false.
- If the lead already has the service or registered at another institute, applied for a government university, applied for a visa, or only asked for details without enrollment intent → score 0, selected false.
- If potential_level is "L" or "Rejected" → score 0, selected false (unless confirmed payment).
- Leads with score >= 50 are SELECTED (selected: true).
- Leads with score < 50 are NOT selected (selected: false).
- potential_level "H" adds 10 points ONLY to a non-zero score >= 40.
- potential_level "M" adds 5 points ONLY to a non-zero score >= 45.
- Scores are CLAMPED between 0 and 100.

OUTPUT FORMAT — reply only with this JSON object:
{
  "selected": true or false,
  "score": integer 0-100,
  "reason": "one clear sentence explaining why this lead was selected or excluded",
  "disposition": "Potential Lead" | "Follow-up Required" | "Manual Review - Conflicting Evidence" | "Infrastructure Hold" | "Declined / Not Interested" | "Already completed" | "No feedback evidence"
}
"""


def _invoke_model(model_name: str, user_message: str, combined_feedback: str = "") -> dict:
    model = get_model(model_name)
    if model is None:
        raise RuntimeError("Model unavailable")

    response = model.generate_content(
        [{"role": "user", "parts": [SYSTEM_PROMPT + "\n\n" + user_message]}],
        request_options={"timeout": 6},
    )
    raw = response.text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw)

    data = json.loads(raw)
    required = {"selected", "score", "reason", "disposition"}
    if not required.issubset(data.keys()):
        raise ValueError(f"Missing keys in Gemini response: {data}")

    data["selected"] = bool(data["selected"])
    data["score"] = max(0, min(100, int(data["score"])))

    if _has_strict_disqualifier(combined_feedback):
        data["selected"] = False
        data["score"] = 0
        data["disposition"] = "Declined / Not Interested"
        data["reason"] = "Excluded by strict top-lead filter due to disqualifying or low-intent feedback."

    return data


@lru_cache(maxsize=2048)
def _cached_gemini_call(category: str, sheet_name: str, call_status: str,
                        potential_level: str, potential_course: str, combined_feedback: str) -> dict | None:
    global _GEMINI_DISABLED
    if _GEMINI_DISABLED:
        return None

    user_message = (
        f"Category: {category.upper()}\n"
        f"Sheet / Campaign: {sheet_name}\n"
        f"Call Status: {call_status or 'N/A'}\n"
        f"Potential Level: {potential_level or 'N/A'}\n"
        f"Interested Course: {potential_course or 'N/A'}\n"
        f"Customer Feedback / Remarks:\n{combined_feedback}"
    )

    # 1. Try Primary Model (gemini-2.5-flash)
    try:
        return _invoke_model(PRIMARY_MODEL, user_message, combined_feedback)
    except Exception as primary_exc:
        logger.warning("%s failed (%s) — trying %s", PRIMARY_MODEL, primary_exc, BACKUP_MODEL)

    # 2. Try Fast Backup Model (gemini-2.5-flash-lite)
    try:
        return _invoke_model(BACKUP_MODEL, user_message, combined_feedback)
    except Exception as backup_exc:
        logger.warning("%s also failed (%s) — falling back to rules.", BACKUP_MODEL, backup_exc)
        _GEMINI_DISABLED = True
        logger.warning("Circuit breaker tripped: switching to fast rule engine for remaining rows.")
        return None


def ask_gemini(category: str, feedback: str, extra: str, call_status: str,
               potential_level: str, potential_course: str, sheet_name: str) -> dict | None:
    """Send a single lead to Gemini (Primary -> Lite -> Rule Engine) with caching."""
    if _GEMINI_DISABLED:
        return None

    text_parts = [p.strip() for p in [feedback, extra] if p and str(p).strip()]
    if not text_parts:
        return None

    return _cached_gemini_call(
        category.strip().lower(),
        str(sheet_name or "").strip(),
        str(call_status or "").strip(),
        str(potential_level or "").strip(),
        str(potential_course or "").strip(),
        "\n".join(text_parts),
    )