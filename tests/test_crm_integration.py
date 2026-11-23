"""
Unit tests for BRD BPMS IAP 089 / BPMS IET 060 CRM Integration:
1. CRM mandatory field mapping & defaults
2. Unqualified lead routing (no CRM lead, email notification triggered)
3. RTOM lookup & missing/unmapped area handling (no incomplete CRM lead)
4. Duplicate lead prevention on reprocessing
"""

import os
import sys
import unittest
import asyncio
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure backend is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from crm_mapper import (
    DEFAULT_CITIZENSHIP,
    DEFAULT_CONTACT_TYPE,
    DEFAULT_GENDER,
    DEFAULT_LEAD_ID,
    DEFAULT_LEAD_STATUS,
    DEFAULT_TITLE,
    VALID_LEAD_SOURCES,
    VALID_PRIORITIES,
    build_crm_payload,
    derive_priority,
    detect_gender,
    detect_title,
    determine_lead_source,
    extract_last_name,
    validate_phone,
)
from dedup import DuplicateStore, _normalise_email, _normalise_phone, get_dedup_store
from integrations import RTOMClient, CRMClient
from notifications import _build_unqualified_email, send_unqualified_notification
from main import process_facebook_webhook


class TestCRMMandatoryFieldMapping(unittest.TestCase):
    """1. CRM mandatory field mapping & defaults (BR-05 to BR-10, Section 5.0)."""

    def test_phone_validation_and_normalization(self):
        # 10-digit starting with 0
        self.assertEqual(validate_phone("0712345678"), "+94712345678")
        # International with +94
        self.assertEqual(validate_phone("+94771234567"), "+94771234567")
        # Formatting with spaces and dashes
        self.assertEqual(validate_phone("+94 76-123 4567"), "+94761234567")
        # Invalid / short numbers
        self.assertIsNone(validate_phone("12345"))
        self.assertIsNone(validate_phone(""))
        self.assertIsNone(validate_phone(None))
        # Non-Sri Lankan mobile prefix
        self.assertIsNone(validate_phone("0112345678"))  # Landline prefix

    def test_last_name_extraction(self):
        self.assertEqual(extract_last_name("Sunil Perera"), "Perera")
        self.assertEqual(extract_last_name("M. A. Nimal Silva"), "Silva")
        self.assertEqual(extract_last_name("Kamal"), "Kamal")
        self.assertEqual(extract_last_name(""), "")
        self.assertEqual(extract_last_name(None), "")

    def test_priority_derivation_thresholds(self):
        # Section 5.0 No. 10: Score >= 70 -> High, 50-69 -> Moderate, < 50 -> Low
        self.assertEqual(derive_priority(90), "High")
        self.assertEqual(derive_priority(70), "High")
        self.assertEqual(derive_priority(69), "Moderate")
        self.assertEqual(derive_priority(50), "Moderate")
        self.assertEqual(derive_priority(49), "Low")
        self.assertEqual(derive_priority(0), "Low")
        self.assertTrue(all(p in VALID_PRIORITIES for p in ["High", "Moderate", "Low"]))

    def test_lead_source_determination(self):
        # Section 5.0 No. 11: Facebook / Instagram / LinkedIn
        self.assertEqual(determine_lead_source("Facebook Lead Ads"), "Facebook")
        self.assertEqual(determine_lead_source("instagram_campaign"), "Instagram")
        self.assertEqual(determine_lead_source("LinkedIn InMail"), "LinkedIn")
        self.assertEqual(determine_lead_source(""), "Facebook")  # default
        self.assertEqual(determine_lead_source(None), "Facebook")
        self.assertTrue(all(s in VALID_LEAD_SOURCES for s in ["Facebook", "Instagram", "LinkedIn"]))

    def test_gender_and_title_defaults(self):
        # Section 5.0 No. 04: MF default "Not Known"
        self.assertEqual(detect_gender({}), DEFAULT_GENDER)
        self.assertEqual(detect_gender({"gender": "Unknown"}), DEFAULT_GENDER)
        self.assertEqual(detect_gender({"gender": "male"}), "Male")
        self.assertEqual(detect_gender({"sex": "Female"}), "Female")

        # Section 5.0 No. 05: MM default "Mr"
        self.assertEqual(detect_title("Not Known", {}), DEFAULT_TITLE)
        self.assertEqual(detect_title("Female", {}), "Ms")
        self.assertEqual(detect_title("Male", {"salutation": "Dr"}), "Dr")
        self.assertEqual(detect_title("Female", {"title": "Mrs"}), "Mrs")

    def test_full_crm_payload_structure_and_defaults(self):
        result = build_crm_payload(
            phone="0712345678",
            full_name="Kasun Bandara",
            description="Interested in Fibre 100Mbps package",
            score=75,
            source_platform="Facebook Ads",
            rtom_area="RTOM Colombo",
        )

        self.assertTrue(result["valid"])
        self.assertEqual(result["missing"], [])

        p = result["payload"]
        # Mandatory & default parameters per BRD Section 5.0
        self.assertEqual(p["Contact.CellularPhone"], "+94712345678")
        self.assertEqual(p["Contact.Citizenship"], "Sri Lankan")
        self.assertEqual(p["Contact.LastName"], "Bandara")
        self.assertEqual(p["Contact.MF"], "Not Known")
        self.assertEqual(p["Contact.MM"], "Mr")
        self.assertEqual(p["Contact.Type"], "Potential Customer")
        self.assertEqual(p["Lead.Id"], 1)
        self.assertEqual(p["Lead.Description"], "Interested in Fibre 100Mbps package")
        self.assertEqual(p["Lead.LeadStatus"], "Qualified")
        self.assertEqual(p["Lead.SLTLeadPriority"], "High")
        self.assertEqual(p["Lead.SLTLeadSource"], "Facebook")
        self.assertEqual(p["Lead.RTOMArea"], "RTOM Colombo")

    def test_crm_payload_missing_mandatory_fields(self):
        # Missing valid phone
        res_no_phone = build_crm_payload(
            phone="invalid-number",
            full_name="Kasun Bandara",
            score=80,
        )
        self.assertFalse(res_no_phone["valid"])
        self.assertIn("Contact.CellularPhone", res_no_phone["missing"])

        # Missing last name
        res_no_name = build_crm_payload(
            phone="0712345678",
            full_name="",
            score=80,
        )
        self.assertFalse(res_no_name["valid"])
        self.assertIn("Contact.LastName", res_no_name["missing"])


