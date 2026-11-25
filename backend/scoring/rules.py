from datetime import datetime, timezone
from .filters import (
    EDU_MISMATCH,
    FOLLOW_UP_AMBIGUOUS,
    INFRA_BLOCKER,
    NEGATIVE,
    hit,
)


def has_positive_evidence(category, text):
    if category == 'education':
        return hit(text, r'\b(?:course\s+fee\s+paid|paid|payment|deposit|enrolled'
                         r'|will\s+register|ready\s+to\s+register|will\s+apply|wants?\s+to\s+register'
                         r'|interested|seeking|applying|apply|top[ -]?up|degree|hnd|cait|transcripts?)\b')
    elif category == 'business':
        return hit(text, r'\b(?:applied|application|order|payment|paid|advance|deposit'
                         r'|quotation|quote|proposal|site\s+survey|feasibility|meeting|visit'
                         r'|dia|vpn|pabx|ftth|ffth|fth|fttb|fiber|fibre|leased\s+line)\b')
    elif category == 'broadband':
        return hit(text, r'\b(?:applied|application|order|payment|paid|deposit|advance|\d+\s*[/=]'
                         r'|migration|copper|megaline|fiber|fibre|ftth|ffth|fth|peotv|5g\s+router|connection)\b')
    return False


def detect_education_course(sheet_name, potential_course, text):
    combined = f'{sheet_name} {potential_course} {text}'.lower()
    if hit(combined, r'(?:\buh\b|uh_|hertfordshire|bsc|beng|top[ -]?up\s+degree|degree)'):
        return 'UH Degree'
    if hit(combined, r'(?:\bhnd\b|hnd_|btec|higher\s+national\s+diploma)'):
        return 'HND'
    if hit(combined, r'(?:\bcait\b|cait_|applied\s+it)'):
        return 'CAIT'
    return ''


def check_2nd_call_priority(second_remarks):
    s2 = str(second_remarks or '').strip().lower()
    if not s2:
        return None
    if hit(s2, r'\b(?:reject(?:ed)?|not\s+interested|not\s+intersted|uni\s+selected'
               r'|registered\s+(?:in\s+|to\s+|at\s+)?(?:other|onther|another)'
               r'|joined\s+(?:other|onther|another)|selected\s+another\s+course|cut\s+the\s+call)\b'):
        return False, 0, 'Declined / Registered elsewhere on 2nd Call Follow-up', 'Declined / Not Interested'
    if hit(s2, r'\b(?:call\s+back\s+later|inform\s+later|will\s+inform|call\s+back|not\s+decided|not\s+answered)\b'):
        return False, 35, 'Follow-up required on 2nd Call: Not answered / requested callback', 'Follow-up Required'
    return None


