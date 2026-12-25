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
import threading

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
    id                TEXT PRIMARY KEY,
    user_id           INTEGER REFERENCES users(id) ON DELETE CASCADE,
    name              TEXT NOT NULL,
    version           TEXT,
    supports_sampling INTEGER NOT NULL DEFAULT 0,
    connected_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS mcp_draft_requests (
    id                  INTEGER PRIMARY KEY,
    user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target_client       TEXT NOT NULL DEFAULT '',
    message             TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'completed', 'cancelled')),
    drafts_json         TEXT,
    approved_ticket_ids TEXT NOT NULL DEFAULT '',
    handled_by          TEXT,
    created_at          TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at        TEXT
);
CREATE TABLE IF NOT EXISTS codebase_settings (
    user_id  INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    account  TEXT NOT NULL,
    username TEXT NOT NULL,
    api_key  TEXT NOT NULL,
    project  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tracker_connections (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT NOT NULL CHECK (trim(name) <> ''),
    provider   TEXT NOT NULL CHECK (provider IN ('codebase', 'gitlab', 'github')),
    account    TEXT NOT NULL DEFAULT '',
    username   TEXT NOT NULL DEFAULT '',
    api_key    TEXT NOT NULL DEFAULT '',
    project    TEXT NOT NULL DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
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
    category           TEXT NOT NULL DEFAULT '',
    tags               TEXT NOT NULL DEFAULT '',
    source_text        TEXT,
    status             TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ({_one_of(STATUSES)})),
    codebase_ticket_id INTEGER,
    error              TEXT,
    created_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    user_id            INTEGER REFERENCES users(id)
);"""


_INIT_LOCK = threading.Lock()
_INITIALIZED_DBS: set[str] = set()


def connect(path=DB_PATH):
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    key = ":memory:" if path == ":memory:" else os.path.abspath(str(path))
    if key == ":memory:" or key not in _INITIALIZED_DBS:
        with _INIT_LOCK:
            if key == ":memory:" or key not in _INITIALIZED_DBS:
                conn.execute("PRAGMA journal_mode=WAL")  # ai/ and sync/ can use the file at the same time
                conn.executescript(SCHEMA)
                ticket_cols = {c["name"] for c in conn.execute("PRAGMA table_info(tickets)")}
                if "user_id" not in ticket_cols:
                    try:  # tickets.db made before logins existed
                        conn.execute("ALTER TABLE tickets ADD COLUMN user_id INTEGER REFERENCES users(id)")
                    except sqlite3.OperationalError:
                        pass  # another process added it first
                if "category" not in ticket_cols:
                    try:
                        conn.execute("ALTER TABLE tickets ADD COLUMN category TEXT NOT NULL DEFAULT ''")
                    except sqlite3.OperationalError:
                        pass
                if "tags" not in ticket_cols:
                    try:
                        conn.execute("ALTER TABLE tickets ADD COLUMN tags TEXT NOT NULL DEFAULT ''")
                    except sqlite3.OperationalError:
                        pass
                if "supports_sampling" not in {c["name"] for c in conn.execute("PRAGMA table_info(mcp_clients)")}:
                    try:
                        conn.execute("ALTER TABLE mcp_clients ADD COLUMN supports_sampling INTEGER NOT NULL DEFAULT 0")
                    except sqlite3.OperationalError:
                        pass
                if "approved_ticket_ids" not in {c["name"] for c in conn.execute("PRAGMA table_info(mcp_draft_requests)")}:
                    try:
                        conn.execute("ALTER TABLE mcp_draft_requests ADD COLUMN approved_ticket_ids TEXT NOT NULL DEFAULT ''")
                    except sqlite3.OperationalError:
                        pass
                tc_sql = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='tracker_connections'"
                ).fetchone()
                if tc_sql and tc_sql["sql"] and "'github'" not in tc_sql["sql"]:
                    try:
                        conn.executescript(
                            "CREATE TABLE tracker_connections_new ("
                            " id INTEGER PRIMARY KEY,"
                            " user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
                            " name TEXT NOT NULL CHECK (trim(name) <> ''),"
                            " provider TEXT NOT NULL CHECK (provider IN ('codebase', 'gitlab', 'github')),"
                            " account TEXT NOT NULL DEFAULT '',"
                            " username TEXT NOT NULL DEFAULT '',"
                            " api_key TEXT NOT NULL DEFAULT '',"
                            " project TEXT NOT NULL DEFAULT '',"
                            " is_default INTEGER NOT NULL DEFAULT 0,"
                            " updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);"
                            "INSERT INTO tracker_connections_new SELECT * FROM tracker_connections;"
                            "DROP TABLE tracker_connections;"
                            "ALTER TABLE tracker_connections_new RENAME TO tracker_connections;"
                        )
                    except sqlite3.OperationalError:
                        pass
                if key != ":memory:":
                    _INITIALIZED_DBS.add(key)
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


def delete_user(conn, user_id):
    with conn:
        conn.execute("UPDATE tickets SET user_id = NULL WHERE user_id = ?", (user_id,))
        return conn.execute("DELETE FROM users WHERE id = ?", (user_id,)).rowcount > 0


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


# ---------- each person's CodebaseHQ connection ----------

def _migrate_legacy_codebase(conn, user_id):
    has_any = conn.execute("SELECT 1 FROM tracker_connections WHERE user_id = ? LIMIT 1", (user_id,)).fetchone()
    if has_any:
        return
    try:
        old = conn.execute("SELECT * FROM codebase_settings WHERE user_id = ?", (user_id,)).fetchone()
    except sqlite3.OperationalError:
        old = None
    if old and old["account"] and old["api_key"]:
        with conn:
            conn.execute(
                "INSERT INTO tracker_connections (user_id, name, provider, account, username, api_key, project, is_default)"
                " VALUES (?, ?, 'codebase', ?, ?, ?, ?, 1)",
                (user_id, f"{old['account']} ({old['project'] or 'default'})", old["account"], old["username"], old["api_key"], old["project"]),
            )


def list_connections(conn, user_id):
    _migrate_legacy_codebase(conn, user_id)
    return conn.execute(
        "SELECT id, user_id, name, provider, account, username, project, is_default, updated_at,"
        " (api_key <> '') AS has_api_key"
        " FROM tracker_connections WHERE user_id = ? ORDER BY is_default DESC, id",
        (user_id,),
    ).fetchall()


def get_connection_by_id(conn, conn_id):
    return conn.execute("SELECT * FROM tracker_connections WHERE id = ?", (conn_id,)).fetchone()


def get_connection(conn, user_id, conn_id=None, name=None, provider=None):
    _migrate_legacy_codebase(conn, user_id)
    if conn_id is not None:
        return conn.execute("SELECT * FROM tracker_connections WHERE user_id = ? AND id = ?", (user_id, conn_id)).fetchone()
    if name:
        return conn.execute(
            "SELECT * FROM tracker_connections WHERE user_id = ? AND lower(name) = lower(?)",
            (user_id, name.strip()),
        ).fetchone()
    if provider:
        return conn.execute(
            "SELECT * FROM tracker_connections WHERE user_id = ? AND provider = ? ORDER BY is_default DESC, id LIMIT 1",
            (user_id, provider),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM tracker_connections WHERE user_id = ? ORDER BY is_default DESC, id LIMIT 1",
        (user_id,),
    ).fetchone()


def save_connection(conn, user_id, name, provider, account, username, api_key, project, conn_id=None, is_default=False):
    _migrate_legacy_codebase(conn, user_id)
    with conn:
        if conn_id is not None:
            old = conn.execute("SELECT * FROM tracker_connections WHERE user_id = ? AND id = ?", (user_id, conn_id)).fetchone()
            if not old:
                raise ValueError("Connection not found.")
            final_key = api_key.strip() if api_key and api_key.strip() else old["api_key"]
            if is_default:
                conn.execute("UPDATE tracker_connections SET is_default = 0 WHERE user_id = ? AND provider = ?", (user_id, provider))
            conn.execute(
                "UPDATE tracker_connections SET name = ?, provider = ?, account = ?, username = ?, api_key = ?, project = ?,"
                " is_default = CASE WHEN ? THEN 1 ELSE is_default END, updated_at = CURRENT_TIMESTAMP"
                " WHERE user_id = ? AND id = ?",
                (name.strip(), provider, account.strip(), username.strip(), final_key, project.strip(), int(bool(is_default)), user_id, conn_id),
            )
            return conn_id

        has_same = conn.execute(
            "SELECT 1 FROM tracker_connections WHERE user_id = ? AND provider = ? LIMIT 1",
            (user_id, provider),
        ).fetchone()
        make_default = bool(is_default) or not has_same
        if make_default:
            conn.execute("UPDATE tracker_connections SET is_default = 0 WHERE user_id = ? AND provider = ?", (user_id, provider))
        return conn.execute(
            "INSERT INTO tracker_connections (user_id, name, provider, account, username, api_key, project, is_default)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, name.strip(), provider, account.strip(), username.strip(), api_key.strip(), project.strip(), int(make_default)),
        ).lastrowid


def set_default_connection(conn, user_id, conn_id):
    with conn:
        row = conn.execute("SELECT provider FROM tracker_connections WHERE user_id = ? AND id = ?", (user_id, conn_id)).fetchone()
        if not row:
            return False
        conn.execute("UPDATE tracker_connections SET is_default = 0 WHERE user_id = ? AND provider = ?", (user_id, row["provider"]))
        conn.execute("UPDATE tracker_connections SET is_default = 1 WHERE user_id = ? AND id = ?", (user_id, conn_id))
        return True


def delete_connection(conn, user_id, conn_id):
    with conn:
        return conn.execute("DELETE FROM tracker_connections WHERE user_id = ? AND id = ?", (user_id, conn_id)).rowcount > 0


def get_codebase_settings(conn, user_id):
    row = get_connection(conn, user_id, provider="codebase")
    if row:
        return row
    try:
        return conn.execute("SELECT * FROM codebase_settings WHERE user_id = ?", (user_id,)).fetchone()
    except sqlite3.OperationalError:
        return None


def save_codebase_settings(conn, user_id, account, username, api_key, project):
    existing = get_connection(conn, user_id, provider="codebase")
    save_connection(
        conn,
        user_id=user_id,
        name=existing["name"] if existing else f"{account} ({project or 'default'})",
        provider="codebase",
        account=account,
        username=username,
        api_key=api_key,
        project=project,
        conn_id=existing["id"] if existing else None,
        is_default=True,
    )


# ---------- MCP connections (mcp_server.py writes, the web app reads) ----------

MCP_FRESH_SECONDS = 45  # mcp_server.py checks in every 15 s; quieter than this means gone


def mcp_connect(conn, client_id, user_id, name, version=None, supports_sampling=False):
    with conn:
        conn.execute("DELETE FROM mcp_clients WHERE last_seen < datetime('now', '-1 day')")
        conn.execute(
            "INSERT OR REPLACE INTO mcp_clients (id, user_id, name, version, supports_sampling) VALUES (?, ?, ?, ?, ?)",
            (client_id, user_id, name, version, int(bool(supports_sampling))),
        )


def mcp_seen(conn, client_id):
    with conn:
        conn.execute("UPDATE mcp_clients SET last_seen = CURRENT_TIMESTAMP WHERE id = ?", (client_id,))


def mcp_heartbeat(conn, client_id, user_id, name, version=None, supports_sampling=False):
    """Refresh last_seen (and client metadata), inserting the row if it was missing."""
    flag = int(bool(supports_sampling))
    with conn:
        cur = conn.execute(
            "UPDATE mcp_clients SET user_id = ?, name = ?, version = ?, supports_sampling = ?, last_seen = CURRENT_TIMESTAMP WHERE id = ?",
            (user_id, name, version, flag, client_id),
        )
        if cur.rowcount == 0:
            conn.execute(
                "INSERT OR REPLACE INTO mcp_clients (id, user_id, name, version, supports_sampling) VALUES (?, ?, ?, ?, ?)",
                (client_id, user_id, name, version, flag),
            )


def mcp_disconnect(conn, client_id):
    with conn:
        conn.execute("DELETE FROM mcp_clients WHERE id = ?", (client_id,))


def mcp_clients(conn, user_id):
    """Apps connected to mcp_server.py for this user right now, oldest first."""
    return conn.execute(
        "SELECT name, version, supports_sampling, connected_at FROM mcp_clients"
        " WHERE user_id = ? AND last_seen > datetime('now', ?) ORDER BY connected_at",
        (user_id, f"-{MCP_FRESH_SECONDS} seconds"),
    ).fetchall()


# ---------- MCP draft requests (web app -> MCP agent -> web app drafts) ----------

def create_mcp_draft_request(conn, user_id, message, target_client="", drafts_json=None):
    with conn:
        rid = conn.execute(
            "INSERT INTO mcp_draft_requests (user_id, target_client, message, drafts_json) VALUES (?, ?, ?, ?)",
            (user_id, target_client.strip(), message.strip(), drafts_json),
        ).lastrowid
    return conn.execute("SELECT * FROM mcp_draft_requests WHERE id = ?", (rid,)).fetchone()


def get_mcp_draft_request(conn, req_id, user_id):
    return conn.execute(
        "SELECT * FROM mcp_draft_requests WHERE id = ? AND user_id = ?",
        (req_id, user_id),
    ).fetchone()


def mark_mcp_draft_request_approved(conn, req_id, user_id, ticket_ids, handled_by="", drafts_json=None):
    ids_json = ",".join(str(i) for i in ticket_ids)
    with conn:
        if drafts_json is not None:
            conn.execute(
                "UPDATE mcp_draft_requests"
                " SET status = 'completed', drafts_json = ?, approved_ticket_ids = ?, handled_by = ?,"
                " completed_at = CURRENT_TIMESTAMP"
                " WHERE id = ? AND user_id = ?",
                (drafts_json, ids_json, handled_by.strip(), req_id, user_id),
            )
        else:
            conn.execute(
                "UPDATE mcp_draft_requests"
                " SET status = 'completed', approved_ticket_ids = ?, handled_by = COALESCE(NULLIF(?, ''), handled_by),"
                " completed_at = CURRENT_TIMESTAMP"
                " WHERE id = ? AND user_id = ?",
                (ids_json, handled_by.strip(), req_id, user_id),
            )
    return get_mcp_draft_request(conn, req_id, user_id)


def list_mcp_draft_requests(conn, user_id, status=None, limit=20):
    sql, params = "SELECT * FROM mcp_draft_requests WHERE user_id = ?", [user_id]
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def complete_mcp_draft_request(conn, req_id, user_id, drafts_json, handled_by=""):
    with conn:
        cur = conn.execute(
            "UPDATE mcp_draft_requests"
            " SET status = 'completed', drafts_json = ?, handled_by = ?, completed_at = CURRENT_TIMESTAMP"
            " WHERE id = ? AND user_id = ? AND status = 'pending'",
            (drafts_json, handled_by.strip(), req_id, user_id),
        )
        if cur.rowcount == 0:
            return None
    return conn.execute("SELECT * FROM mcp_draft_requests WHERE id = ?", (req_id,)).fetchone()


def cancel_mcp_draft_request(conn, req_id, user_id):
    with conn:
        return conn.execute(
            "UPDATE mcp_draft_requests SET status = 'cancelled' WHERE id = ? AND user_id = ? AND status = 'pending'",
            (req_id, user_id),
        ).rowcount > 0


def delete_mcp_draft_request(conn, req_id, user_id):
    with conn:
        return conn.execute(
            "DELETE FROM mcp_draft_requests WHERE id = ? AND user_id = ?",
            (req_id, user_id),
        ).rowcount > 0


def clear_mcp_draft_requests(conn, user_id, include_pending=False):
    with conn:
        if include_pending:
            return conn.execute("DELETE FROM mcp_draft_requests WHERE user_id = ?", (user_id,)).rowcount
        return conn.execute(
            "DELETE FROM mcp_draft_requests WHERE user_id = ? AND status <> 'pending'",
            (user_id,),
        ).rowcount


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
                "INSERT INTO tickets (summary, description, type, priority, assignee, category, tags, source_text, status, user_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (t["summary"], t.get("description", ""), t["type"], t.get("priority", "normal"),
                 t.get("assignee") or None, (t.get("category") or "").strip(), (t.get("tags") or "").strip(),
                 source_text, status, user_id),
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
