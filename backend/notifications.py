"""
Email Notification Helper — BRD BR-03 / Section 7.0 (BPMS IAP 089).

Sends email notifications to the Brand Marketing team when a lead is
determined to be UNQUALIFIED, so no CRM lead is created but the team
can follow up manually.

Supports:
1. HTTPS Webhook mailer (EMAIL_WEBHOOK_URL, e.g. Google Apps Script) for
   networks where outbound SMTP ports 465/587 are blocked.
2. Direct SMTP (SSL 465 / STARTTLS 587) with safe no-op defaults.
"""

import base64
import json
import logging
import os
import smtplib
import urllib.request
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
    """Read SMTP and webhook email configuration from environment variables."""
    raw_port = os.environ.get("SMTP_PORT", "").strip()
    return {
        "host": os.environ.get("SMTP_HOST", "").strip(),
        "port": int(raw_port) if raw_port.isdigit() else 465,
        "user": os.environ.get("SMTP_USER", "").strip(),
        "password": os.environ.get("SMTP_PASSWORD", "").strip(),
        "from_addr": os.environ.get("SMTP_FROM", "leadqualifier@slt.lk"),
        "to_addr": os.environ.get("NOTIFICATION_EMAIL_TO", "brandmarketing@slt.lk"),
        "use_tls": os.environ.get("SMTP_USE_TLS", "true").strip().lower() == "true",
        "webhook_url": os.environ.get("EMAIL_WEBHOOK_URL", "").strip(),
        "webhook_token": os.environ.get("EMAIL_WEBHOOK_TOKEN", "").strip(),
    }


def _send_via_webhook(
    cfg: dict,
    to_addr: str,
    subject: str,
    text_body: str,
    html_body: str,
    attachment_bytes: bytes = b"",
    attachment_name: str = "",
    attachment_mime: str = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
) -> Optional[dict]:
    """Send email over HTTPS (port 443) via Google Apps Script or HTTP mail relay."""
    webhook_url = cfg.get("webhook_url", "")
    if not webhook_url:
        return None

    payload = {
        "to": to_addr,
        "subject": subject,
        "text": text_body,
        "html": html_body,
    }
    if attachment_bytes and attachment_name:
        payload["attachment_name"] = attachment_name
        payload["attachment_mime"] = attachment_mime
        payload["attachment_base64"] = base64.b64encode(attachment_bytes).decode("ascii")

    headers = {"Content-Type": "application/json"}
    if cfg.get("webhook_token"):
        headers["Authorization"] = f"Bearer {cfg['webhook_token']}"

    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw.strip().startswith("{") else {}
            if parsed.get("ok") is False:
                err_msg = parsed.get("error", "Webhook returned ok=false")
                logger.error("Email webhook returned error: %s", err_msg)
                return {"sent": False, "to": to_addr, "error": err_msg}

        logger.info("Email notification sent via HTTPS webhook to %s", to_addr)
        return {"sent": True, "to": to_addr, "error": None}
    except Exception as exc:
        logger.error("Failed to send email via HTTPS webhook: %s", exc)
        return {"sent": False, "to": to_addr, "error": str(exc)}


def _connect_smtp(cfg: dict) -> smtplib.SMTP:
    """Create and authenticate an SMTP connection (supports SSL on 465 and STARTTLS on 587)."""
    if cfg["port"] == 465:
        server = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=20)
    elif cfg["use_tls"]:
        server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=20)
        server.starttls()
    else:
        server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=20)

    if cfg["user"] and cfg["password"]:
        server.login(cfg["user"], cfg["password"])
    return server


def _build_unqualified_email_parts(
    lead_data: dict,
    reason: str,
    source_platform: str = "",
) -> tuple[str, str, str]:
    """Build (subject, text_body, html_body) for a single unqualified lead."""
    subject = f"[SLT AI Platform] Unqualified Lead — {lead_data.get('name', 'Unknown')}"

    name = lead_data.get("name", "Unknown")
    phone = lead_data.get("phone", "N/A")
    email = lead_data.get("email", "N/A")
    city = lead_data.get("city", "N/A")
    source = source_platform or lead_data.get("source", "Social Media")
    feedback = lead_data.get("feedback", "N/A")
    score = lead_data.get("score", "N/A")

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

    return subject, text_body, html_body