@patch("engine.ask_gemini", return_value=None)
class TestUnqualifiedLeadRouting(unittest.TestCase):
    """2. Unqualified lead routing (BR-02, BR-03, Section 7.0)."""

    def setUp(self):
        get_dedup_store().clear()

    def test_build_unqualified_email_content(self, mock_gemini):
        lead_data = {
            "name": "Nimal Perera",
            "phone": "0771234567",
            "email": "nimal@example.com",
            "city": "Negombo",
            "source": "Facebook",
            "feedback": "Not interested in broadband right now",
            "score": 0,
        }
        msg = _build_unqualified_email(
            lead_data=lead_data,
            reason="Customer explicitly declined / not interested",
            source_platform="Facebook",
        )
        self.assertIn("Unqualified Lead", msg["Subject"])
        self.assertIn("Nimal Perera", msg["Subject"])

        plain_part = msg.get_payload()[0]
        text_body = plain_part.get_payload(decode=True).decode("utf-8")
        self.assertIn("Nimal Perera", text_body)
        self.assertIn("0771234567", text_body)
        self.assertIn("Customer explicitly declined", text_body)
        self.assertIn("NOT created in CRM", text_body)

    @patch.dict(os.environ, {"SMTP_HOST": ""})
    def test_send_unqualified_notification_safe_noop_without_smtp(self, mock_gemini):
        lead_data = {"name": "Test User", "phone": "0712345678"}
        res = send_unqualified_notification(lead_data, "Declined")
        self.assertFalse(res["sent"])
        self.assertIn("SMTP not configured", res["error"])

    @patch("smtplib.SMTP")
    @patch.dict(os.environ, {
        "SMTP_HOST": "smtp.slt.lk",
        "SMTP_PORT": "587",
        "SMTP_USER": "test@slt.lk",
        "SMTP_PASSWORD": "secretpassword",
        "NOTIFICATION_EMAIL_TO": "brandmarketing@slt.lk",
    })
    def test_send_unqualified_notification_with_smtp(self, mock_smtp, mock_gemini):
        mock_instance = MagicMock()
        mock_smtp.return_value = mock_instance

        lead_data = {
            "name": "Kamal Silva",
            "phone": "0712345678",
            "email": "kamal@example.com",
            "city": "Galle",
            "feedback": "Not interested",
            "score": 0,
        }
        res = send_unqualified_notification(lead_data, "Declined")
        self.assertTrue(res["sent"])
        self.assertIsNone(res["error"])
        mock_instance.sendmail.assert_called_once()

    def test_unqualified_lead_webhook_flow_does_not_create_crm_lead(self, mock_gemini):
        # Unique phone & id to avoid dedup
        payload = {
            "entry": [{
                "changes": [{
                    "value": {
                        "leadgen_id": "unqual_test_001",
                        "created_time": "2026-11-20T10:00:00Z",
                        "form_data": {
                            "full_name": "Ruwan Perera",
                            "phone_number": "0779998881",
                            "email": "ruwan.unqual@test.com",
                            "city": "Colombo",
                            "notes": "Epa kiwwa, not interested at all",
                        }
                    }
                }]
            }]
        }
        data = process_facebook_webhook(payload)
        self.assertEqual(data["processed"], 1)
        lead_result = data["results"][0]

        # Must be marked unqualified
        self.assertEqual(lead_result["status"], "unqualified")
        self.assertEqual(lead_result["crm_status"], "Not Created — Unqualified")
        self.assertFalse(lead_result["qualified"])
        self.assertIsNone(lead_result["crm_reference"])
        self.assertIsNone(lead_result["rtom_area"])


