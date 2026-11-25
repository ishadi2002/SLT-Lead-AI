import re
from collections import Counter
from datetime import datetime
from itertools import chain

PHONE_IN_TEXT = re.compile(r"p\s*:\s*(\+?(?:94|0)\d{9,10})", re.I)


def norm(value):
    """Normalize strings to clean snake_case for comparison."""
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")


def as_text(value):
    """Convert Excel cell values safely to cleaned text."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    return str(value).strip()


def excel_col(col):
    """Convert column number (1-based) to Excel letters."""
    letters = ""
    while col:
        col, remainder = divmod(col - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def first(record, names):
    """Locate the first populated value matching given alias column names."""
    for name in names:
        target_norm = norm(name)
        for key, value in record.items():
            if norm(key) == target_norm:
                txt = as_text(value)
                if txt:
                    return txt
    return ""


def scan_header(rows):
    """Scan first 20 rows to find the real header row index."""
    best_rownum = None

    for rownum, row in enumerate(rows[:20], 1):
        cells = [norm(value) for value in row[:60] if value is not None]

        # Ignore date banner rows
        if any(re.search(r"\d{1,2}(?:st|nd|rd|th)?_\w+_\d{4}", c) for c in cells if c):
            continue

        # Ignore rows containing raw phone literals (e.g. UH row 1: p:+94740217617)
        if any(re.match(r"^p_?\+?\d{7,}", c) for c in cells):
            continue

        if "full_name" in cells or "student_name" in cells or "customer_name" in cells or (
            any("name" in c for c in cells) and (
                "email" in cells or "phone_number" in cells or "phone" in cells
                or "mobile" in cells or "contact" in cells
            )
        ):
            if "full_name" in cells or "phone_number" in cells:
                return rownum
            best_rownum = rownum

    return best_rownum if best_rownum is not None else 1


def read_sheet_rows(ws):
    """Read header row and iterate over non-empty data rows."""
    stream = ws.iter_rows(values_only=True)
    initial = []

    for _ in range(20):
        row = next(stream, None)
        if row is None:
            break
        initial.append(row)

    if not initial:
        return [], []

    header_row = scan_header(initial)
    headers = []
    seen = Counter()

    for col, value in enumerate(initial[header_row - 1], 1):
        raw = as_text(value)
        name = raw or f"Column {excel_col(col)}"
        seen[name] += 1
        headers.append(name if seen[name] == 1 else f"{name} ({seen[name]})")

    data_rows = []
    for row_number, values in enumerate(chain(initial[header_row:], stream), header_row + 1):
        if not values or not any(values):
            continue
        # Skip repeated sub-header rows embedded mid-sheet
        norm_cells = {norm(v) for v in values if v is not None}
        if "full_name" in norm_cells or "customer_feedback" in norm_cells:
            continue
        data_rows.append((row_number, values))

    return headers, data_rows


def is_real_name(value):
    """Strictly validate if extracted value is a real person/customer name."""
    name = as_text(value).strip()
    if not name or len(name) < 3 or len(name) > 110:
        return False

    date_pattern = (
        r"^(?:\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|"
        r"\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|"
        r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\b)"
    )
    if re.search(date_pattern, name, re.I):
        return False

    if re.match(r"^(?:\d+|\d{4}[-/]\d{1,2}|p\s*:|\+?94\d+|0\d{9})$", name, re.I):
        return False

    norm_name = norm(name)
    if norm_name.startswith(("hnd_", "degree_", "course_", "bsc_", "msc_", "diploma_")):
        return False

    invalid_names = {
        "full_name", "name", "student_name", "customer_name", "applicant_name",
        "data_science", "robotics_ai", "electrical_electronic_engineering",
        "computing", "other_not_sure_yet", "date", "timestamp", "created_time",
        "phone", "mobile", "email", "remarks", "feedback", "status",
        "welisara", "moratuwa", "colombo", "kandy", "galle", "jaffna",
        "kurunegala", "ratnapura", "gampaha", "negombo", "matara", "badulla",
        "anuradhapura", "matale", "nuwara eliya", "hambantota", "trincomalee",
        "batticaloa", "ampara", "puttalam", "kegalle", "monaragala", "kalutara",
        "panadura", "horana", "avissawella", "embilipitiya", "wennappuwa",
        "center", "centre", "branch",
    }
    if norm_name in invalid_names:
        return False

    if "@" in name or "http" in name.lower() or "www." in name.lower():
        return False

    return any(char.isalpha() for char in name)


def phone_text(value):
    """Extract and validate clean phone numbers."""
    phone = as_text(value)
    if not phone or isinstance(value, datetime):
        return ""

    phone = re.sub(r"^p\s*:\s*", "", phone, flags=re.I).strip()
    digits = re.sub(r"\D", "", phone)

    if 9 <= len(digits) <= 13:
        if digits.startswith("94") and len(digits) >= 11:
            return "+" + digits
        if digits.startswith("0") and len(digits) == 10:
            return digits
        return digits

    return ""


def extract_phone(record, values, extra_aliases=None):
    """Multi-stage phone number extraction with validation."""
    aliases = [
        "phone_number", "phone", "mobile", "mobile_number",
        "contact_number", "contact_no", "telephone", "Unnamed: 5",
        "Column E", "Column F",
    ]
    if extra_aliases:
        aliases = extra_aliases + aliases

    phone = phone_text(first(record, aliases))

    if not phone:
        for val in values:
            cand = phone_text(val)
            if cand:
                phone = cand
                break

    if not phone:
        all_text = " ".join(as_text(v) for v in values)
        m = PHONE_IN_TEXT.search(all_text)
        if m:
            phone = phone_text(m.group(1))

    return phone


def extract_name(record, values):
    """Extract and validate customer/student name."""
    name = first(
        record,
        [
            "full_name", "student_name", "customer_name", "name",
            "applicant_name", "contact_person", "student", "customer",
        ],
    )
    if not is_real_name(name):
        name = ""
        for val in values:
            text_val = as_text(val)
            if is_real_name(text_val):
                name = text_val
                break
    return name or "Unknown Lead"


def collect_feedback(record, extra_cols=None):
    """Aggregate actual customer feedback notes across columns."""
    values = []
    feedback_keys = {
        "customer_feedback", "feedback", "staff_feedback",
        "follow_up_feedback", "remarks", "2nd_call_remarks",
        "comments", "notes",
    }

    for key, value in record.items():
        if norm(key) in feedback_keys:
            text = as_text(value)
            if text and text not in values:
                values.append(text)

    for key in (extra_cols or []):
        text = as_text(record.get(key, ""))
        if text and text not in values:
            values.append(text)

    return " | ".join(values)


def find_feedback_column(record, category=""):
    """Compatibility helper for locating/aggregating feedback text."""
    return collect_feedback(record)
