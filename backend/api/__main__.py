"""JSON API for the web app. Run from backend/:  python -m api   (http://127.0.0.1:8000)

  POST /api/login            {"username": "...", "password": "..."} -> sets the session cookie
  POST /api/logout
  GET  /api/me               who is logged in ({"user": null} if nobody)
  GET  /api/options          allowed types, priorities, statuses
  POST /api/drafts           {"message": "..."}                 -> AI draft tickets, NOT saved
  POST /api/tickets          {"tickets": [...], "message": "..."} -> saved as 'approved' for you
  GET  /api/tickets[?status] your saved tickets, newest first
  POST /api/tickets/retry    {"ids": [1, 2]}                     -> your failed ones back to 'approved'
  GET  /api/mcp              apps connected through mcp_server.py, and what to paste to connect one

Everything but login/logout/me needs the session cookie. Add people with: python -m db adduser NAME
Also sends approved tickets to Codebase every CODEBASE_SYNC_SECONDS (60) when CODEBASE_* are set.

The browser never sees a key: Gemini and Codebase are only called from here, with keys from backend/.env,
and every reply goes through env.redact. Listens on localhost only; put a reverse proxy with HTTPS in
front to share it (see backend/README.md).
"""
import json
import os
import sqlite3
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import env  # loads backend/.env
from ai.extract import MODEL, extract_tickets
from db import store
from git.codebase import sync

MAX_BODY = 1_000_000
MAX_MESSAGE = 20_000  # characters sent to the AI in one draft
COOKIE = "session"
MCP_SERVER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mcp_server.py")
PUBLIC = {"/api/login", "/api/logout", "/api/me"}


class BadRequest(Exception):
    pass


class Limit:
    """At most `count` hits per `seconds` for each key."""
    # ponytail: in memory and per process, a restart forgets it; move to SQLite if the API ever runs as several processes

    def __init__(self, count, seconds):
        self.count, self.seconds, self.hits, self.lock = count, seconds, {}, threading.Lock()

    def take(self, key):
        """Count one hit; False (and not counted) once the key has used up its hits."""
        with self.lock:
            now = time.monotonic()
            recent = [t for t in self.hits.pop(key, []) if now - t < self.seconds]
            ok = len(recent) < self.count
            self.hits[key] = recent + [now] if ok else recent
            return ok

    def clear(self, key):
        with self.lock:
            self.hits.pop(key, None)


LOGINS = Limit(10, 15 * 60)  # tries per username: stops password guessing
DRAFTS = Limit(10, 60)  # AI drafts per person: guards the Gemini key's quota and bill


def row(r):
    return {k: r[k] for k in r.keys()}


def cookie(token, max_age):
    return f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={max_age}"


def login(body, _query, _ctx):
    name = str(body.get("username", ""))
    if not LOGINS.take(name.strip().lower()):
        return 429, {"error": "Too many tries for this username. Wait 15 minutes, then try again."}
    conn = store.connect()
    token = store.login(conn, name, str(body.get("password", "")))
    if not token:
        return 401, {"error": "Wrong username or password."}
    LOGINS.clear(name.strip().lower())
    user = store.session_user(conn, token)
    return 200, {"user": {"username": user["username"]}}, cookie(token, store.SESSION_DAYS * 86400)


def logout(_body, _query, ctx):
    if ctx["token"]:
        store.logout(store.connect(), ctx["token"])
    return 200, {}, cookie("", 0)


def me(_body, _query, ctx):
    user = ctx["user"]
    return 200, {"user": {"username": user["username"]} if user else None}


def options(_body, _query, _ctx):
    return 200, {"types": store.TYPES, "priorities": store.PRIORITIES, "statuses": store.STATUSES, "model": MODEL}


def drafts(body, _query, ctx):
    message = str(body.get("message", "")).strip()
    if not message:
        raise BadRequest("Write a message first.")
    if len(message) > MAX_MESSAGE:
        raise BadRequest(f"That message is too long. Keep it under {MAX_MESSAGE:,} characters.")
    if not DRAFTS.take(ctx["user"]["id"]):
        return 429, {"error": f"That's {DRAFTS.count} drafts this minute. Wait a moment and try again."}
    try:
        return 200, {"tickets": extract_tickets(message)}
    except (RuntimeError, ValueError) as e:
        return 502, {"error": f"The AI couldn't draft tickets: {e}"}


def save(body, _query, ctx):
    tickets = body.get("tickets")
    if not isinstance(tickets, list) or not tickets or not all(isinstance(t, dict) for t in tickets):
        raise BadRequest("Send at least one ticket to approve.")
    conn = store.connect()
    try:
        ids = store.add_tickets(
            conn, tickets, source_text=body.get("message"), status="approved", user_id=ctx["user"]["id"]
        )
    except (KeyError, sqlite3.IntegrityError) as e:
        raise BadRequest(f"Ticket rejected: {e}. Each needs a summary, a type and a priority from /api/options.")
    return 201, {"tickets": [row(r) for r in store.get_tickets(conn, ids)]}


def saved(_body, query, ctx):
    status = query.get("status", [None])[0]
    rows = store.list_tickets(store.connect(), status, user_id=ctx["user"]["id"])
    return 200, {"tickets": [row(r) for r in reversed(rows)], "sync": SYNC}


def retry(body, _query, ctx):
    ids = body.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        raise BadRequest("Send ids as a list of numbers.")
    return 200, {"approved": store.approve(store.connect(), ids, user_id=ctx["user"]["id"])}