def send_unqualified_notification(
    lead_data: dict,
    reason: str,
    source_platform: str = "",
) -> dict:
    """Send an email notification for an unqualified lead.

    BRD BR-03 / Section 7.0: "AI enablement platform needs to trigger
    an email to Brand Marketing team with unqualified lead details."
    """
    cfg = _get_smtp_config()
    subject, text_body, html_body = _build_unqualified_email_parts(
        lead_data, reason, source_platform
    )

    # 1. Prefer HTTPS webhook when configured (works even when SMTP ports are blocked)
    webhook_res = _send_via_webhook(
        cfg=cfg,
        to_addr=cfg["to_addr"],
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
    if webhook_res is not None:
        return webhook_res

    # 2. Fallback to direct SMTP
    if not cfg["host"]:
        logger.warning(
            "Neither EMAIL_WEBHOOK_URL nor SMTP_HOST configured — skipping email for '%s'.",
            lead_data.get("name", "unknown"),
        )
        return {
            "sent": False,
            "to": cfg["to_addr"],
            "error": "Email not configured (EMAIL_WEBHOOK_URL and SMTP_HOST empty)",
        }

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = cfg["from_addr"]
    msg["To"] = cfg["to_addr"]
    msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    try:
        server = _connect_smtp(cfg)
        server.sendmail(cfg["from_addr"], [cfg["to_addr"]], msg.as_string())
        server.quit()

        logger.info(
            "Unqualified lead notification sent to %s for '%s'",
            cfg["to_addr"],
            lead_data.get("name", "unknown"),
        )
        return {"sent": True, "to": cfg["to_addr"], "error": None}

    except Exception as exc:
        logger.error("Failed to send unqualified lead notification: %s", exc)
        return {"sent": False, "to": cfg["to_addr"], "error": str(exc)}


# ═════════════════════════════════════════════════════════════════════════════
# Batch Unqualified Lead Notification — Excel & Social Webhook Flows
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
    """Send ONE email with ALL unqualified leads as an Excel attachment.

    BRD BR-03 / Section 7.0: Brand Marketing team notification for unqualified leads.
    Returns dict with: sent, to, count, error.
    """
    cfg = _get_smtp_config()
    count = len(leads)

    if not leads:
        return {"sent": False, "to": cfg["to_addr"], "count": 0, "error": "No unqualified leads"}

    subject = (
        f"[SLT AI Platform] Unqualified Leads Report — "
        f"{count} lead{'s' if count != 1 else ''}"
        f"{' (' + category.title() + ')' if category else ''}"
    )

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

    excel_bytes = _build_unqualified_excel(leads)

    # 1. Prefer HTTPS webhook when configured
    webhook_res = _send_via_webhook(
        cfg=cfg,
        to_addr=cfg["to_addr"],
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        attachment_bytes=excel_bytes,
        attachment_name=filename,
    )
    if webhook_res is not None:
        return {**webhook_res, "count": count}

    # 2. Fallback to direct SMTP
    if not cfg["host"]:
        logger.warning(
            "Neither EMAIL_WEBHOOK_URL nor SMTP_HOST configured — skipping batch notification (%d leads).",
            count,
        )
        return {"sent": False, "to": cfg["to_addr"], "count": count,
                "error": "Email not configured (EMAIL_WEBHOOK_URL and SMTP_HOST empty)"}

    msg = MIMEMultipart("mixed")
    msg["Subject"] = subject
    msg["From"] = cfg["from_addr"]
    msg["To"] = cfg["to_addr"]

    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(text_body, "plain"))
    alt.attach(MIMEText(html_body, "html"))
    msg.attach(alt)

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
        server = _connect_smtp(cfg)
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