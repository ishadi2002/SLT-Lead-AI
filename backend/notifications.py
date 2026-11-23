"""
Email Notification Helper — BRD BR-03 / Section 7.0 (BPMS IAP 089).

Sends email notifications to the Brand Marketing team when a lead is
determined to be UNQUALIFIED, so no CRM lead is created but the team
can follow up manually.

All SMTP config is read from environment variables with safe no-op
defaults when SMTP is not configured.
"""

import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Optional

# Load backend/.env (or parent .env) so SMTP_* and NOTIFICATION_EMAIL_TO
# are available when this module is imported directly (e.g. in tests or
# scripts), not just when invoked through main.py.
try:
    from dotenv import load_dotenv as _load_dotenv
    _here = Path(__file__).resolve().parent
    for _candidate in (_here / ".env", _here.parent / ".env"):
        if _candidate.exists():
            _load_dotenv(_candidate, override=True)
            break
except ImportError:
    pass  # python-dotenv not installed; fall back to whatever is in os.environ

logger = logging.getLogger(__name__)


def _get_smtp_config() -> dict:
    """Read SMTP configuration from environment variables."""
    return {
        "host": os.environ.get("SMTP_HOST", "").strip(),
        "port": int(os.environ.get("SMTP_PORT", "587")),
        "user": os.environ.get("SMTP_USER", "").strip(),
        "password": os.environ.get("SMTP_PASSWORD", "").strip(),
        "from_addr": os.environ.get("SMTP_FROM", "leadqualifier@slt.lk"),
        "to_addr": os.environ.get("NOTIFICATION_EMAIL_TO", "brandmarketing@slt.lk"),
        "use_tls": os.environ.get("SMTP_USE_TLS", "true").strip().lower() == "true",
    }


def _build_unqualified_email(
    lead_data: dict,
    reason: str,
    source_platform: str = "",
) -> MIMEMultipart:
    """Build the email message for an unqualified lead notification."""
    cfg = _get_smtp_config()

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"[SLT AI Platform] Unqualified Lead — {lead_data.get('name', 'Unknown')}"
    msg["From"] = cfg["from_addr"]
    msg["To"] = cfg["to_addr"]

    name = lead_data.get("name", "Unknown")
    phone = lead_data.get("phone", "N/A")
    email = lead_data.get("email", "N/A")
    city = lead_data.get("city", "N/A")
    source = source_platform or lead_data.get("source", "Social Media")
    feedback = lead_data.get("feedback", "N/A")
    score = lead_data.get("score", "N/A")

    # Plain text version
    text_body = f"""SLT AI Enablement Platform — Unqualified Lead Notification

Lead Details:
  Name:          {name}
  Phone:         {phone}
  Email:         {email}
  City:          {city}
  Source:        {source}
  Score:         {score}
  Feedback:      {feedback}

Disqualification Reason:
  {reason}

This lead did not meet the qualification criteria and was NOT created in CRM.
Please follow up manually if appropriate.

---
Automated notification from SLT AI Enablement Platform
BRD: BPMS IAP 089 / BPMS IET 060
"""

    # HTML version
    html_body = f"""<html><body style="font-family: Arial, sans-serif; color: #333;">
<h2 style="color: #004C97;">SLT AI Enablement Platform</h2>
<h3>Unqualified Lead Notification</h3>
<table style="border-collapse: collapse; width: 100%; max-width: 600px;">
  <tr><td style="padding: 8px; font-weight: bold; border-bottom: 1px solid #ddd;">Name</td>
      <td style="padding: 8px; border-bottom: 1px solid #ddd;">{name}</td></tr>
  <tr><td style="padding: 8px; font-weight: bold; border-bottom: 1px solid #ddd;">Phone</td>
      <td style="padding: 8px; border-bottom: 1px solid #ddd;">{phone}</td></tr>
  <tr><td style="padding: 8px; font-weight: bold; border-bottom: 1px solid #ddd;">Email</td>
      <td style="padding: 8px; border-bottom: 1px solid #ddd;">{email}</td></tr>
  <tr><td style="padding: 8px; font-weight: bold; border-bottom: 1px solid #ddd;">City</td>
      <td style="padding: 8px; border-bottom: 1px solid #ddd;">{city}</td></tr>
  <tr><td style="padding: 8px; font-weight: bold; border-bottom: 1px solid #ddd;">Source</td>
      <td style="padding: 8px; border-bottom: 1px solid #ddd;">{source}</td></tr>
  <tr><td style="padding: 8px; font-weight: bold; border-bottom: 1px solid #ddd;">Score</td>
      <td style="padding: 8px; border-bottom: 1px solid #ddd;">{score}</td></tr>
  <tr><td style="padding: 8px; font-weight: bold; border-bottom: 1px solid #ddd;">Feedback</td>
      <td style="padding: 8px; border-bottom: 1px solid #ddd;">{feedback}</td></tr>
</table>
<div style="margin-top: 16px; padding: 12px; background: #fff3cd; border-radius: 6px;">
  <strong>Disqualification Reason:</strong><br>{reason}
</div>
<p style="margin-top: 16px; color: #888; font-size: 12px;">
  This lead did not meet the qualification criteria and was <strong>NOT</strong> created in CRM.<br>
  Please follow up manually if appropriate.
</p>
<hr style="border: none; border-top: 1px solid #eee; margin-top: 24px;">
<p style="font-size: 11px; color: #aaa;">
  Automated notification from SLT AI Enablement Platform · BRD: BPMS IAP 089 / BPMS IET 060
</p>
</body></html>"""

    msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))
    return msg


