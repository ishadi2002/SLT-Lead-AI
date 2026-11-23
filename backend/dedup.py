"""
Duplicate Lead Prevention — BRD BR-12 / Section 7.0 (BPMS IAP 089).

Prevents duplicate CRM lead creation on reprocessing by tracking
previously processed leads keyed by leadgen_id, normalised phone,
and email.

Storage: in-memory dict with optional JSON file persistence.
"""

import json
import logging
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def _normalise_phone(phone: str) -> str:
    """Normalise phone to pure digits for dedup comparison."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("94") and len(digits) >= 11:
        return digits
    if digits.startswith("0") and len(digits) == 10:
        return "94" + digits[1:]
    return digits


def _normalise_email(email: str) -> str:
    """Normalise email to lowercase stripped form."""
    return (email or "").strip().lower()


class DuplicateStore:
    """In-memory + optional persistent duplicate registry.

    Keys leads by leadgen_id, normalised phone, and normalised email.
    Any match means the lead was already processed.
    """

    def __init__(self, persist_path: Optional[str] = None):
        self._lock = threading.Lock()
        self._store: dict[str, dict] = {}  # key → record
        self._persist_path = persist_path or os.environ.get(
            "DEDUP_PERSIST_FILE", ""
        ).strip()
        if self._persist_path:
            self._load()

    def _load(self):
        """Load persisted dedup data from JSON file."""
        path = Path(self._persist_path)
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._store = data if isinstance(data, dict) else {}
                logger.info(
                    "Dedup store loaded %d entries from %s",
                    len(self._store),
                    path,
                )
            except Exception as exc:
                logger.warning("Failed to load dedup store: %s", exc)
                self._store = {}
        else:
            logger.debug("Dedup persist file not found, starting empty: %s", path)

    def _save(self):
        """Persist current dedup data to JSON file."""
        if not self._persist_path:
            return
        try:
            path = Path(self._persist_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._store, f, indent=2, default=str)
        except Exception as exc:
            logger.warning("Failed to persist dedup store: %s", exc)

    def _keys_for_lead(self, lead: dict) -> list[str]:
        """Generate all dedup keys for a lead record."""
        keys = []

        leadgen_id = str(lead.get("leadgen_id", "") or "").strip()
        if leadgen_id:
            keys.append(f"lgid:{leadgen_id}")

        phone = _normalise_phone(lead.get("phone", "") or lead.get("phone_number", ""))
        if phone and len(phone) >= 9:
            keys.append(f"phone:{phone}")

        email = _normalise_email(lead.get("email", ""))
        if email and "@" in email:
            keys.append(f"email:{email}")

        return keys

    def is_duplicate(self, lead: dict) -> bool:
        """Check if any dedup key for this lead already exists.

        Returns True if the lead was already processed.
        """
        keys = self._keys_for_lead(lead)
        if not keys:
            return False  # No identifiers — cannot determine duplicacy

        with self._lock:
            return any(k in self._store for k in keys)

    def get_existing(self, lead: dict) -> Optional[dict]:
        """Return the existing record for a duplicate lead, if any."""
        keys = self._keys_for_lead(lead)
        with self._lock:
            for k in keys:
                if k in self._store:
                    return self._store[k]
        return None

    def register(self, lead: dict, outcome: dict) -> None:
        """Register a processed lead with its creation outcome.

        Parameters
        ----------
        lead : dict
            The original lead data.
        outcome : dict
            The CRM creation outcome (success, reference, error, etc.).
        """
        keys = self._keys_for_lead(lead)
        if not keys:
            return

        record = {
            "name": lead.get("name", ""),
            "phone": lead.get("phone", ""),
            "email": lead.get("email", ""),
            "leadgen_id": lead.get("leadgen_id", ""),
            "outcome": outcome,
            "processed_at": datetime.now(timezone.utc).isoformat(),
        }

        with self._lock:
            for k in keys:
                self._store[k] = record
            self._save()

        logger.debug(
            "Dedup: registered lead '%s' with %d keys.",
            lead.get("name", "?"),
            len(keys),
        )

    def clear(self) -> None:
        """Clear all dedup records (for testing)."""
        with self._lock:
            self._store.clear()
            self._save()

    @property
    def size(self) -> int:
        """Return the number of tracked dedup keys."""
        with self._lock:
            return len(self._store)


# ── Module-level singleton ───────────────────────────────────────────────────
_dedup_store: Optional[DuplicateStore] = None


def get_dedup_store() -> DuplicateStore:
    global _dedup_store
    if _dedup_store is None:
        _dedup_store = DuplicateStore()
    return _dedup_store
