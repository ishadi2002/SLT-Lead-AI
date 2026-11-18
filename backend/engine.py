"""
SLT Lead Qualification Engine — Coordinator.
Routes leads through pre-exclusions, Gemini AI, and rule-based fallback.
"""

import logging
from datetime import datetime, timezone

from scoring import (
    GEMINI_AVAILABLE as _GEMINI_AVAILABLE,
    ask_gemini,
    check_hard_exclusions,
    get_model as _get_model,
    rule_based_evaluate,
)

logger = logging.getLogger(__name__)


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