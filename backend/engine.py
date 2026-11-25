"""
SLT Lead Qualification Engine — Coordinator.
Routes leads through pre-exclusions, Gemini AI, and rule-based fallback.

Updated for BRD BPMS IAP 089: adds priority derivation (Section 5.0 No.10)
and returns enriched qualification results.
"""

import logging
import re
from datetime import datetime, timezone

from scoring import (
    GEMINI_AVAILABLE as _GEMINI_AVAILABLE,
    ask_gemini,
    check_hard_exclusions,
    get_model as _get_model,
    rule_based_evaluate,
)
from scoring.filters import hit
from crm_mapper import derive_priority

logger = logging.getLogger(__name__)


def is_iso_date_or_slug(value: str) -> bool:
    """Helper to detect date/time stamps or slug strings instead of human names."""
    s = str(value or "").strip()
    return bool(
        re.match(r"^\d{4}[-/]\d{1,2}", s)
        or re.match(r"^[a-z0-9]+(?:_[a-z0-9]+)+$", s)
        or s.startswith(("hnd_", "degree_", "course_", "bsc_"))
    )


def _apply_recency_penalty(score: int, reason: str, created_at: str) -> tuple[int, str]:
    if not created_at:
        return score, reason
    try:
        date = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - date).days
        if age > 30:
            score = max(0, score - 10)
            reason += " (Historical lead)"
    except (ValueError, TypeError):
        pass
    return score, reason


def evaluate(
    category,
    feedback,
    extra="",
    call_status="",
    created_at="",
    potential_level="",
    potential_course="",
    sheet_name="",
):
    """
    Main entry point.
    Returns: (selected: bool, score: int, reason: str, disposition: str)

    The 4-tuple return is preserved for backward compatibility with all
    existing parsers and tests.  For CRM integration, callers can also
    use ``evaluate_for_crm()`` which returns an enriched dict.
    """
    # 0. Strict Pre-Qualification Exclusions
    excluded = check_hard_exclusions(category, feedback, extra, call_status, potential_level)
    if excluded is not None:
        return excluded

    # 1. Try Gemini AI
    gemini_result = ask_gemini(
        category=category,
        feedback=feedback,
        extra=extra,
        call_status=call_status,
        potential_level=str(potential_level or "").upper(),
        potential_course=str(potential_course or ""),
        sheet_name=str(sheet_name or ""),
    )

    if gemini_result is not None:
        score = gemini_result["score"]
        reason = gemini_result["reason"]
        if gemini_result["selected"]:
            score, reason = _apply_recency_penalty(score, reason, created_at)

        selected = score >= 50
        disposition = gemini_result["disposition"]
        if not selected and disposition == "Potential Lead":
            disposition = "Follow-up Required"

        return selected, score, reason, disposition

    # 2. Fallback to Rule Engine
    logger.info("Using rule-based fallback for lead in category=%s", category)
    return rule_based_evaluate(
        category, feedback, extra, call_status, created_at,
        potential_level, potential_course, sheet_name,
    )


def evaluate_for_crm(
    category: str,
    feedback: str,
    extra: str = "",
    call_status: str = "",
    created_at: str = "",
    potential_level: str = "",
    potential_course: str = "",
    sheet_name: str = "",
) -> dict:
    """Enriched evaluation returning a dict with BRD-mandated priority.

    Returns dict with keys:
        selected, score, reason, disposition, priority, qualified
    """
    selected, score, reason, disposition = evaluate(
        category, feedback, extra, call_status,
        created_at, potential_level, potential_course, sheet_name,
    )

    priority = derive_priority(score) if selected else "Low"

    return {
        "selected": selected,
        "score": score,
        "reason": reason,
        "disposition": disposition,
        "priority": priority,
        "qualified": selected,  # BRD: qualified = selected by engine
    }
