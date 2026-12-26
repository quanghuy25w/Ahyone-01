"""Evaluation-only SQLite profile seeding helper (D-12 §0.3).

IMPORTANT: Must reside exclusively under eval/ and NEVER be imported by runtime modules (cli.py, agent/, tools/).
"""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any
import uuid

from agent.memory import ALLOWED_PROFILE_ATTRIBUTES, PROFILE_COLUMNS


_EVAL_PROFILE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS profile (
    memory_id    TEXT PRIMARY KEY,
    subject      TEXT NOT NULL CHECK (subject = 'user'),
    attribute    TEXT NOT NULL CHECK (
                     attribute IN (
                         'display_name',
                         'reply_language',
                         'reply_style',
                         'notes_folder',
                         'note_extension'
                     )
                 ),
    value        TEXT NOT NULL CHECK (length(trim(value)) > 0),
    evidence     TEXT NOT NULL CHECK (length(trim(evidence)) > 0),
    source       TEXT NOT NULL CHECK (source = 'user_turn'),
    source_trust TEXT NOT NULL CHECK (source_trust = 'trusted'),
    status       TEXT NOT NULL CHECK (status IN ('candidate', 'confirmed')),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_profile_unique_confirmed
    ON profile(subject, attribute)
    WHERE status = 'confirmed';

CREATE UNIQUE INDEX IF NOT EXISTS idx_profile_unique_candidate
    ON profile(subject, attribute)
    WHERE status = 'candidate';
"""


def seed_eval_profile_db(db_path: Path, entries: list[dict[str, Any]]) -> None:
    """Create and seed a disposable 10-column profile.sqlite3 database for evaluation runs only."""
    target = Path(db_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()

    conn = sqlite3.connect(str(target), isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA secure_delete = ON")
        conn.executescript(_EVAL_PROFILE_SCHEMA_SQL)
        cols = tuple(str(r[1]) for r in conn.execute("PRAGMA table_info(profile)").fetchall())
        if cols != PROFILE_COLUMNS:
            raise ValueError(f"Seeded profile schema mismatch: {cols}")

        conn.execute("BEGIN IMMEDIATE")
        for item in entries:
            attr = str(item["attribute"])
            if attr not in ALLOWED_PROFILE_ATTRIBUTES:
                raise ValueError(f"Invalid seed attribute: {attr!r}")
            val = str(item["value"])
            status = str(item.get("status", "confirmed"))
            if status not in {"candidate", "confirmed"}:
                raise ValueError(f"Invalid seed status: {status!r}")
            ev = str(item.get("evidence") or f"eval_seed:{attr}={val}")
            mem_id = str(item.get("memory_id") or uuid.uuid4().hex[:16])
            conn.execute(
                """
                INSERT INTO profile (
                    memory_id, subject, attribute, value, evidence,
                    source, source_trust, status, created_at, updated_at
                ) VALUES (?, 'user', ?, ?, ?, 'user_turn', 'trusted', ?, ?, ?)
                """,
                (mem_id, attr, val, ev, status, now, now),
            )
        conn.execute("COMMIT")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
