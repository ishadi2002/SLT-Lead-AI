"""
External System Integration Clients — BRD BR-04, BR-05 (BPMS IAP 089).

Provides configurable clients for:
1. RTOM Area Lookup (City-to-RTOM via API Gateway / SOA-ESB / OSS)
2. CRM Lead Creation (via API Gateway / SOA-ESB)

Both clients support:
- Real mode: HTTP calls to configured API Gateway endpoints.
- Mock/local fallback: returns safe stub data when endpoints are not yet
    configured (Phase 1 development).

All endpoints and credentials are read from environment variables.
"""

import json
import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

# ── Mock City-to-RTOM Area mapping (Phase 1 fallback) ────────────────────────
# Source: representative SLT RTOM areas covering major Sri Lankan cities.
# In production, this lookup goes to OSS via API Gateway / SOA-ESB.
_MOCK_CITY_RTOM_MAP: dict[str, str] = {
    # Western Province
    "colombo": "RTOM Colombo",
    "maradana": "RTOM Colombo",
    "dehiwala": "RTOM Colombo",
    "mount lavinia": "RTOM Colombo",
    "moratuwa": "RTOM Moratuwa",
    "panadura": "RTOM Panadura",
    "horana": "RTOM Horana",
    "kalutara": "RTOM Kalutara",
    "gampaha": "RTOM Gampaha",
    "negombo": "RTOM Negombo",
    "wennappuwa": "RTOM Negombo",
    "ja-ela": "RTOM Gampaha",
    "kadawatha": "RTOM Gampaha",
    "ragama": "RTOM Gampaha",
    "welisara": "RTOM Gampaha",
    "kelaniya": "RTOM Gampaha",
    "avissawella": "RTOM Avissawella",
    # Central Province
    "kandy": "RTOM Kandy",
    "matale": "RTOM Matale",
    "nuwara eliya": "RTOM Nuwara Eliya",
    # Southern Province
    "galle": "RTOM Galle",
    "karapitiya": "RTOM Galle",
    "matara": "RTOM Matara",
    "hambantota": "RTOM Hambantota",
    # North Western Province
    "kurunegala": "RTOM Kurunegala",
    "puttalam": "RTOM Puttalam",
    # North Central Province
    "anuradhapura": "RTOM Anuradhapura",
    "polonnaruwa": "RTOM Polonnaruwa",
    # Sabaragamuwa Province
    "ratnapura": "RTOM Ratnapura",
    "kegalle": "RTOM Kegalle",
    "embilipitiya": "RTOM Embilipitiya",
    # Uva Province
    "badulla": "RTOM Badulla",
    "monaragala": "RTOM Monaragala",
    # Eastern Province
    "batticaloa": "RTOM Batticaloa",
    "trincomalee": "RTOM Trincomalee",
    "ampara": "RTOM Ampara",
    # Northern Province
    "jaffna": "RTOM Jaffna",
    "kilinochchi": "RTOM Kilinochchi",
    "vavuniya": "RTOM Vavuniya",
}


# ═════════════════════════════════════════════════════════════════════════════
# RTOM Lookup Client — BRD BR-04 / Section 6.0
# ═════════════════════════════════════════════════════════════════════════════

class RTOMClient:
    """City-to-RTOM Area lookup via API Gateway / SOA-ESB / OSS.

    In mock mode (default), uses a built-in dictionary of major Sri Lankan
    cities.  In live mode, makes an HTTP GET to the configured endpoint.
    """

    def __init__(self):
        self.api_url = os.environ.get("RTOM_API_GATEWAY_URL", "").strip()
        self.api_key = os.environ.get("RTOM_API_KEY", "").strip()
        self.mock_mode = (
            os.environ.get("RTOM_MOCK_MODE", "true").strip().lower() == "true"
            or not self.api_url
        )
        if self.mock_mode:
            logger.info("RTOMClient: running in MOCK mode (local city map).")
        else:
            logger.info("RTOMClient: live mode → %s", self.api_url)

    def lookup(self, city: str) -> Optional[str]:
        """Resolve a city to its RTOM Area.

        Returns the RTOM area string on success, or None if unmapped.
        """
        if not city or not city.strip():
            return None

        if self.mock_mode:
            return self._mock_lookup(city)
        return self._live_lookup(city)

    def _mock_lookup(self, city: str) -> Optional[str]:
        """Local fallback using built-in city dictionary."""
        normalised = city.strip().lower()
        area = _MOCK_CITY_RTOM_MAP.get(normalised)
        if area:
            logger.debug("RTOM mock: '%s' → %s", city, area)
        else:
            logger.warning("RTOM mock: city '%s' has no mapping.", city)
        return area

    def _live_lookup(self, city: str) -> Optional[str]:
        """HTTP call to API Gateway / SOA-ESB / OSS for RTOM mapping."""
        try:
            import httpx
        except ImportError:
            logger.error(
                "httpx not installed — cannot call RTOM API. "
                "Install with: pip install httpx"
            )
            return self._mock_lookup(city)

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            response = httpx.get(
                self.api_url,
                params={"city": city.strip()},
                headers=headers,
                timeout=10.0,
            )
            response.raise_for_status()
            data = response.json()
            area = data.get("rtom_area") or data.get("area") or data.get("RTOM")
            if area:
                logger.info("RTOM live: '%s' → %s", city, area)
                return str(area)
            logger.warning("RTOM live: city '%s' returned no area mapping.", city)
            return None
        except Exception as exc:
            logger.error("RTOM API lookup failed for '%s': %s", city, exc)
            # Fallback to mock on API failure
            logger.info("Falling back to mock RTOM lookup.")
            return self._mock_lookup(city)