@patch("engine.ask_gemini", return_value=None)
class TestRTOMLookupAndExceptionHandling(unittest.TestCase):
    """3. RTOM Area Lookup via API Gateway / OSS & missing/unmapped handling (BR-04, Section 6.0)."""

    def setUp(self):
        get_dedup_store().clear()

    def test_rtom_mock_lookup_major_cities(self, mock_gemini):
        rtom = RTOMClient()
        self.assertEqual(rtom.lookup("Colombo"), "RTOM Colombo")
        self.assertEqual(rtom.lookup("kandy"), "RTOM Kandy")
        self.assertEqual(rtom.lookup("Galle"), "RTOM Galle")
        self.assertEqual(rtom.lookup("Moratuwa"), "RTOM Moratuwa")
        self.assertEqual(rtom.lookup("Ratnapura"), "RTOM Ratnapura")
        self.assertEqual(rtom.lookup("Jaffna"), "RTOM Jaffna")

    def test_rtom_mock_lookup_unmapped_city(self, mock_gemini):
        rtom = RTOMClient()
        self.assertIsNone(rtom.lookup("UnknownNonExistentCity12345"))
        self.assertIsNone(rtom.lookup(""))
        self.assertIsNone(rtom.lookup(None))

    def test_qualified_lead_with_unmapped_city_records_exception_and_no_crm_lead(self, mock_gemini):
        """BR-04 / Section 6.0: If area mapping is missing/unavailable, do NOT create incomplete CRM lead."""
        payload = {
            "entry": [{
                "changes": [{
                    "value": {
                        "leadgen_id": "rtom_unmapped_test_001",
                        "form_data": {
                            "full_name": "Sunil Dias",
                            "phone_number": "0715554441",
                            "email": "sunil.unmapped@test.com",
                            "city": "UnknownRemoteVillage999",
                            "notes": "Applied for fiber connection with deposit paid",  # Qualified!
                        }
                    }
                }]
            }]
        }
        data = process_facebook_webhook(payload)
        self.assertEqual(data["processed"], 1)
        lead_result = data["results"][0]

        # Qualified by engine, but blocked by missing RTOM
        self.assertTrue(lead_result["qualified"])
        self.assertEqual(lead_result["status"], "exception")
        self.assertEqual(lead_result["crm_status"], "Not Created — RTOM Unmapped")
        self.assertIn("has no RTOM area mapping", lead_result["message"])
        self.assertIsNone(lead_result["crm_reference"])

    def test_qualified_lead_with_valid_rtom_creates_crm_lead(self, mock_gemini):
        """Happy path: Qualified lead with valid RTOM creates CRM lead."""
        payload = {
            "entry": [{
                "changes": [{
                    "value": {
                        "leadgen_id": "rtom_valid_test_001",
                        "form_data": {
                            "full_name": "Nuwan Jayawardena",
                            "phone_number": "0771112221",
                            "email": "nuwan.valid@test.com",
                            "city": "Kandy",
                            "notes": "Applied for fiber connection with deposit paid",
                        }
                    }
                }]
            }]
        }
        data = process_facebook_webhook(payload)
        self.assertEqual(data["processed"], 1)
        lead_result = data["results"][0]

        self.assertTrue(lead_result["qualified"])
        self.assertEqual(lead_result["status"], "created")
        self.assertEqual(lead_result["crm_status"], "Created in CRM")
        self.assertEqual(lead_result["rtom_area"], "RTOM Kandy")
        self.assertTrue(lead_result["crm_reference"].startswith("CRM-MOCK-"))
        self.assertEqual(lead_result["priority"], "High")