def send_unqualified_notification(
    lead_data: dict,
    reason: str,
    source_platform: str = "",
) -> dict:
    """Send an email notification for an unqualified lead.

    BRD BR-03 / Section 7.0: "AI enablement platform needs to trigger
    an email to Brand Marketing team with unqualified lead details."

    Returns a dict with:
        - "sent": bool
        - "to": str — recipient address
        - "error": str or None
    """
    cfg = _get_smtp_config()

    # Safe no-op when SMTP is not configured
    if not cfg["host"]:
        logger.warning(
            "SMTP_HOST not configured — skipping unqualified lead email for '%s'. "
            "Set SMTP_HOST, SMTP_USER, SMTP_PASSWORD in .env to enable.",
            lead_data.get("name", "unknown"),
        )
        return {
            "sent": False,
            "to": cfg["to_addr"],
            "error": "SMTP not configured (SMTP_HOST empty)",
        }

    msg = _build_unqualified_email(lead_data, reason, source_platform)

    try:
        if cfg["use_tls"]:
            server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=15)
            server.starttls()
        else:
            server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=15)

        if cfg["user"] and cfg["password"]:
            server.login(cfg["user"], cfg["password"])

        server.sendmail(cfg["from_addr"], [cfg["to_addr"]], msg.as_string())
        server.quit()

        logger.info(
            "Unqualified lead notification sent to %s for '%s'",
            cfg["to_addr"],
            lead_data.get("name", "unknown"),
        )
        return {"sent": True, "to": cfg["to_addr"], "error": None}

    except Exception as exc:
        logger.error(
            "Failed to send unqualified lead notification: %s", exc
        )
        return {"sent": False, "to": cfg["to_addr"], "error": str(exc)}


# ═════════════════════════════════════════════════════════════════════════════
# Batch Unqualified Lead Notification — Excel Upload Flow
# ═════════════════════════════════════════════════════════════════════════════