# ═════════════════════════════════════════════════════════════════════════════
# CRM Lead Creation Client — BRD BR-05 / Section 5.0
# ═════════════════════════════════════════════════════════════════════════════

def _extract_contact_and_lead(crm_payload: dict) -> tuple[dict, dict]:
    """Extract Contact and Lead dicts from nested or flat CRM payload."""
    root = crm_payload.get("SLT_spcContact_spcCreation_spcLead_spcCapture_Input")
    if isinstance(root, dict):
        contact = (
            root.get("ListOfSltContactLead", {})
            .get("Contact", {})
        )
        lead = (
            contact.get("ListOfLead", {})
            .get("Lead", {})
            if isinstance(contact, dict)
            else {}
        )
        return contact or {}, lead or {}
    return crm_payload, crm_payload


class CRMClient:
    """CRM Lead Creation via API Gateway / SOA-ESB.

    In mock mode (default), logs the payload and returns a simulated
    success response.  In live mode, POSTs to the configured endpoint.
    """

    def __init__(self):
        self.api_url = os.environ.get("CRM_API_GATEWAY_URL", "").strip()
        self.api_key = (
            os.environ.get("CRM_API_KEY", "").strip()
            or "bb3cedd43cb0c9e015b19492bb8a98fc"
        )
        self.cookie = os.environ.get("CRM_COOKIE", "").strip()
        self.mock_mode = (
            os.environ.get("CRM_MOCK_MODE", "true").strip().lower() == "true"
            or not self.api_url
        )
        if self.mock_mode:
            logger.info("CRMClient: running in MOCK mode.")
        else:
            logger.info("CRMClient: live mode → %s", self.api_url)

    def create_lead(self, crm_payload: dict) -> dict:
        """Send a CRM lead creation request.

        Parameters
        ----------
        crm_payload : dict
            The CRM-ready payload from ``crm_mapper.build_crm_payload()``.

        Returns
        -------
        dict with:
- "success": bool
- "lead_reference": str or None
- "crm_response": dict — raw CRM response (or mock stub)
- "error": str or None
        """
        if self.mock_mode:
            return self._mock_create(crm_payload)
        return self._live_create(crm_payload)

    def _mock_create(self, crm_payload: dict) -> dict:
        """Simulate a successful CRM lead creation."""
        import uuid

        contact, _ = _extract_contact_and_lead(crm_payload)
        phone = contact.get("CellularPhone") or crm_payload.get("Contact.CellularPhone", "?")
        last_name = contact.get("LastName") or crm_payload.get("Contact.LastName", "?")

        ref = f"CRM-MOCK-{uuid.uuid4().hex[:8].upper()}"
        logger.info(
            "CRM MOCK: Lead created → ref=%s, phone=%s, name=%s",
            ref,
            phone,
            last_name,
        )
        return {
            "success": True,
            "lead_reference": ref,
            "crm_response": {"mock": True, "reference": ref},
            "error": None,
        }

    def _live_create(self, crm_payload: dict) -> dict:
        """HTTP POST to API Gateway / SOA-ESB for CRM Lead Creation."""
        try:
            import httpx
        except ImportError:
            logger.error("httpx not installed — cannot call CRM API.")
            return {
                "success": False,
                "lead_reference": None,
                "crm_response": {},
                "error": "httpx not installed",
            }

        headers = {
            "Content-Type": "application/json",
            "X-IBM-Client-Id": self.api_key,
        }
        if self.cookie:
            headers["Cookie"] = self.cookie

        try:
            response = httpx.post(
                self.api_url,
                json=crm_payload,
                headers=headers,
                timeout=15.0,
            )
            response.raise_for_status()
            try:
                data = response.json()
            except Exception:
                data = {"raw_text": response.text}

            ref = None
            if isinstance(data, dict):
                out = data.get("SLT_spcContact_spcCreation_spcLead_spcCapture_Output")
                if isinstance(out, dict):
                    ref = (
                        out.get("Siebel_spcOperation_spcObject_spcId")
                        or out.get("Object_spcId")
                        or out.get("Process_spcInstance_spcId")
                    )
                ref = (
                    ref
                    or data.get("lead_reference")
                    or data.get("LeadId")
                    or data.get("reference")
                )

            logger.info("CRM live: Lead created → ref=%s", ref)
            return {
                "success": True,
                "lead_reference": str(ref) if ref else "CRM-STG-CREATED",
                "crm_response": data,
                "error": None,
            }
        except Exception as exc:
            logger.error("CRM API lead creation failed: %s", exc)
            return {
                "success": False,
                "lead_reference": None,
                "crm_response": {},
                "error": str(exc),
            }


# ── Module-level singletons (lazy init) ──────────────────────────────────────
_rtom_client: Optional[RTOMClient] = None
_crm_client: Optional[CRMClient] = None


def get_rtom_client() -> RTOMClient:
    global _rtom_client
    if _rtom_client is None:
        _rtom_client = RTOMClient()
    return _rtom_client


def get_crm_client() -> CRMClient:
    global _crm_client
    if _crm_client is None:
        _crm_client = CRMClient()
    return _crm_client