@patch("engine.ask_gemini", return_value=None)
class TestDuplicateLeadPrevention(unittest.TestCase):
    """4. Duplicate Lead Prevention & Traceability (BR-11, BR-12, Section 7.0)."""

    def setUp(self):
        self.store = DuplicateStore()
        get_dedup_store().clear()

    def test_dedup_keys_normalization(self, mock_gemini):
        self.assertEqual(_normalise_phone("071-234-5678"), "94712345678")
        self.assertEqual(_normalise_phone("+94 77 123 4567"), "94771234567")
        self.assertEqual(_normalise_email(" Test.User@SLT.LK "), "test.user@slt.lk")

    def test_duplicate_store_detection_by_multiple_keys(self, mock_gemini):
        lead1 = {
            "leadgen_id": "meta_lead_12345",
            "phone": "0712345678",
            "email": "customer@example.com",
            "name": "Anura Kumara",
        }
        outcome = {"status": "created", "lead_reference": "CRM-MOCK-ABC12345"}

        self.assertFalse(self.store.is_duplicate(lead1))
        self.store.register(lead1, outcome)

        # 1. Exact match
        self.assertTrue(self.store.is_duplicate(lead1))

        # 2. Match by leadgen_id only
        self.assertTrue(self.store.is_duplicate({"leadgen_id": "meta_lead_12345"}))

        # 3. Match by phone only (normalized across formats)
        self.assertTrue(self.store.is_duplicate({"phone": "+94 71 234 5678"}))

        # 4. Match by email only (case-insensitive)
        self.assertTrue(self.store.is_duplicate({"email": "CUSTOMER@EXAMPLE.COM"}))

        # 5. Non-duplicate lead
        self.assertFalse(self.store.is_duplicate({
            "leadgen_id": "other_id",
            "phone": "0778889999",
            "email": "different@example.com"
        }))

    def test_webhook_endpoint_prevents_duplicate_reprocessing(self, mock_gemini):
        """Reprocessing the same webhook payload must return duplicate status."""
        payload = {
            "entry": [{
                "changes": [{
                    "value": {
                        "leadgen_id": "dedup_webhook_lead_999",
                        "form_data": {
                            "full_name": "Dinesh Chandimal",
                            "phone_number": "0773334445",
                            "email": "dinesh.cricket@test.com",
                            "city": "Colombo",
                            "notes": "Payment collected 12500/= for fiber",
                        }
                    }
                }]
            }]
        }

        # First request -> Created
        data1 = process_facebook_webhook(payload)
        self.assertEqual(data1["processed"], 1)
        res1 = data1["results"][0]
        self.assertEqual(res1["status"], "created")
        ref1 = res1["crm_reference"]

        # Second request (reprocessing) -> Duplicate skipped
        data2 = process_facebook_webhook(payload)
        self.assertEqual(data2["processed"], 1)
        res2 = data2["results"][0]
        self.assertEqual(res2["status"], "duplicate")
        self.assertEqual(res2["crm_status"], "Skipped — Duplicate")
        self.assertIn("duplicate prevention", res2["message"].lower())
        self.assertEqual(res2["crm_reference"], ref1)


# ═════════════════════════════════════════════════════════════════════════════
# 5. Batch Unqualified Email (Excel Upload Flow)
# ═════════════════════════════════════════════════════════════════════════════

