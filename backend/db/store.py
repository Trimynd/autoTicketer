"""SQLite staging queue: the hand-off point between the folders.

  web app  saves a ticket as 'approved' when you click Approve   (api/)
  CLI      saves 'pending'; python -m db approve ... sets 'approved'
  git/     reads 'approved', sends to the tracker, sets 'created' or 'failed'

Each person logs in to the web app; tickets they approve carry their user_id and
only they see them there. Users are added with: python -m db adduser NAME

Allowed values live here and nowhere else; ai/ and api/ import them.
"""
import hashlib
import hmac
import os
import secrets
import sqlite3

# Next to backend/, wherever the caller runs from (Claude starts the MCP server elsewhere).
DB_PATH = os.environ.get("TICKETS_DB", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tickets.db"))

TYPES = ("bug", "enhancement", "task")
PRIORITIES = ("critical", "high", "normal", "low")
STATUSES = ("pending", "approved", "created", "failed")
SESSION_DAYS = 7
ITERATIONS = 600_000  # PBKDF2-SHA256, OWASP 2023 minimum


def _one_of(values):
    return ", ".join(f"'{v}'" for v in values)


SCHEMA = f"""
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (trim(username) <> ''),
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mcp_clients (
    id           TEXT PRIMARY KEY,
    user_id      INTEGER REFERENCES users(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    version      TEXT,
    connected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS locks (
    name  TEXT PRIMARY KEY,
    until TEXT NOT NULL
);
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
    created_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    user_id            INTEGER REFERENCES users(id)
);"""


def connect(path=DB_PATH):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # ai/ and sync/ can use the file at the same time
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    if "user_id" not in {c["name"] for c in conn.execute("PRAGMA table_info(tickets)")}:
        try:  # tickets.db made before logins existed
            conn.execute("ALTER TABLE tickets ADD COLUMN user_id INTEGER REFERENCES users(id)")
        except sqlite3.OperationalError:
            pass  # another process added it first
    return conn


# ---------- users and sessions ----------

def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def _password_ok(password, stored):
    _, iterations, salt, digest = stored.split("$")
    got = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    return hmac.compare_digest(got.hex(), digest)


_dummy_hash = None


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()  # a leaked DB gives no usable sessions


def add_user(conn, username, password):
    with conn:
        return conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)", (username.strip(), hash_password(password))
        ).lastrowid


def set_password(conn, username, password):
    """Returns False if there is no such user. Logs the user out everywhere."""
    with conn:
        user = conn.execute("SELECT id FROM users WHERE username = ?", (username.strip(),)).fetchone()
        if not user:
            return False
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), user["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
        return True


def list_users(conn):
    return conn.execute("SELECT id, username, created_at FROM users ORDER BY id").fetchall()


def login(conn, username, password):
    """Returns a new session token, or None if the name or password is wrong."""
    global _dummy_hash
    user = conn.execute("SELECT id, password_hash FROM users WHERE username = ?", (username.strip(),)).fetchone()
    if not user:  # still do the slow hash, so a wrong name takes as long as a wrong password
        _dummy_hash = _dummy_hash or hash_password(secrets.token_hex(8))
        _password_ok(password, _dummy_hash)
        return None
    if not _password_ok(password, user["password_hash"]):
        return None
    token = secrets.token_urlsafe(32)
    with conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= datetime('now')")
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, datetime('now', ?))",
            (_token_hash(token), user["id"], f"+{SESSION_DAYS} days"),
        )
    return token


def session_user(conn, token):
    """The logged-in user (id, username) for a session token, or None."""
    if not token:
        return None
    return conn.execute(
        "SELECT u.id, u.username FROM sessions s JOIN users u ON u.id = s.user_id"
        " WHERE s.token_hash = ? AND s.expires_at > datetime('now')",
        (_token_hash(token),),
    ).fetchone()


def logout(conn, token):
    with conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


