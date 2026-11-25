import re

UNANSWERED_STATUSES = {
    "not answered", "hangup", "swich off", "switch off",
    "busy", "not in use", "no response", "unanswered"
}

NEGATIVE = (
    r'\b(?:not\s+(?:interested|intersted|required|needed|willing|looking)'
    r'|no\s+(?:need|requirement|interest)'
    r'|don.t\s+(?:need|want)'
    r'|not\s+requested|didn.t\s+request|did\s+not\s+request'
    r'|wrong\s+number|invalid\s+number|ringing\s+not\s+answered'
    r'|cancelled|canceled|mistakenly'
    r'|not\s+our\s+requirement|distant\s+issue'
    r'|epa\s+kiwwa|kemathi\s+n[ae]|ganan\s+wadi)\b'
)

EDU_MISMATCH = (
    r'\b(?:looking\s+for\s+(?:a\s+)?(?:job|joib)'
    r'|job\s+(?:vacancy|opportunity)|apply\s+for\s+job|cv\s+submitted'
    r'|grade\s+[1-9]\b|11\s+years\s+old'
    r'|school\s+admission|school\s+student'
    r'|qs\s+courses|masters?\b|management\s+degrees?'
    r'|share\s+(?:her|his)\s+students|already\s+(?:he|she)\s+selected'
    r'|already\s+selected\s+for\s+(?:kelaniya|another|other)\s+university'
    r'|registered\s+(?:in\s+|to\s+|at\s+)?(?:other|onther|another)\s+(?:university|uni|course|institute)'
    r'|joined\s+(?:other|onther|another)\s+(?:university|uni|course)'
    r'|already\s+registered\b)\b'
)

INFRA_BLOCKER = (
    r'\b(?:(?:new\s+)?fdp\s+(?:pending|required|full|needed)'
    r'|(?:dp|distribution\s+point)\s+(?:full|pending|overflow|needed)'
    r'|no\s+(?:free\s+)?(?:dp|fdp|port)|no\s+dp\b'
    r'|cabinet\s+(?:full|pending|needed)'
    r'|out\s+of\s+coverage|no\s+coverage|distance\s+too\s+far'
    r'|no\s+(?:fiber|fibre|line)\s+(?:coverage|route|facility)'
    r'|no\s+telecom\s+line\s+is\s+available'
    r'|line\s+doesn.t\s+exsi?est)\b'
)

FOLLOW_UP_AMBIGUOUS = (
    r'\b(?:(?:need|have)\s+to\s+ask\s+(?:father|mother|parents|family|boss|management|sister|daughter|son)'
    r'|discuss\s+with\s+(?:her|his)?\s*parents|will\s+discuss'
    r'|call\s+back\s+later|call\s+later|ask(?:ed)?\s+to\s+call\s+later|call\s+back\b'
    r'|will\s+decide\s+next\s+week|will\s+decide|decision\s+pending|still\s+thinking'
    r'|thinking\s+about\s+it|not\s+decided\s+yet|check\s+and\s+inform'
    r'|will\s+inform\s+later|will\s+inform|passe\s+call\s+karanna|passe\s+gannam'
    r'|check\s+with\s+available\s+dates|call\s+try\s+again|mother\s+said|father\s+said)\b'
)


def hit(text, pattern):
    return bool(re.search(pattern, text or '', re.I))


def check_hard_exclusions(category, fb, extra, call, p_level):
    """Fast pre-filter before calling Gemini or rules."""
    p_level_upper = str(p_level or '').strip().upper()
    call_lower = str(call or '').strip().lower()
    fb_clean = str(fb or '').strip()
    extra_clean = str(extra or '').strip()
    combined_notes = f"{fb_clean} {extra_clean} {call_lower}".strip()
    combined_lower = combined_notes.lower()

    # 1. Negative or declined feedback without positive evidence
    if hit(combined_lower, NEGATIVE):
        has_pos = hit(
            combined_lower,
            r'\b(?:registered|registration|course\s+fee\s+paid|paid|payment|deposit|enrolled'
            r'|will\s+register|ready\s+to\s+register|will\s+apply|wants?\s+to\s+register'
            r'|applied|application|order|advance'
            r'|quotation|quote|proposal|site\s+survey|feasibility|meeting|visit'
            r'|dia|vpn|pabx|ftth|ffth|fth|fttb|fiber|fibre|leased\s+line|peotv|connection)\b'
        )
        if not has_pos:
            return False, 0, "Excluded: Negative or declined customer feedback", "Declined / Not Interested"

    # 2. Explicit Rejected or Low potential level marked by agent
    if p_level_upper in {"REJECTED", "POTENTIAL LEVEL"}:
        if not hit(combined_lower, r'\b(?:payment|paid|deposit|will\s+register|ready\s+to\s+register|transcripts?\s+(?:sent|submitted)|applied|application|order)\b'):
            return False, 0, f"Excluded: Marked as '{p_level_upper}' by agent", "Declined / Not Interested"
    elif p_level_upper in {"L", "LOW"}:
        if not hit(combined_lower, r'\b(?:payment|paid|deposit|will\s+register|ready\s+to\s+register|transcripts?\s+(?:sent|submitted)|applied|application|order|ff?tth|fiber|fibre)\b'):
            return False, 0, f"Excluded: Marked as '{p_level_upper}' by agent", "Declined / Not Interested"

    # 3. Education-specific invalid leads (Masters, Management, Job, Other Uni, Already registered)
    if category == "education":
        if hit(combined_lower, EDU_MISMATCH):
            return False, 0, "Excluded: Not a suitable or available SLT education lead", "Not a suitable education lead"

        if hit(combined_lower, r'\b(?:registered\s+to\s+cait|registered\s+to\s+hnd|registered\s+to\s+uh)\b'):
            return False, 0, "Already registered at SLT", "Already completed"

    # 4. Completely empty feedback & remarks
    if not combined_notes and p_level_upper != "H":
        return False, 0, "No customer feedback recorded", "No feedback evidence"

    # 5. Call was Not Answered / Busy / Hangup / Switched off without positive follow-up
    if call_lower in UNANSWERED_STATUSES or hit(combined_lower, r'^(?:ringing\s+(?:but\s+)?not\s+answered|mobile\s+(?:is\s+)?(?:not\s+responded|switched\s+off)|number\s+is\s+busy|line\s+busy|no\s+response|sent\s+details\s+via\s+(?:whatsapp|wtsp|watsapp))[\s.,]*$'):
        strong_follow_up = hit(
            combined_lower,
            r'\b(?:will\s+register|ready\s+to\s+register|wants?\s+to\s+register|will\s+join'
            r'|next\s+intake|next\s+batch|transcripts?|payment|paid|deposit'
            r'|site\s+survey|quotation|applied|interested|looking\s+for|seeking'
            r'|top[ -]?up|degree|hnd|cait)\b'
        )
        if not strong_follow_up:
            return False, 15, "Excluded: Call not answered / details sent without customer response", "Follow-up Required"

    return None