import re
from engine import evaluate
from .common import (
    as_text,
    collect_feedback,
    extract_name,
    extract_phone,
    first,
    phone_text,
    read_sheet_rows,
)


def _normalize_cait_row(original, values, sheet_title):
    """Fix shifted CAIT rows where a timestamp was inserted into Column B."""
    if sheet_title.strip().upper() != "CAIT":
        return original

    col_b_val = as_text(values[1] if len(values) > 1 else "")
    if re.match(r"^\d{4}-\d{2}-\d{2}", col_b_val):
        return {
            "Date / Timestamp": col_b_val,
            "Branch": as_text(values[2] if len(values) > 2 else ""),
            "full_name": as_text(values[3] if len(values) > 3 else ""),
            "email": as_text(values[4] if len(values) > 4 else ""),
            "city": as_text(values[5] if len(values) > 5 else ""),
            "phone_number": as_text(values[6] if len(values) > 6 else ""),
            "Agent": as_text(values[7] if len(values) > 7 else ""),
            "Call Status": as_text(values[8] if len(values) > 8 else ""),
            "Potential Course": as_text(values[9] if len(values) > 9 else ""),
            "Potential Level": as_text(values[10] if len(values) > 10 else ""),
            "Customer Feedback": as_text(values[11] if len(values) > 11 else ""),
        }
    return original


def parse_education_sheet(ws):
    """Parse Education worksheets (CAIT, HND, UH)."""
    headers, data_rows = read_sheet_rows(ws)
    if not headers:
        return []

    output = []
    sheet_title = ws.title

    for row_number, values in data_rows:
        raw_original = dict(zip(headers, (as_text(v) for v in values)))
        record = _normalize_cait_row(raw_original, values, sheet_title)

        phone = extract_phone(record, values)
        if not phone and sheet_title.strip().upper() == "CAIT":
            phone = phone_text(values[4] if len(values) > 4 else "")

        email = first(record, ["email", "email_address", "mail", "Unnamed: 3", "Column D"])
        if not phone and not email:
            continue

        name = extract_name(record, values)
        feedback = collect_feedback(record, extra_cols=["Unnamed: 11", "Column L", "Column K"])

        extra = first(
            record,
            [
                "2nd Call Remarks", "2nd call round", "2nd Call Status",
                "Remarks", "Call Remarks", "Customer Remarks",
                "Comments", "Notes", "Follow Up Remarks",
            ],
        )
        call_status = first(
            record,
            [
                "Call Status", "1st Call Status", "2nd Call Status",
                "Call Outcome", "Not Answered", "Status", "Lead Status",
            ],
        )
        created_at = first(
            record, ["created_time", "created_at", "date", "timestamp", "Date / Timestamp"]
        )
        potential_level = first(
            record, ["potential_level", "potential_level_10", "priority", "level", "Unnamed: 10", "L"]
        )
        potential_course = first(
            record,
            [
                "potential_course", "uh_all", "degree",
                "which_degree_program_are_you_interested_in",
                "please_mention_which_degree_program_you_want_to_apply_for",
                "what_programme_are_you_interested_in",
                "which_british_degree_program_are_you_interested_in",
                "what_programme_are_you_interested_in?",
                "which_british_degree_program_are_you_interested_in?",
                "course", "Unnamed: 9",
            ],
        )

        selected, score, reason, disposition = evaluate(
            "education",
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