"""
CRM Payload Mapper — BRD Section 5.0 (BPMS IAP 089).

Builds the CRM Contact + Lead payload required by the SLT CRM
Lead Creation API (DMS/REST/LeadCreation), applying BRD-mandated
defaults and LOV values.
"""

import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)

# ── BRD Section 5.0 — LOV / Default Constants ───────────────────────────────
DEFAULT_SOA_SOURCE = "OMNI"
DEFAULT_CITIZENSHIP = "Sri Lankan"
DEFAULT_GENDER = "Not Known"
DEFAULT_TITLE = "Mr"
DEFAULT_CONTACT_TYPE = "Potential Customer"
DEFAULT_CREATED_BY = "EAIADMIN"
DEFAULT_LEAD_ID = 1
DEFAULT_LEAD_STATUS = "Unqualified"

VALID_GENDERS = {"Male", "Female", "Not Known"}
VALID_PRIORITIES = {"High", "Moderate", "Low"}
VALID_LEAD_SOURCES = {"Facebook", "Instagram", "LinkedIn", "OMNI"}
VALID_TITLES = {"Mr", "Mrs", "Ms", "Miss", "Dr"}

# ── Sri Lankan phone validation ──────────────────────────────────────────────
_SL_PHONE_RE = re.compile(r"^(?:\+?94|0)(?:7[0-9])\d{7}$")


def validate_phone(phone: str) -> Optional[str]:
    """Validate and normalise a Sri Lankan mobile number.

    Returns the number in +94XXXXXXXXX format if valid, else None.
    """
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("94") and len(digits) == 11:
        candidate = "+" + digits
    elif digits.startswith("0") and len(digits) == 10:
        candidate = "+94" + digits[1:]
    else:
        return None

    if _SL_PHONE_RE.match(candidate):
        return candidate
    return None


def format_crm_phone(validated_phone: Optional[str], local_zero: bool = True) -> str:
    """Format a validated +947XXXXXXXX number for SLT CRM CellularPhone."""
    if not validated_phone:
        return ""
    if local_zero and validated_phone.startswith("+94") and len(validated_phone) == 12:
        return "0" + validated_phone[3:]
    return validated_phone


def extract_other_names(full_name: str) -> str:
    """Extract first/middle name(s) for SLTOtherNames."""
    parts = (full_name or "").strip().split()
    if len(parts) <= 1:
        return parts[0] if parts else ""
    return " ".join(parts[:-1])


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
        score >= 70       -> "High"
        50 <= score < 70  -> "Moderate"
        score < 50        -> "Low"
    """
    if score >= 70:
        return "High"
    if score >= 50:
        return "Moderate"
    return "Low"


def determine_lead_source(source_hint: str) -> str:
    """Determine the Lead Source LOV value from available source metadata.

    BRD BR-10 / Section 5.0 No.11: Facebook / Instagram / LinkedIn,
    falling back to DEFAULT_SOA_SOURCE ("OMNI") if unknown.
    """
    if not source_hint:
        return DEFAULT_SOA_SOURCE

    hint = source_hint.strip().lower()
    if "instagram" in hint:
        return "Instagram"
    if "linkedin" in hint:
        return "LinkedIn"
    if "facebook" in hint:
        return "Facebook"
    return DEFAULT_SOA_SOURCE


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
        raw = str(source_data.get(key, "")).strip().rstrip(".")
        if raw in VALID_TITLES:
            return raw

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
    """Build the SLT DMS/Siebel LeadCreation payload per BRD Section 5.0."""
    source_data = source_data or {}

    validated_phone = validate_phone(phone)
    crm_phone = format_crm_phone(validated_phone, local_zero=True)
    other_names = extract_other_names(full_name)
    last_name = extract_last_name(full_name)
    gender = detect_gender(source_data)
    title = detect_title(gender, source_data)
    priority = derive_priority(score)
    lead_source = determine_lead_source(source_platform)

    clean_desc = (description or "").strip() or "Social media lead enquiry"
    if rtom_area:
        clean_desc = f"{clean_desc} | RTOM: {rtom_area}"

    payload = {
        "SLT_spcContact_spcCreation_spcLead_spcCapture_Input": {
            "Process_spcInstance_spcId": "",
            "Object_spcId": "",
            "ListOfSltContactLead": {
                "Contact": {
                    "SLTSOASource": DEFAULT_SOA_SOURCE,
                    "CellularPhone": crm_phone,
                    "Citizenship": DEFAULT_CITIZENSHIP,
                    "LastName": last_name,
                    "MM": title,
                    "SLTOtherNames": other_names,
                    "SSN": "",
                    "Type": DEFAULT_CONTACT_TYPE,
                    "ListOfLead": {
                        "Lead": {
                            "SLTServiceRTO": rtom_area or "",
                            "Id": DEFAULT_LEAD_ID,
                            "CreatedBy": DEFAULT_CREATED_BY,
                            "Description": clean_desc,
                            "LeadStatus": DEFAULT_LEAD_STATUS,
                            "SLTLeadPriority": priority,
                            "SLTLeadSource": lead_source,
                        }
                    },
                }
            },
            "Siebel_spcOperation_spcObject_spcId": "",
            "_sblesc_lstValue_grt": "",
            "Error_spcCode": "",
            "Error_spcMessage": "",
        }
    }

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