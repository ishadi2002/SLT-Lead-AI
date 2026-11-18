import re
from engine import evaluate
from .common import (
    as_text,
    collect_feedback,
    extract_name,
    extract_phone,
    first,
    read_sheet_rows,
)


def parse_business_sheet(ws):
    """Parse Business / SME connectivity worksheets."""
    headers, data_rows = read_sheet_rows(ws)
    if not headers:
        return []

    output = []
    sheet_title = ws.title

    for row_number, values in data_rows:
        record = dict(zip(headers, (as_text(v) for v in values)))

        phone = extract_phone(record, values)
        email = first(record, ["email", "email_address", "mail", "company_email"])
        if not phone and not email:
            continue

        name = extract_name(record, values)
        feedback = collect_feedback(record, extra_cols=["Column H", "Column I", "Column G"])

        extra = first(
            record,
            [
                "2nd Call Remarks", "Follow Up Remarks", "Remarks",
                "Call Remarks", "Customer Remarks", "Comments", "Notes",
            ],
        )
        call_status = first(
            record,
            ["Call Status", "1st Call Status", "2nd Call Status", "Status", "Lead Status"],
        )
        created_at = first(record, ["created_time", "created_at", "date", "timestamp"])
        potential_level = first(record, ["potential_level", "priority", "level"])
        potential_course = first(record, ["product", "service", "requirement", "package"])

        selected, score, reason, disposition = evaluate(
            "business",
            feedback,
            extra=extra,
            call_status=call_status,
            created_at=created_at,
            potential_level=potential_level,
            potential_course=potential_course,
            sheet_name=sheet_title,
        )

        key = re.sub(r"\D", "", phone) or email.lower()
        output.append({
            "original": record,
            "name": name,
            "phone": phone,
            "email": email,
            "feedback": feedback,
            "sheet": sheet_title,
            "row": row_number,
            "key": key,
            "selected": selected,
            "score": score,
            "reason": reason,
            "disposition": disposition,
            "headers": list(record.keys()),
        })

    return output