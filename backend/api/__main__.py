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
Still listens on localhost only (plain HTTP, no rate limit on login).
"""
import json
import os
import sqlite3
import sys
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import env  # noqa: F401  loads backend/.env
from ai.extract import MODEL, extract_tickets
from db import store

MAX_BODY = 1_000_000
COOKIE = "session"
MCP_SERVER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mcp_server.py")
PUBLIC = {"/api/login", "/api/logout", "/api/me"}


class BadRequest(Exception):
    pass


def row(r):
    return {k: r[k] for k in r.keys()}


def cookie(token, max_age):
    return f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={max_age}"


def login(body, _query, _ctx):
    conn = store.connect()
    token = store.login(conn, str(body.get("username", "")), str(body.get("password", "")))
    if not token:
        return 401, {"error": "Wrong username or password."}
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


def drafts(body, _query, _ctx):
    message = str(body.get("message", "")).strip()
    if not message:
        raise BadRequest("Write a message first.")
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
    return 200, {"tickets": [row(r) for r in reversed(rows)]}


def retry(body, _query, ctx):
    ids = body.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        raise BadRequest("Send ids as a list of numbers.")
    return 200, {"approved": store.approve(store.connect(), ids, user_id=ctx["user"]["id"])}


def mcp_status(_body, _query, ctx):
    clients = store.mcp_clients(store.connect(), ctx["user"]["id"])
    setup = {  # forward slashes work in every client config on Windows too
        "python": sys.executable.replace("\\", "/"),
        "server": MCP_SERVER.replace("\\", "/"),
        "username": ctx["user"]["username"],
    }
    return 200, {"clients": [row(c) for c in clients], "setup": setup}


ROUTES = {
    ("POST", "/api/login"): login,
    ("POST", "/api/logout"): logout,
    ("GET", "/api/me"): me,
    ("GET", "/api/options"): options,
    ("POST", "/api/drafts"): drafts,
    ("POST", "/api/tickets"): save,
    ("GET", "/api/tickets"): saved,
    ("POST", "/api/tickets/retry"): retry,
    ("GET", "/api/mcp"): mcp_status,
}


class Handler(BaseHTTPRequestHandler):
    def handle_route(self, method):
        url = urlparse(self.path)
        route = ROUTES.get((method, url.path))
        if not route:
            return self.reply(404, {"error": f"No route {method} {url.path}"})
        try:
            jar = SimpleCookie(self.headers.get("Cookie") or "")
            token = jar[COOKIE].value if COOKIE in jar else None
            user = store.session_user(store.connect(), token)
            if not user and url.path not in PUBLIC:
                return self.reply(401, {"error": "Log in first."})
            body = {}
            if method == "POST":
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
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
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if set_cookie:
            self.send_header("Set-Cookie", set_cookie)
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    port = int(os.environ.get("API_PORT", "8000"))
    print(f"autoTicketer API on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