def _build_unqualified_excel(leads: list) -> bytes:
    """Build an Excel workbook with unqualified lead details and return bytes."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError:
        return b""

    wb = Workbook()
    ws = wb.active
    ws.title = "Unqualified Leads"

    headers = ["#", "Name", "Phone", "Email", "City", "Source / Sheet",
               "Score", "Priority", "Disposition / Reason", "Feedback"]
    header_fill = PatternFill("solid", fgColor="004C97")
    header_font = Font(bold=True, color="FFFFFF")

    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for row_idx, lead in enumerate(leads, 2):
        ws.cell(row=row_idx, column=1, value=row_idx - 1)
        ws.cell(row=row_idx, column=2, value=lead.get("name", ""))
        ws.cell(row=row_idx, column=3, value=lead.get("phone", ""))
        ws.cell(row=row_idx, column=4, value=lead.get("email", ""))
        ws.cell(row=row_idx, column=5, value=lead.get("city", ""))
        ws.cell(row=row_idx, column=6, value=lead.get("source", ""))
        ws.cell(row=row_idx, column=7, value=lead.get("score", 0))
        ws.cell(row=row_idx, column=8, value=lead.get("priority", "Low"))
        ws.cell(row=row_idx, column=9, value=lead.get("reason", ""))
        ws.cell(row=row_idx, column=10, value=lead.get("feedback", ""))

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 50)

    from io import BytesIO
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def send_batch_unqualified_notification(
    leads: list,
    category: str = "",
    filename: str = "Unqualified_Leads.xlsx",
) -> dict:
    """Send ONE email with ALL unqualified leads from an Excel upload as an attachment.

    BRD BR-03 / Section 7.0: Brand Marketing team notification for unqualified leads.
    Called once per Excel upload (not per lead).

    Returns dict with: sent, to, count, error.
    """
    cfg = _get_smtp_config()
    count = len(leads)

    if not leads:
        return {"sent": False, "to": cfg["to_addr"], "count": 0, "error": "No unqualified leads"}

    if not cfg["host"]:
        logger.warning(
            "SMTP_HOST not configured — skipping batch unqualified notification "
            "(%d leads). Set SMTP_HOST in .env to enable.", count
        )
        return {"sent": False, "to": cfg["to_addr"], "count": count,
                "error": "SMTP not configured (SMTP_HOST empty)"}

    # ── Build email ──────────────────────────────────────────────────────────
    msg = MIMEMultipart("mixed")
    msg["Subject"] = (
        f"[SLT AI Platform] Unqualified Leads Report — "
        f"{count} lead{'s' if count != 1 else ''}"
        f"{' (' + category.title() + ')' if category else ''}"
    )
    msg["From"] = cfg["from_addr"]
    msg["To"] = cfg["to_addr"]

    text_body = f"""SLT AI Enablement Platform — Unqualified Leads Batch Report

Category   : {category.title() or 'N/A'}
Total Leads: {count}

These leads did not meet the qualification criteria and were NOT created in CRM.
Please review the attached Excel file and follow up manually if appropriate.

---
Automated notification from SLT AI Enablement Platform
BRD: BPMS IAP 089 / BPMS IET 060
"""
    html_body = f"""<html><body style="font-family:Arial,sans-serif;color:#333;">
<h2 style="color:#004C97;">SLT AI Enablement Platform</h2>
<h3>Unqualified Leads Batch Report</h3>
<table style="border-collapse:collapse;width:100%;max-width:500px;">
  <tr><td style="padding:8px;font-weight:bold;border-bottom:1px solid #ddd;">Category</td>
      <td style="padding:8px;border-bottom:1px solid #ddd;">{category.title() or 'N/A'}</td></tr>
  <tr><td style="padding:8px;font-weight:bold;border-bottom:1px solid #ddd;">Total Unqualified Leads</td>
      <td style="padding:8px;border-bottom:1px solid #ddd;"><strong>{count}</strong></td></tr>
</table>
<div style="margin-top:16px;padding:12px;background:#fff3cd;border-radius:6px;">
  These leads did <strong>NOT</strong> meet the qualification criteria and were
  <strong>NOT</strong> created in CRM.<br>
  Please review the attached Excel file and follow up manually if appropriate.
</div>
<hr style="border:none;border-top:1px solid #eee;margin-top:24px;">
<p style="font-size:11px;color:#aaa;">
  Automated notification &middot; SLT AI Enablement Platform &middot; BRD: BPMS IAP 089 / BPMS IET 060
</p>
</body></html>"""

    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(text_body, "plain"))
    alt.attach(MIMEText(html_body, "html"))
    msg.attach(alt)

    # ── Excel attachment ─────────────────────────────────────────────────────
    excel_bytes = _build_unqualified_excel(leads)
    if excel_bytes:
        from email.mime.base import MIMEBase
        from email import encoders
        part = MIMEBase("application",
                        "vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        part.set_payload(excel_bytes)
        encoders.encode_base64(part)
        part.add_header("Content-Disposition",
                        f'attachment; filename="{filename}"')
        msg.attach(part)

    try:
        server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=15)
        if cfg["use_tls"]:
            server.starttls()
        if cfg["user"] and cfg["password"]:
            server.login(cfg["user"], cfg["password"])
        server.sendmail(cfg["from_addr"], [cfg["to_addr"]], msg.as_string())
        server.quit()

        logger.info(
            "Batch unqualified notification sent to %s — %d leads attached.",
            cfg["to_addr"], count,
        )
        return {"sent": True, "to": cfg["to_addr"], "count": count, "error": None}

    except Exception as exc:
        logger.error("Failed to send batch unqualified notification: %s", exc)
        return {"sent": False, "to": cfg["to_addr"], "count": count, "error": str(exc)}