def mcp_status(_body, _query, ctx):
    clients = store.mcp_clients(store.connect(), ctx["user"]["id"])
    env_vars = {"AUTOTICKETER_USER": ctx["user"]["username"]}
    if os.environ.get("TICKETS_DB"):  # this API runs on another database: the MCP server must open the same one
        env_vars["TICKETS_DB"] = os.path.abspath(store.DB_PATH).replace("\\", "/")
    setup = {  # forward slashes work in every client config on Windows too
        "python": sys.executable.replace("\\", "/"),
        "server": MCP_SERVER.replace("\\", "/"),
        "env": env_vars,
    }
    return 200, {"clients": [row(c) for c in clients], "setup": setup}


def integrations(_body, _query, _ctx):
    _ensure_codebase_env()
    cb_ok = all(os.environ.get(k) for k in ("CODEBASE_ACCOUNT", "CODEBASE_USERNAME", "CODEBASE_API_KEY", "CODEBASE_PROJECT"))
    gl_ok = bool(os.environ.get("GITLAB_TOKEN"))
    ai_ok = bool(os.environ.get("GEMINI_API_KEY"))

    mcp_connected = False
    mcp_servers = []
    mcp_cfg = Path.home() / ".gemini" / "config" / "mcp_config.json"
    if mcp_cfg.exists():
        try:
            data = json.loads(mcp_cfg.read_text())
            servers = data.get("mcpServers") or {}
            mcp_servers = list(servers.keys())
            mcp_connected = len(mcp_servers) > 0
        except Exception:
            pass

    return 200, {
        "codebase": {"connected": cb_ok, "detail": os.environ.get("CODEBASE_PROJECT", "") if cb_ok else "Not configured"},
        "gitlab": {"connected": gl_ok, "detail": "Connected" if gl_ok else "Not connected (Phase 2)"},
        "ai": {"connected": ai_ok, "detail": MODEL if ai_ok else "Missing GEMINI_API_KEY"},
        "mcp": {"connected": mcp_connected, "detail": ", ".join(mcp_servers) if mcp_connected else "Not connected"},
    }


ROUTES = {
    ("POST", "/api/login"): login,
    ("POST", "/api/logout"): logout,
    ("GET", "/api/me"): me,
    ("GET", "/api/options"): options,
    ("GET", "/api/integrations"): integrations,
    ("POST", "/api/drafts"): drafts,
    ("POST", "/api/tickets"): save,
    ("GET", "/api/tickets"): saved,
    ("POST", "/api/tickets/retry"): retry,
    ("GET", "/api/mcp"): mcp_status,
}


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "autoTicketer", ""  # don't advertise the Python version
    timeout = 30  # a client that stops sending can't hold a thread forever

    def handle_route(self, method):
        url = urlparse(self.path)
        route = ROUTES.get((method, url.path))
        if not route:
            return self.reply(404, {"error": f"No route {method} {url.path}"})
        if method == "POST" and self.headers.get_content_type() != "application/json":
            # a form on another site can't send JSON, so this (with SameSite=Strict) blocks forged requests
            return self.reply(415, {"error": "Send JSON (Content-Type: application/json)."})
        try:
            jar = SimpleCookie(self.headers.get("Cookie") or "")
            token = jar[COOKIE].value if COOKIE in jar else None
            user = store.session_user(store.connect(), token)
            if not user and url.path not in PUBLIC:
                return self.reply(401, {"error": "Log in first."})
            body = {}
            if method == "POST":
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 <= length <= MAX_BODY:
                    raise BadRequest("Request too large.")
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise BadRequest("Send a JSON object.")
            self.reply(*route(body, parse_qs(url.query), {"user": user, "token": token}))
        except (BadRequest, json.JSONDecodeError, ValueError) as e:
            self.reply(400, {"error": str(e)})
        except Exception as e:  # keep the server up and tell the UI something useful
            self.log_error("%s %s failed: %r", method, url.path, e)
            self.reply(500, {"error": "Server error, see the API terminal."})

    def do_GET(self):
        self.handle_route("GET")

    def do_POST(self):
        self.handle_route("POST")

    def reply(self, code, payload, set_cookie=None):
        data = env.redact(json.dumps(payload)).encode()  # last line of defence: no secret leaves in a reply
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        if set_cookie:
            if self.headers.get("X-Forwarded-Proto") == "https":  # behind an HTTPS proxy: cookie never goes over plain HTTP
                set_cookie += "; Secure"
            self.send_header("Set-Cookie", set_cookie)
        self.end_headers()
        self.wfile.write(data)


# ---------- automatic Codebase sync ----------

SYNC = {"every": 0, "missing": [], "last_run": None, "error": None}  # what the Queue page shows


def on_sync(result):
    SYNC["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())  # UTC, like SQLite's timestamps
    SYNC["error"] = str(result) if isinstance(result, Exception) else None
    if isinstance(result, Exception):
        print(f"Codebase sync failed: {result}", file=sys.stderr)
    elif result:
        done = sum(r["status"] == "created" for r in result)
        print(f"Codebase sync: {done} created, {len(result) - done} failed")


def start_sync():
    every = float(os.environ.get("CODEBASE_SYNC_SECONDS", "60"))
    SYNC["missing"] = sync.missing_settings()
    if every <= 0 or SYNC["missing"]:
        return "off" if every <= 0 else f"off until {', '.join(SYNC['missing'])} are set in backend/.env"
    SYNC["every"] = every
    threading.Thread(target=sync.sync_forever, args=(every, on_sync), daemon=True).start()
    return f"every {every:g} s"


if __name__ == "__main__":
    port = int(os.environ.get("API_PORT", "8000"))
    print(f"autoTicketer API on http://127.0.0.1:{port}")
    print(f"Codebase sync: {start_sync()}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
