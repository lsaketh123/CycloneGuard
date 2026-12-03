"""
utils/db.py — SQLite database layer for rescue requests.

Uses parameterized queries throughout to prevent SQL injection.
Database file: cycloneguard.db (excluded from git).
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "cycloneguard.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS rescue_requests (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name_masked         TEXT NOT NULL,
    phone_masked        TEXT NOT NULL,
    location            TEXT NOT NULL,
    people              INTEGER NOT NULL DEFAULT 1,
    elderly             INTEGER NOT NULL DEFAULT 0,
    children            INTEGER NOT NULL DEFAULT 0,
    medical             INTEGER NOT NULL DEFAULT 0,
    description_masked  TEXT,
    priority_score      INTEGER NOT NULL DEFAULT 0,
    priority_label      TEXT NOT NULL DEFAULT 'Low',
    granite_reason      TEXT,
    status              TEXT NOT NULL DEFAULT 'Pending',
    assigned_by         TEXT,
    override_reason     TEXT,
    approved_at         TEXT,
    security_flag       TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
"""


@contextmanager
def _conn():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db() -> None:
    with _conn() as con:
        con.executescript(SCHEMA)


def insert_request(data: dict) -> int:
    """Insert a new rescue request. Returns the new row id."""
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        cur = con.execute(
            """INSERT INTO rescue_requests
               (name_masked, phone_masked, location, people, elderly, children,
                medical, description_masked, priority_score, priority_label,
                granite_reason, status, security_flag, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                data["name_masked"], data["phone_masked"], data["location"],
                data.get("people", 1), data.get("elderly", 0),
                data.get("children", 0), data.get("medical", 0),
                data.get("description_masked", ""),
                data.get("priority_score", 0), data.get("priority_label", "Low"),
                data.get("granite_reason", ""), "Pending",
                data.get("security_flag", ""),
                now, now,
            ),
        )
        return cur.lastrowid


def update_granite_reason(request_id: int, reason: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        con.execute(
            "UPDATE rescue_requests SET granite_reason=?, updated_at=? WHERE id=?",
            (reason, now, request_id),
        )


def get_all_requests() -> list[dict]:
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM rescue_requests ORDER BY priority_score DESC, created_at ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_request_by_id(request_id: int) -> dict | None:
    with _conn() as con:
        row = con.execute(
            "SELECT * FROM rescue_requests WHERE id=?", (request_id,)
        ).fetchone()
        return dict(row) if row else None


def update_status(request_id: int, new_status: str, actor: str = "") -> bool:
    now = datetime.now(timezone.utc).isoformat()
    valid = {"Pending", "Pending Approval", "Assigned", "Rescued"}
    if new_status not in valid:
        return False
    with _conn() as con:
        con.execute(
            "UPDATE rescue_requests SET status=?, assigned_by=?, updated_at=? WHERE id=?",
            (new_status, actor, now, request_id),
        )
    return True


def approve_assignment(request_id: int, admin_note: str = "") -> bool:
    """Set status to Assigned and record approval timestamp. Returns True on success."""
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        row = con.execute(
            "SELECT status FROM rescue_requests WHERE id=?", (request_id,)
        ).fetchone()
        if not row or row["status"] != "Pending Approval":
            return False
        con.execute(
            """UPDATE rescue_requests
               SET status='Assigned', approved_at=?, override_reason=?, updated_at=?
               WHERE id=?""",
            (now, admin_note, now, request_id),
        )
    return True


def override_priority(request_id: int, new_score: int, new_label: str, reason: str, actor: str) -> bool:
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        con.execute(
            """UPDATE rescue_requests
               SET priority_score=?, priority_label=?, override_reason=?,
                   assigned_by=?, updated_at=?
               WHERE id=?""",
            (new_score, new_label, reason, actor, now, request_id),
        )
    return True