def _rule_evaluate_education(text, course_tag, has_real_feedback):
    if hit(text, EDU_MISMATCH):
        return False, 0, 'Excluded: Not a suitable / available SLT education lead', 'Not a suitable education lead'

    tag = f' ({course_tag})' if course_tag else ''

    if hit(text, r'\b(?:registered|registration\s+(?:confirmed|completed|done)|course\s+fee\s+paid|paid|14\s+payment|next\s+week\s+payment|deposit|register(?:ed)?\s+for\s+new\s+batch|enrolled|admission\s+confirmed)\b'):
        return True, 90, f'Highest Priority: Customer made a payment or confirmed admission{tag}', 'Potential Lead'

    if hit(text, r'\b(?:will\s+register|ready\s+to\s+register|will\s+apply|wants?\s+to\s+register|visiting\s+campus\s+to\s+register|coming\s+for\s+registration|enrolling\s+next\s+batch|joining\s+next\s+batch|join\s+the\s+next\s+batch|will\s+join\s+next\s+intake)\b'):
        return True, 70, f'High Intent: Customer intends to register{tag}', 'Potential Lead'

    if hit(text, r'\b(?:sent\s+(?:me\s+)?(?:his|her)?\s*transcripts?|transcripts?\s+(?:sent|submitted)|pending\s+approval)\b'):
        return True, 70, f'Warm Lead: Academic transcripts submitted (pending approval){tag}', 'Potential Lead'

    has_eligibility = hit(text, r'\b(?:nvq(?:\s+level\s+[4-7])?|slt\s+staff|staff\s+child|al\s+maths|a/l\s+(?:passed|maths|results|bio|commerce|tech)|al\s+(?:bio|commerce|comz|art|arts|tech)|pending\s+a/?l|icbt|hnd\s+completed|completed\s+diploma|german\s+tec)\b')
    has_course_interest = hit(text, r'\b(?:interested\s+in|looking\s+for|seeking|applying\s+for|inquired\s+about|wants?\s+(?:to\s+do|to\s+join)|top[ -]?up|degree|hnd|cait|foundation|weekend|part\s+time)\b')

    if has_eligibility and (has_course_interest or course_tag):
        return True, 70, f'High Intent / Qualified candidate (Academic eligibility with course interest){tag}', 'Potential Lead'

    if has_eligibility:
        return False, 30, 'Eligibility noted (NVQ/AL/Staff): Pending course selection', 'Follow-up Required'

    if hit(text, r'\b(?:next\s+intake|march\s+intake|october\s+intake|weekend\s+batch|evening\s+batch|intake\s+details|intake)\b'):
        return True, 50, f'Customer inquired about upcoming intake / batch schedule{tag}', 'Potential Lead'

    if has_real_feedback and hit(text, r'\b(?:interested\s+in|looking\s+for|seeking|applying\s+for|inquired\s+about|wants?\s+(?:to\s+do|to\s+join|details)|request(?:ed)?\s+(?:for\s+)?(?:hnd|cait|uh|degree|top[ -]?up|foundation)|weekend\s+batch|online\s+course)\b'):
        return True, 50, f'Customer expressed specific course interest{tag}', 'Potential Lead'

    if hit(text, r'\b(?:callback\s+requested|call\s+back|asked\s+to\s+call|call\s+tomorrow|call\s+after\s+\d+|wants\s+course\s+counselling)\b'):
        return True, 50, f'Callback requested for course counselling{tag}', 'Potential Lead'

    if hit(text, r'\b(?:sent\s+details|details\s+shared|whatsapp|wtsp|watsapp)\b'):
        return False, 20, 'Details sent via WhatsApp only', 'Low intent / general inquiry excluded'

    return False, 0, 'Insufficient qualification evidence in feedback', 'Low intent / general inquiry excluded'


