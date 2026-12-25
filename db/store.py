"""SQLite staging queue: the hand-off point between the folders.

  ai/   writes rows as 'pending'
  you   review them and set 'approved'      (python -m db approve ...)
  sync/ reads 'approved', sends to Codebase, sets 'created' or 'failed'

Allowed values live here and nowhere else; ai/ imports them.
"""
import os
import sqlite3

DB_PATH = os.environ.get("TICKETS_DB", "tickets.db")

TYPES = ("bug", "enhancement", "task")
PRIORITIES = ("critical", "high", "normal", "low")
STATUSES = ("pending", "approved", "created", "failed")


def _one_of(values):
    return ", ".join(f"'{v}'" for v in values)


SCHEMA = f"""
CREATE TABLE IF NOT EXISTS tickets (
    id                 INTEGER PRIMARY KEY,
    summary            TEXT NOT NULL CHECK (trim(summary) <> ''),
    description        TEXT NOT NULL DEFAULT '',
    type               TEXT NOT NULL CHECK (type IN ({_one_of(TYPES)})),
    priority           TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ({_one_of(PRIORITIES)})),
    assignee           TEXT,
    source_text        TEXT,
    status             TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ({_one_of(STATUSES)})),
    codebase_ticket_id INTEGER,
    error              TEXT,
    created_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)"""


def connect(path=DB_PATH):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # ai/ and sync/ can use the file at the same time
    conn.execute(SCHEMA)
    return conn


def add_tickets(conn, tickets, source_text=None):
    """Insert ticket dicts as 'pending'. All or nothing. Returns the new ids."""
    with conn:
        return [
            conn.execute(
                "INSERT INTO tickets (summary, description, type, priority, assignee, source_text)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (t["summary"], t.get("description", ""), t["type"], t.get("priority", "normal"),
                 t.get("assignee") or None, source_text),
            ).lastrowid
            for t in tickets
        ]


def list_tickets(conn, status=None):
    if status:
        return conn.execute("SELECT * FROM tickets WHERE status = ? ORDER BY id", (status,)).fetchall()
    return conn.execute("SELECT * FROM tickets ORDER BY id").fetchall()


def approve(conn, ids=None):
    """Move pending (or failed, to retry) rows to 'approved'. ids=None approves all. Returns count."""
    sql = "UPDATE tickets SET status = 'approved', error = NULL WHERE status IN ('pending', 'failed')"
    params = ()
    if ids is not None:
        sql += f" AND id IN ({','.join('?' * len(ids))})"
        params = tuple(ids)
    with conn:
        return conn.execute(sql, params).rowcount
