"""
CRM Payload Mapper — BRD Section 5.0 (BPMS IAP 089).

Builds the exact CRM Contact + Lead payload required by the SLT CRM
Lead Creation API, applying BRD-mandated defaults and LOV values.
"""

import re
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# ── BRD Section 5.0 — LOV / Default Constants ───────────────────────────────
DEFAULT_CITIZENSHIP = "Sri Lankan"
DEFAULT_GENDER = "Not Known"
DEFAULT_TITLE = "Mr"
DEFAULT_CONTACT_TYPE = "Potential Customer"
DEFAULT_LEAD_ID = 1
DEFAULT_LEAD_STATUS = "Qualified"

VALID_GENDERS = {"Male", "Female", "Not Known"}
VALID_PRIORITIES = {"High", "Moderate", "Low"}
VALID_LEAD_SOURCES = {"Facebook", "Instagram", "LinkedIn"}

# ── Sri Lankan phone validation ──────────────────────────────────────────────
_SL_PHONE_RE = re.compile(
    r"^(?:\+?94|0)(?:7[0-9])\d{7}$"
)


def validate_phone(phone: str) -> Optional[str]:
    """Validate and normalise a Sri Lankan mobile number.

    Returns the number in +94... format if valid, else None.
    """
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("94") and len(digits) >= 11:
        candidate = "+" + digits
    elif digits.startswith("0") and len(digits) == 10:
        candidate = "+94" + digits[1:]
    else:
        return None

    if _SL_PHONE_RE.match(candidate):
        return candidate
    return None


def extract_last_name(full_name: str) -> str:
    """Extract the last name token from a full name string.

    BRD BR-06: Customer must provide Last Name.
    Falls back to the full string if only one token.
    """
    parts = (full_name or "").strip().split()
    if not parts:
        return ""
    return parts[-1] if len(parts) > 1 else parts[0]


def derive_priority(score: int) -> str:
    """Map a numeric qualification score to BRD Section 5.0 No.10 priority.

    Thresholds:
        score >= 70  → "High"
        50 <= score < 70  → "Moderate"
        score < 50  → "Low"
    """
    if score >= 70:
        return "High"
    if score >= 50:
        return "Moderate"
    return "Low"


def determine_lead_source(source_hint: str) -> str:
    """Determine the Lead Source LOV value from available source metadata.

    BRD BR-10 / Section 5.0 No.11: Facebook / Instagram / LinkedIn.
    """
    if not source_hint:
        return "Facebook"  # default for Meta webhook leads

    hint = source_hint.strip().lower()
    if "instagram" in hint:
        return "Instagram"
    if "linkedin" in hint:
        return "LinkedIn"
    return "Facebook"


def detect_gender(source_data: dict) -> str:
    """Attempt to detect gender from source lead data.

    BRD BR-07 / Section 5.0 No.04: Default "Not Known" unless reliable data.
    """
    for key in ("gender", "Gender", "sex", "Sex", "MF", "mf"):
        raw = str(source_data.get(key, "")).strip().capitalize()
        if raw in ("Male", "Female"):
            return raw
    return DEFAULT_GENDER


def detect_title(gender: str, source_data: dict) -> str:
    """Derive title from reliable source data or default to 'Mr'.

    BRD BR-07 / Section 5.0 No.05: Populate only from reliable, permitted
    source data; default 'Mr' otherwise.
    """
    for key in ("title", "Title", "MM", "mm", "salutation", "Salutation"):
        raw = str(source_data.get(key, "")).strip()
        if raw in ("Mr", "Mrs", "Ms", "Miss", "Dr"):
            return raw

    # Derive from gender only if explicitly Female
    if gender == "Female":
        return "Ms"
    return DEFAULT_TITLE


def build_crm_payload(
    *,
    phone: str,
    full_name: str,
    description: str = "",
    score: int = 0,
    source_platform: str = "",
    source_data: Optional[dict] = None,
    rtom_area: str = "",
) -> dict:
    """Build the complete CRM Contact + Lead payload per BRD Section 5.0.

    Parameters
    ----------
    phone : str
        Raw customer mobile number.
    full_name : str
        Customer full name.
    description : str
        Enquiry details / AI-enriched description.
    score : int
        Qualification score (0-100).
    source_platform : str
        Originating social media platform hint.
    source_data : dict, optional
        Original lead form data for gender/title extraction.
    rtom_area : str
        Resolved RTOM area for lead assignment.

    Returns
    -------
    dict with keys:
        - "payload": The CRM-ready dict with Contact.* and Lead.* params.
        - "valid": bool — whether all mandatory fields are present.
        - "missing": list[str] — names of missing mandatory fields.
    """
    source_data = source_data or {}

    validated_phone = validate_phone(phone)
    last_name = extract_last_name(full_name)
    gender = detect_gender(source_data)
    title = detect_title(gender, source_data)
    priority = derive_priority(score)
    lead_source = determine_lead_source(source_platform)

    payload = {
        # Contact fields
        "Contact.CellularPhone": validated_phone or "",
        "Contact.Citizenship": DEFAULT_CITIZENSHIP,
        "Contact.LastName": last_name,
        "Contact.MF": gender,
        "Contact.MM": title,
        "Contact.Type": DEFAULT_CONTACT_TYPE,
        # Lead fields
        "Lead.Id": DEFAULT_LEAD_ID,
        "Lead.Description": (description or "").strip() or "Social media lead enquiry",
        "Lead.LeadStatus": DEFAULT_LEAD_STATUS,
        "Lead.SLTLeadPriority": priority,
        "Lead.SLTLeadSource": lead_source,
    }

    # Include RTOM area if available (for lead assignment)
    if rtom_area:
        payload["Lead.RTOMArea"] = rtom_area

    # ── Mandatory field validation (BR-06) ───────────────────────────────
    missing = []
    if not validated_phone:
        missing.append("Contact.CellularPhone")
    if not last_name:
        missing.append("Contact.LastName")

    return {
        "payload": payload,
        "valid": len(missing) == 0,
        "missing": missing,
    }