# ---------- MCP connections (mcp_server.py writes, the web app reads) ----------

MCP_FRESH_SECONDS = 45  # mcp_server.py checks in every 15 s; quieter than this means gone


def mcp_connect(conn, client_id, user_id, name, version=None):
    with conn:
        conn.execute("DELETE FROM mcp_clients WHERE last_seen < datetime('now', '-1 day')")
        conn.execute(
            "INSERT OR REPLACE INTO mcp_clients (id, user_id, name, version) VALUES (?, ?, ?, ?)",
            (client_id, user_id, name, version),
        )


def mcp_seen(conn, client_id):
    with conn:
        conn.execute("UPDATE mcp_clients SET last_seen = CURRENT_TIMESTAMP WHERE id = ?", (client_id,))


def mcp_disconnect(conn, client_id):
    with conn:
        conn.execute("DELETE FROM mcp_clients WHERE id = ?", (client_id,))


def mcp_clients(conn, user_id):
    """Apps connected to mcp_server.py for this user right now, oldest first."""
    return conn.execute(
        "SELECT name, version, connected_at FROM mcp_clients"
        " WHERE user_id = ? AND last_seen > datetime('now', ?) ORDER BY connected_at",
        (user_id, f"-{MCP_FRESH_SECONDS} seconds"),
    ).fetchall()


# ---------- locks (one Codebase sync at a time, across processes) ----------

def try_lock(conn, name, seconds):
    """Take the named lock for `seconds`. False if someone else holds it. Expires by itself after a crash."""
    with conn:
        conn.execute("INSERT OR IGNORE INTO locks (name, until) VALUES (?, datetime('now', '-1 second'))", (name,))
        return conn.execute(
            "UPDATE locks SET until = datetime('now', ?) WHERE name = ? AND until <= datetime('now')",
            (f"+{seconds} seconds", name),
        ).rowcount == 1


def unlock(conn, name):
    with conn:
        conn.execute("UPDATE locks SET until = datetime('now', '-1 second') WHERE name = ?", (name,))


# ---------- tickets ----------


def add_tickets(conn, tickets, source_text=None, status="pending", user_id=None):
    """Insert ticket dicts. All or nothing. Returns the new ids.

    The web app saves on Approve, so it passes status='approved'; the CLI saves 'pending'.
    """
    with conn:
        return [
            conn.execute(
                "INSERT INTO tickets (summary, description, type, priority, assignee, source_text, status, user_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (t["summary"], t.get("description", ""), t["type"], t.get("priority", "normal"),
                 t.get("assignee") or None, source_text, status, user_id),
            ).lastrowid
            for t in tickets
        ]


def get_tickets(conn, ids):
    marks = ",".join("?" * len(ids))
    return conn.execute(f"SELECT * FROM tickets WHERE id IN ({marks}) ORDER BY id", tuple(ids)).fetchall()


def list_tickets(conn, status=None, user_id=None):
    """All tickets, or only one status and/or one user's (user_id=None means everyone's)."""
    sql, params = "SELECT * FROM tickets WHERE 1", []
    if status:
        sql, params = sql + " AND status = ?", params + [status]
    if user_id is not None:
        sql, params = sql + " AND user_id = ?", params + [user_id]
    return conn.execute(sql + " ORDER BY id", params).fetchall()


def approve(conn, ids=None, user_id=None):
    """Move pending (or failed, to retry) rows to 'approved'. ids=None approves all.
    With user_id, only that user's rows. Returns count."""
    sql = "UPDATE tickets SET status = 'approved', error = NULL WHERE status IN ('pending', 'failed')"
    params = ()
    if ids is not None:
        sql += f" AND id IN ({','.join('?' * len(ids))})"
        params = tuple(ids)
    if user_id is not None:
        sql += " AND user_id = ?"
        params += (user_id,)
    with conn:
        return conn.execute(sql, params).rowcount
