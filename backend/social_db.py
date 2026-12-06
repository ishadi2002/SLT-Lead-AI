import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "slt_leads.db"
SL_TIMEZONE = timezone(timedelta(hours=5, minutes=30))


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_social_db() -> None:
    """Create the social_leads SQLite table if it does not exist."""
    with _get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS social_leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                leadgen_id TEXT,
                source TEXT NOT NULL,
                category TEXT,
                name TEXT,
                phone TEXT,
                email TEXT,
                city TEXT,
                feedback TEXT,
                score INTEGER DEFAULT 0,
                priority TEXT,
                disposition TEXT,
                reason TEXT,
                qualified INTEGER DEFAULT 0,
                crm_status TEXT,
                rtom_area TEXT,
                crm_reference TEXT,
                received_at TEXT NOT NULL,
                raw_json TEXT
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_social_source_time ON social_leads(source, received_at DESC)"
        )
        conn.commit()


def normalize_platform(source: str) -> str:
    s = (source or "").strip().lower()
    if "insta" in s or s == "ig":
        return "Instagram"
    if "link" in s or s == "li":
        return "LinkedIn"
    return "Facebook"


def save_social_lead(record: dict) -> dict:
    """Insert a processed social lead with received timestamp into SQLite."""
    received_at = record.get("received_at") or datetime.now(SL_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")
    source = normalize_platform(record.get("source", "Facebook"))

    with _get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO social_leads (
                leadgen_id, source, category, name, phone, email, city, feedback,
                score, priority, disposition, reason, qualified,
                crm_status, rtom_area, crm_reference, received_at, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(record.get("leadgen_id") or ""),
                source,
                str(record.get("category") or ""),
                str(record.get("name") or "Unknown"),
                str(record.get("phone") or ""),
                str(record.get("email") or ""),
                str(record.get("city") or ""),
                str(record.get("feedback") or ""),
                int(record.get("score") or 0),
                str(record.get("priority") or ""),
                str(record.get("disposition") or ""),
                str(record.get("reason") or ""),
                1 if record.get("qualified") else 0,
                str(record.get("crm_status") or ""),
                record.get("rtom_area"),
                record.get("crm_reference"),
                received_at,
                json.dumps(record, default=str),
            ),
        )
        conn.commit()
        record["db_id"] = cur.lastrowid
        record["source"] = source
        record["received_at"] = received_at
    return record


def list_social_leads(source: str | None = None, limit: int = 500) -> list[dict]:
    """Fetch stored leads ordered by newest received_at first."""
    with _get_conn() as conn:
        if source and source.strip().lower() != "all":
            plat = normalize_platform(source)
            rows = conn.execute(
                "SELECT * FROM social_leads WHERE source = ? ORDER BY id DESC LIMIT ?",
                (plat, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM social_leads ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()

    results = []
    for row in rows:
        item = dict(row)
        item["qualified"] = bool(item["qualified"])
        results.append(item)
    return results


def get_social_counts() -> dict:
    """Return total and per-platform lead counts from SQLite."""
    counts = {"Facebook": 0, "Instagram": 0, "LinkedIn": 0, "total": 0}
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT source, COUNT(*) AS cnt FROM social_leads GROUP BY source"
        ).fetchall()
    for r in rows:
        src = r["source"]
        cnt = int(r["cnt"])
        counts[src] = cnt
        counts["total"] += cnt
    return counts