class TestBatchUnqualifiedNotification(unittest.TestCase):
    """Test per-category batch email with Excel attachment for unqualified leads."""

    def test_batch_notification_no_smtp_returns_safe_noop(self):
        """Without SMTP_HOST, batch notification returns sent=False safely."""
        with unittest.mock.patch.dict(os.environ, {"SMTP_HOST": ""}):
            result = send_batch_unqualified_notification(
                leads=[
                    {"name": "Lead 1", "phone": "0771111111", "score": 10},
                    {"name": "Lead 2", "phone": "0772222222", "score": 20},
                ],
                category="broadband",
            )
            self.assertFalse(result["sent"])
            self.assertEqual(result["count"], 2)
            self.assertIn("SMTP not configured", result["error"])

    def test_batch_notification_empty_list(self):
        """Empty leads list returns sent=False, count=0."""
        result = send_batch_unqualified_notification(leads=[], category="education")
        self.assertFalse(result["sent"])
        self.assertEqual(result["count"], 0)

    def test_batch_notification_with_smtp_sends_email(self):
        """With SMTP configured, batch notification connects and sends."""
        env = {
            "SMTP_HOST": "smtp.test.local",
            "SMTP_PORT": "587",
            "SMTP_USER": "test@test.local",
            "SMTP_PASSWORD": "pass",
            "SMTP_FROM": "from@test.local",
            "NOTIFICATION_EMAIL_TO": "brand@test.local",
            "SMTP_USE_TLS": "true",
        }
        leads = [
            {"name": "A", "phone": "0771111111", "score": 5, "reason": "No interest"},
            {"name": "B", "phone": "0772222222", "score": 15, "reason": "Wrong product"},
        ]
        with unittest.mock.patch.dict(os.environ, env):
            with unittest.mock.patch("smtplib.SMTP") as mock_smtp:
                instance = mock_smtp.return_value
                instance.starttls.return_value = None
                instance.login.return_value = None
                instance.sendmail.return_value = {}
                instance.quit.return_value = None

                result = send_batch_unqualified_notification(
                    leads=leads, category="broadband",
                    filename="Test_Unqualified.xlsx",
                )
                self.assertTrue(result["sent"])
                self.assertEqual(result["count"], 2)
                self.assertEqual(result["to"], "brand@test.local")
                self.assertIsNone(result["error"])

                # Verify SMTP was called
                instance.sendmail.assert_called_once()
                call_args = instance.sendmail.call_args
                raw_msg = call_args[0][2]
                # Email should contain attachment filename
                self.assertIn("Test_Unqualified.xlsx", raw_msg)

    def test_build_unqualified_excel_generates_valid_workbook(self):
        """_build_unqualified_excel produces valid .xlsx bytes."""
        from notifications import _build_unqualified_excel
        leads = [
            {"name": "Test A", "phone": "077", "city": "Colombo", "score": 10, "reason": "Low"},
        ]
        excel_bytes = _build_unqualified_excel(leads)
        self.assertGreater(len(excel_bytes), 100)  # valid xlsx is > 100 bytes

        # Verify it's a valid workbook
        from openpyxl import load_workbook
        from io import BytesIO
        wb = load_workbook(BytesIO(excel_bytes))
        ws = wb.active
        self.assertEqual(ws.title, "Unqualified Leads")
        self.assertEqual(ws.cell(row=1, column=2).value, "Name")
        self.assertEqual(ws.cell(row=2, column=2).value, "Test A")
        wb.close()

    def test_process_crm_groups_unqualified_by_category(self):
        """process_crm_for_leads sends batch email per category, not per lead."""
        from main import process_crm_for_leads

        leads = [
            {"name": "A", "phone": "077", "selected": False, "score": 10,
             "sheet": "Sheet1", "reason": "low", "feedback": "", "original": {}},
            {"name": "B", "phone": "078", "selected": False, "score": 5,
             "sheet": "Sheet2", "reason": "low", "feedback": "", "original": {}},
        ]

        with unittest.mock.patch(
            "main.send_batch_unqualified_notification"
        ) as mock_batch:
            mock_batch.return_value = {"sent": False, "to": "", "count": 0, "error": "mock"}
            process_crm_for_leads(leads, "broadband")

            # Should be called once for the category (not per-lead)
            self.assertEqual(mock_batch.call_count, 1)
            call_kwargs = mock_batch.call_args
            # All 2 unqualified leads in one batch
            self.assertEqual(len(call_kwargs.kwargs.get("leads", call_kwargs[1].get("leads", []))), 2)


if __name__ == "__main__":
    unittest.main()