def _rule_evaluate_business(text):
    # Exclude fault complaints / billing issues / competitor switches
    if hit(text, r'\b(?:issue|fault|not\s+working|broken|billing|complain(?:t)?|changed\s+bb\s+pw|get\s+dialog)\b'):
        return False, 0, 'Excluded: Technical fault / billing / non-sales inquiry', 'Low intent / general inquiry excluded'

    if hit(text, r'\b(?:payment\s+(?:collected|received|made)|paid|deposit\s+(?:collected|paid|received)|advance\s+(?:collected|paid)|(?:\d+(?:,\d+)?\s*(?:/=|rs\.?|lkr))\s*(?:collected|paid|received))\b'):
        return True, 90, 'Payment/Deposit collected', 'Potential Lead'

    if hit(text, r'\b(?:applied\s+for\s+an?\s+ff?tth|applied(?:\s+for)?|application\b.*?\b(?:submitted|collected)|order\s+(?:placed|confirmed)|(?:contract|agreement)\s+(?:signed|confirmed)|signed\s+(?:contract|agreement))\b'):
        return True, 90, 'Order/Application submitted or contract signed', 'Potential Lead'

    if hit(text, r'(?:site\s+survey(?:\s+(?:requested|arranged|done))?|visit\s+arranged|site\s+visit\s+arranged|customer\s+visit\s+on|visit\s+arranged\s+on|customer\s+will\s+give\s+date\s+for\s+site\s+visit|site\s+visit|technical\s+visit|meeting\s+arranged|appointment\s+scheduled)'):
        return True, 70, 'Warm Lead: Site visit arranged / site survey arranged or customer visit scheduled', 'Potential Lead'

    if hit(text, r'\b(?:(?:requested|wants?|needs?)\s+quotation|quotation\s+(?:requested|sent|needed)|requested\s+quote|proposal\s+(?:requested|sent)|commercial\s+proposal|feasibility\s+(?:check|requested|done|approved))\b'):
        return True, 70, 'Quotation/Commercial proposal requested or feasibility verified', 'Potential Lead'

    if hit(
        text,
        r'\b(?:dia\b|dedicated\s+internet(?:\s+access)?|ip[ -]?vpn|leased\s+line|point\s+to\s+point|p2p\b|mpls\b'
        r'|pabx\b|cloud\s+pbx|hosted\s+pbx|sip\s+trunk|hunting\s+line|e1\s+line|pri\s+line|enterprise\s+voice'
        r'|biz\s+broadband|business\s+broadband|business\s+fiber|corporate\s+package'
        r'|(?:new|need|want|request(?:ed)?|reconnection\s+of)\s+(?:a\s+)?(?:fiber|fibre|ftth|ffth|fth|fttb|voice\s+line|telephone\s+wiring|lan\s+cabl(?:e|ing)|network(?:ing)?\s+cabl(?:e|ing))'
        r'|(?:fiber|fibre|ftth|ffth|fth)\s+(?:line\s+)?(?:requested|arranged|connection|reconnection)'
        r'|(?:upgrade|need\s+upgrade)\s+(?:bb|broadband|fiber|fibre)\s+package'
        r'|connection\s+requested)\b'
    ):
        return True, 50, 'Specific enterprise connectivity / wiring inquiry or connection requested', 'Potential Lead'

    return False, 0, '', 'Low intent / general inquiry excluded'


def _rule_evaluate_broadband(text):
    if hit(text, INFRA_BLOCKER) or hit(text, r'\bno\s+(?:fiber|fibre|ftth|coverage|dp|fdp)\b'):
        return False, 0, 'Infrastructure blocker: Network capacity or coverage pending (DP Full / FDP Pending / No Fiber)', 'Infrastructure Hold'
    if hit(text, r'\b(?:issue|fault|not\s+working|broken|billing|bill\s+problem|complain(?:t)?)\b'):
        return False, 0, 'Excluded: Technical fault / billing complaint', 'Low intent / general inquiry excluded'
    if hit(text, r'\b(?:payment\s+(?:collected|received|made|done)|paid|deposit\s+(?:collected|paid|received)|advance\s+(?:collected|paid|received)|(?:\d+(?:,\d+)?\s*(?:/=|rs\.?|lkr))\s*(?:collected|paid|received)|agreed\s+to\s+pay|payment\s+pending)\b'):
        return True, 90, 'Payment/Deposit collected', 'Potential Lead'
    if hit(text, r'\b(?:applied(?:\s+for)?|application\b.*?\b(?:submitted|collected)|order\s+(?:placed|confirmed))\b'):
        return True, 90, 'Order/Application submitted', 'Potential Lead'
    if hit(text, r'\b(?:migration\s+(?:requested|confirmed|arranged)|(?:copper|megaline|lte)\s+(?:to\s+fiber|migration)|upgrade\s+(?:to\s+fiber|from\s+(?:copper|megaline|lte))|change\s+the\s+ownerhip|requests?\s+a\s+fiber|feasibility\s+approved|ready\s+to\s+(?:pay|connect|install)|visit\s+to\s+the\s+office|will\s+visit|need\s+to\s+visit|will\s+send\s+location)\b'):
        return True, 70, 'Fiber migration requested or customer ready for connection', 'Potential Lead'
    if hit(text, r'\b(?:fiber|fibre|ftth|ffth|fth|fttb|fttc|fttx|peotv|5g\s+router|new\s+connection|connection\s+requested)\b'):
        return True, 60, 'Specific connection request / Meeting arranged', 'Potential Lead'
    return False, 0, '', 'Low intent / general inquiry excluded'


def rule_based_evaluate(category, feedback, extra, call_status, created_at,
                        potential_level, potential_course, sheet_name):
    """Pure regex rule engine — used as fallback when Gemini is unavailable."""
    fb = str(feedback or '').strip()
    extra = str(extra or '').strip()
    call = str(call_status or '').strip()
    p_level = str(potential_level or '').strip().upper()
    p_course = str(potential_course or '').strip()

    has_real_feedback = bool(fb or extra)
    text = ' | '.join(v for v in (fb, extra, call, p_course) if v).lower()

    if not text and not p_level:
        return False, 0, '', 'No feedback evidence'

    if hit(text, r'\b(?:already\s+(?:installed|connected|enrolled|have|available)'
                 r'|installation\s+completed|connection\s+activated|course\s+completed)\b'):
        return False, 0, '', 'Already completed'

    if hit(call, r'\b(?:wrong\s+number|invalid\s+number)\b'):
        return False, 0, '', 'Declined / Not Interested'

    if category == 'education':
        second_call_result = check_2nd_call_priority(extra)
        if second_call_result is not None:
            return second_call_result

    has_negative = hit(text, NEGATIVE)
    has_positive = has_positive_evidence(category, text)

    if has_negative:
        if has_positive:
            return False, 25, 'Conflicting evidence: Positive interest recorded alongside negative remarks (requires manual review)', 'Manual Review - Conflicting Evidence'
        return False, 0, '', 'Declined / Not Interested'

    if category in ['broadband', 'business'] and hit(text, INFRA_BLOCKER):
        return False, 0, 'Infrastructure blocker: Network capacity or coverage pending (DP Full / FDP Pending / No Coverage)', 'Infrastructure Hold'

    if hit(text, FOLLOW_UP_AMBIGUOUS):
        is_confirmed = hit(text, r'\b(?:course\s+fee\s+paid|paid|payment\s+collected|\d+\s*[/=]\s*collected|order\s+confirmed|contract\s+signed|agreement\s+signed)\b')
        if not is_confirmed:
            return False, 35, 'Follow-up required: Customer undecided / requested callback later', 'Follow-up Required'

    course_tag = detect_education_course(sheet_name, p_course, text)

    if category == 'education':
        cat_selected, cat_score, cat_reason, cat_disp = _rule_evaluate_education(text, course_tag, has_real_feedback)
    elif category == 'business':
        cat_selected, cat_score, cat_reason, cat_disp = _rule_evaluate_business(text)
    elif category == 'broadband':
        cat_selected, cat_score, cat_reason, cat_disp = _rule_evaluate_broadband(text)
    else:
        return False, 0, '', 'Unknown category'

    if cat_disp in ['Not a suitable education lead', 'Infrastructure Hold']:
        return cat_selected, cat_score, cat_reason, cat_disp

    support_delta = 0
    base_flag_reason = ''
    if p_level == 'H':
        if cat_score > 0:
            support_delta = 10
            base_flag_reason = ' (High Potential Flag)'
        else:
            cat_score = 100
            base_flag_reason = 'Marked as High Potential Lead (H)'
            cat_disp = 'Potential Lead'
    elif p_level == 'M':
        if cat_score > 0:
            support_delta = 5
            base_flag_reason = ' (Medium Potential Flag)'
        else:
            cat_score = 50
            base_flag_reason = 'Marked as Medium Potential Lead (M)'
            cat_disp = 'Potential Lead'
    elif p_level == 'L':
        if cat_score > 0:
            support_delta = -5

    total_score = max(0, min(100, cat_score + support_delta))
    reason = f'{cat_reason}{base_flag_reason}'.strip()

    if total_score < 50:
        return False, total_score, reason, cat_disp

    if created_at:
        try:
            date = datetime.fromisoformat(str(created_at).replace('Z', '+00:00'))
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - date).days
            if age > 30:
                total_score = max(0, total_score - 10)
                reason += ' (Historical lead)'
        except (ValueError, TypeError):
            pass

    if total_score < 50:
        return False, total_score, reason, 'Historical lead requires reconfirmation'

    return True, total_score, reason, 'Potential Lead'