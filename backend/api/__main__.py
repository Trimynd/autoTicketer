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
  ...  /api/settings/codebase, /api/codebase/*   your own CodebaseHQ account (api/codebase_routes.py)

Everything but login/logout/me needs the session cookie. Add people with: python -m db adduser NAME
Also sends approved tickets to Codebase every CODEBASE_SYNC_SECONDS (60) when CODEBASE_* are set.

The browser never sees a key: Gemini and Codebase are only called from here, with keys from backend/.env,
and every reply goes through env.redact. Listens on localhost only; put a reverse proxy with HTTPS in
front to share it (see backend/README.md).
"""
import hmac
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import env  # loads backend/.env
from api import codebase_routes
from ai.extract import MODEL, build_prompt, extract_tickets, local_draft_tickets, parse_tickets
from db import store
from git.codebase import sync
from git.codebase.client import CodebaseClient, normalize_account, normalize_project

MAX_BODY = 1_000_000
MAX_MESSAGE = 20_000  # characters sent to the AI in one draft
COOKIE = "session"
MCP_SERVER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mcp_server.py")
PUBLIC = {
    "/api/login", "/api/logout", "/api/me",
    "/api/admin/verify", "/api/admin/users", "/api/admin/users/create", "/api/admin/users/delete",
    "/api/admin/connections/save", "/api/admin/connections/default", "/api/admin/connections/delete",
}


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
    return 200, {
        "types": store.TYPES,
        "priorities": store.PRIORITIES,
        "statuses": store.STATUSES,
        "model": MODEL,
        "ai_configured": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
    }


_PCTX_CACHE: dict[tuple[str, str, str], tuple[float, list, list]] = {}
_PCTX_TTL = 300.0  # 5 minutes


def _user_project_context(user):
    """Fetch the user's default assignee, project assignees, and categories from CodebaseHQ (cached 5m)."""
    conn = store.connect()
    cfg = store.get_codebase_settings(conn, user["id"])
    raw_user = (cfg["username"] if cfg and cfg["username"] else os.environ.get("CODEBASE_USERNAME", "")) or user["username"]
    pctx = {"default_assignee": raw_user.split("/")[-1].strip(), "assignees": [], "categories": []}
    if cfg and cfg["account"] and cfg["username"] and cfg["api_key"] and cfg["project"]:
        cache_key = (cfg["account"], cfg["username"], cfg["project"])
        now = time.monotonic()
        hit = _PCTX_CACHE.get(cache_key)
        if hit and now - hit[0] < _PCTX_TTL:
            pctx["project"] = cfg["project"]
            pctx["assignees"] = hit[1]
            pctx["categories"] = hit[2]
            return pctx
        try:
            client = CodebaseClient(cfg["account"], cfg["username"], cfg["api_key"])
            assignees = client.list_assignees(cfg["project"])
            categories = client.list_categories(cfg["project"])
            _PCTX_CACHE[cache_key] = (now, assignees, categories)
            pctx["project"] = cfg["project"]
            pctx["assignees"] = assignees
            pctx["categories"] = categories
        except Exception:
            pass
    return pctx


def drafts(body, _query, ctx):
    message = str(body.get("message", "")).strip()
    if not message:
        raise BadRequest("Write a message first.")
    if len(message) > MAX_MESSAGE:
        raise BadRequest(f"That message is too long. Keep it under {MAX_MESSAGE:,} characters.")
    pctx = _user_project_context(ctx["user"])
    if body.get("mode") == "local":
        return 200, {"tickets": local_draft_tickets(message, project_context=pctx), "mode": "local"}
    if not DRAFTS.take(ctx["user"]["id"]):
        return 429, {"error": f"That's {DRAFTS.count} drafts this minute. Wait a moment and try again."}
    try:
        return 200, {"tickets": extract_tickets(message, project_context=pctx)}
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
    req_id = body.get("mcp_request_id")
    if isinstance(req_id, int):
        store.mark_mcp_draft_request_approved(conn, req_id, ctx["user"]["id"], ids, handled_by="Web UI")
    return 201, {"tickets": [row(r) for r in store.get_tickets(conn, ids)]}


def saved(_body, query, ctx):
    status = query.get("status", [None])[0]
    rows = store.list_tickets(store.connect(), status, user_id=ctx["user"]["id"])
    return 200, {"tickets": [row(r) for r in reversed(rows)], "sync": SYNC}


def sync_my_tickets(_body, _query, ctx):
    conn = store.connect()
    cfg = store.get_codebase_settings(conn, ctx["user"]["id"])
    if cfg and cfg["account"] and cfg["username"] and cfg["api_key"] and cfg["project"]:
        client = CodebaseClient(cfg["account"], cfg["username"], cfg["api_key"])
        project = cfg["project"]
    else:
        try:
            client, project = sync.client_from_env()
        except ValueError as e:
            raise BadRequest(str(e))
    try:
        res = sync.sync_approved(conn, client, project=project, dry_run=False)
    except sync.SyncBusy as e:
        raise BadRequest(str(e))
    codebase_routes._clear_user_caches()
    return 200, {"results": res}


def retry(body, _query, ctx):
    ids = body.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        raise BadRequest("Send ids as a list of numbers.")
    return 200, {"approved": store.approve(store.connect(), ids, user_id=ctx["user"]["id"])}


def _format_mcp_request(r):
    d = row(r)
    raw = d.pop("drafts_json", None)
    try:
        d["tickets"] = json.loads(raw) if raw else []
    except json.JSONDecodeError:
        d["tickets"] = []
    raw_ids = d.pop("approved_ticket_ids", "") or ""
    d["approved_ids"] = [int(x) for x in raw_ids.split(",") if x.strip().isdigit()]
    return d


def mcp_draft_requests_list(_body, query, ctx):
    status = query.get("status", [None])[0]
    rows = store.list_mcp_draft_requests(store.connect(), ctx["user"]["id"], status=status)
    return 200, {"requests": [_format_mcp_request(r) for r in rows]}


def _try_direct_cli_draft(target_client, message):
    """If the chosen target is a locally installed CLI (e.g. Claude Code `claude -p`), run it directly."""
    low = target_client.lower()
    cmd = None
    if "claude code" in low and shutil.which("claude"):
        cmd = ["claude", "-p", build_prompt(message)]
    elif "gemini" in low and shutil.which("gemini"):
        cmd = ["gemini", "-p", build_prompt(message)]
    if not cmd:
        return None
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        return parse_tickets(proc.stdout)
    except Exception:
        return None


def mcp_draft_request_create(body, _query, ctx):
    message = str(body.get("message", "")).strip()
    if not message:
        raise BadRequest("Write a message first.")
    if len(message) > MAX_MESSAGE:
        raise BadRequest(f"That message is too long. Keep it under {MAX_MESSAGE:,} characters.")
    target_client = str(body.get("target_client", "")).strip() or "Antigravity"
    conn = store.connect()
    pctx = _user_project_context(ctx["user"])
    pre_drafts = local_draft_tickets(message, project_context=pctx)
    req = store.create_mcp_draft_request(
        conn, ctx["user"]["id"], message, target_client=target_client, drafts_json=json.dumps(pre_drafts)
    )

    direct_tickets = _try_direct_cli_draft(target_client, message)
    if direct_tickets is not None:
        done = store.complete_mcp_draft_request(
            conn, req["id"], ctx["user"]["id"], json.dumps(direct_tickets), handled_by=target_client
        )
        return 201, {"request": _format_mcp_request(done or req), "dispatch": "direct"}

    return 201, {"request": _format_mcp_request(req), "dispatch": "manual"}


def mcp_draft_request_cancel(body, _query, ctx):
    req_id = body.get("id")
    if not isinstance(req_id, int):
        raise BadRequest("Send request id as a number.")
    store.cancel_mcp_draft_request(store.connect(), req_id, ctx["user"]["id"])
    return 200, {"ok": True}


def mcp_draft_request_delete(body, _query, ctx):
    conn = store.connect()
    uid = ctx["user"]["id"]
    if body.get("clear_history"):
        deleted = store.clear_mcp_draft_requests(conn, uid, include_pending=bool(body.get("include_pending")))
        return 200, {"deleted": deleted}
    req_id = body.get("id")
    if not isinstance(req_id, int):
        raise BadRequest("Send request id as a number, or clear_history: true.")
    deleted = 1 if store.delete_mcp_draft_request(conn, req_id, uid) else 0
    return 200, {"deleted": deleted}


def _configured_mcp_apps():
    """Detect local AI apps that already have `autoticketer` in their MCP config file."""
    home = Path.home()
    candidates = [
        ("Antigravity", home / ".gemini" / "config" / "mcp_config.json", "mcpServers"),
        ("Antigravity", home / ".gemini" / "antigravity" / "mcp_config.json", "mcpServers"),
        ("Cursor", home / ".cursor" / "mcp.json", "mcpServers"),
        ("Claude Code", home / ".claude.json", "mcpServers"),
        ("Claude Desktop", home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json", "mcpServers"),
        ("VS Code", home / "Library" / "Application Support" / "Code" / "User" / "mcp.json", "servers"),
    ]
    found, seen = [], set()
    for app, path, key in candidates:
        if app in seen:
            continue
        try:
            if not path.exists():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        servers = data.get(key) if isinstance(data, dict) else None
        if isinstance(servers, dict) and "autoticketer" in servers:
            entry = servers["autoticketer"] if isinstance(servers["autoticketer"], dict) else {}
            env_map = entry.get("env") if isinstance(entry.get("env"), dict) else {}
            found.append({
                "name": app,
                "config_path": str(path),
                "user": env_map.get("AUTOTICKETER_USER", ""),
            })
            seen.add(app)
    return found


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
    return 200, {"clients": [row(c) for c in clients], "configured": _configured_mcp_apps(), "setup": setup}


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


def _require_admin_key(ctx, body=None):
    # Reload ADMIN_KEY from backend/.env so rotating the key takes effect immediately
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line.startswith("ADMIN_KEY="):
                os.environ["ADMIN_KEY"] = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    expected = os.environ.get("ADMIN_KEY", "").strip()
    if not expected:
        raise BadRequest("ADMIN_KEY is not set in backend/.env.")
    provided = (ctx.get("headers", {}).get("X-Admin-Key") or (body or {}).get("admin_key") or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        return False
    return True


def admin_verify(body, _query, ctx):
    if not _require_admin_key(ctx, body):
        return 403, {"error": "Invalid ADMIN_KEY."}
    return 200, {"ok": True}


def admin_users(_body, _query, ctx):
    if not _require_admin_key(ctx):
        return 403, {"error": "Invalid ADMIN_KEY."}
    conn = store.connect()
    users = []
    for u in store.list_users(conn):
        conns = store.list_connections(conn, u["id"])
        users.append({
            **row(u),
            "connections": [
                {
                    "id": c["id"],
                    "name": c["name"],
                    "provider": c["provider"],
                    "account": c["account"],
                    "username": c["username"],
                    "project": c["project"],
                    "is_default": c["is_default"],
                }
                for c in conns
            ],
        })
    return 200, {"users": users}


def admin_create_user(body, _query, ctx):
    if not _require_admin_key(ctx, body):
        return 403, {"error": "Invalid ADMIN_KEY."}
    username = str(body.get("username", "")).strip()
    password = str(body.get("password", ""))
    if not username:
        raise BadRequest("Username is required.")
    if (
        len(password) < 8
        or not any(c.isupper() for c in password)
        or not any(c.islower() for c in password)
        or not any(c.isdigit() for c in password)
        or not any(not c.isalnum() for c in password)
    ):
        raise BadRequest("Password must be 8+ characters with uppercase, lowercase, a number, and a symbol.")

    conn = store.connect()
    conn_data = body.get("connection") or {}
    copy_id = conn_data.get("copy_from_connection_id")
    src = store.get_connection_by_id(conn, copy_id) if isinstance(copy_id, int) else None
    if isinstance(copy_id, int) and not src:
        raise BadRequest("Selected existing connection was not found.")

    provider = str(conn_data.get("provider") or (src["provider"] if src else "codebase")).strip().lower()
    cb_account = str(conn_data.get("account") or (src["account"] if src else "")).strip()
    cb_user = str(conn_data.get("username") or (src["username"] if src else "")).strip()
    cb_key = str(conn_data.get("api_key") or (src["api_key"] if src else "")).strip()
    cb_proj = str(conn_data.get("project") if conn_data.get("project") not in (None, "") else (src["project"] if src else "")).strip()
    cb_name = str(conn_data.get("name") or (src["name"] if src else "")).strip()

    has_conn = bool(src or cb_account or cb_user or cb_key)
    reusing_exact = bool(
        src
        and provider == src["provider"]
        and normalize_account(cb_account) == normalize_account(src["account"])
        and cb_user == src["username"]
        and cb_key == src["api_key"]
        and (not cb_proj or normalize_project(cb_proj) == normalize_project(src["project"]))
    )
    if has_conn:
        if provider == "codebase":
            cb_account = normalize_account(cb_account)
            if not (cb_account and cb_user and cb_key):
                raise BadRequest("CodebaseHQ connection requires account URL, username, and API key.")
            if not reusing_exact:
                projects = CodebaseClient(cb_account, cb_user, cb_key).list_projects()
                if not projects:
                    raise BadRequest("Connected to CodebaseHQ, but this user has no projects.")
                wanted = normalize_project(cb_proj)
                names = {p["permalink"] for p in projects}
                if wanted and wanted not in names:
                    raise BadRequest(f"No project '{wanted}'. Available: {', '.join(sorted(names))}")
                cb_proj = wanted or projects[0]["permalink"]
            else:
                cb_proj = normalize_project(cb_proj or src["project"])
            cb_name = cb_name or f"{cb_account} ({cb_proj})"
        elif provider == "gitlab":
            cb_account = cb_account or "https://gitlab.com"
            if not cb_key:
                raise BadRequest("GitLab connection requires a Personal Access Token.")
            cb_name = cb_name or f"GitLab ({cb_proj or cb_account})"
        elif provider == "github":
            cb_account = cb_account or "https://github.com"
            if not cb_key:
                raise BadRequest("GitHub connection requires a Personal Access Token.")
            cb_name = cb_name or f"GitHub ({cb_proj or cb_account})"
        else:
            raise BadRequest("Provider must be codebase, gitlab, or github.")

    try:
        uid = store.add_user(conn, username, password)
    except sqlite3.IntegrityError:
        raise BadRequest(f"User '{username}' already exists.")

    if has_conn:
        store.save_connection(
            conn, uid, name=cb_name, provider=provider, account=cb_account,
            username=cb_user, api_key=cb_key, project=cb_proj, is_default=True,
        )
    return 201, {"id": uid, "username": username, "connection_saved": has_conn}


def admin_save_connection(body, _query, ctx):
    if not _require_admin_key(ctx, body):
        return 403, {"error": "Invalid ADMIN_KEY."}
    uid = body.get("user_id")
    if not isinstance(uid, int):
        raise BadRequest("user_id is required.")
    conn = store.connect()
    copy_id = body.get("copy_from_connection_id")
    src = store.get_connection_by_id(conn, copy_id) if isinstance(copy_id, int) else None
    if isinstance(copy_id, int) and not src:
        raise BadRequest("Selected existing connection was not found.")

    conn_id = body.get("id")
    name = str(body.get("name") or (src["name"] if src else "")).strip()
    provider = str(body.get("provider") or (src["provider"] if src else "codebase")).strip().lower()
    account = str(body.get("account") or (src["account"] if src else "")).strip()
    username = str(body.get("username") or (src["username"] if src else "")).strip()
    api_key = str(body.get("api_key", "")).strip()
    project = str(body.get("project") if body.get("project") not in (None, "") else (src["project"] if src else "")).strip()
    is_default = bool(body.get("is_default", False))

    old = store.get_connection(conn, uid, conn_id=conn_id) if isinstance(conn_id, int) else None
    effective_key = api_key or (old["api_key"] if old else "") or (src["api_key"] if src else "")

    reusing_exact = bool(
        src
        and provider == src["provider"]
        and normalize_account(account) == normalize_account(src["account"])
        and username == src["username"]
        and effective_key == src["api_key"]
        and (not project or normalize_project(project) == normalize_project(src["project"]))
    )
    if provider == "codebase":
        account = normalize_account(account)
        if not (account and username and effective_key):
            raise BadRequest("CodebaseHQ requires account URL, username, and API key.")
        if not reusing_exact:
            projects = CodebaseClient(account, username, effective_key).list_projects()
            if not projects:
                raise BadRequest("Connected to CodebaseHQ, but this user has no projects.")
            wanted = normalize_project(project)
            names = {p["permalink"] for p in projects}
            if wanted and wanted not in names:
                raise BadRequest(f"No project '{wanted}'. Available: {', '.join(sorted(names))}")
            project = wanted or projects[0]["permalink"]
        else:
            project = normalize_project(project or src["project"])
        name = name or f"{account} ({project})"
    elif provider == "gitlab":
        account = account or "https://gitlab.com"
        if not effective_key:
            raise BadRequest("GitLab requires a Personal Access Token.")
        name = name or f"GitLab ({project or account})"
    elif provider == "github":
        account = account or "https://github.com"
        if not effective_key:
            raise BadRequest("GitHub requires a Personal Access Token.")
        name = name or f"GitHub ({project or account})"
    else:
        raise BadRequest("Provider must be codebase, gitlab, or github.")

    saved_id = store.save_connection(
        conn, uid, name=name, provider=provider, account=account,
        username=username, api_key=effective_key, project=project,
        conn_id=conn_id if isinstance(conn_id, int) else None, is_default=is_default,
    )
    return 200, {"saved_id": saved_id}


def admin_default_connection(body, _query, ctx):
    if not _require_admin_key(ctx, body):
        return 403, {"error": "Invalid ADMIN_KEY."}
    uid, cid = body.get("user_id"), body.get("id")
    if not isinstance(uid, int) or not isinstance(cid, int):
        raise BadRequest("user_id and id are required.")
    if not store.set_default_connection(store.connect(), uid, cid):
        raise BadRequest("Connection not found.")
    return 200, {"ok": True}


def admin_delete_user(body, _query, ctx):
    if not _require_admin_key(ctx, body):
        return 403, {"error": "Invalid ADMIN_KEY."}
    uid = body.get("user_id")
    if not isinstance(uid, int):
        raise BadRequest("user_id is required.")
    if not store.delete_user(store.connect(), uid):
        raise BadRequest("User not found.")
    return 200, {"ok": True}


def admin_delete_connection(body, _query, ctx):
    if not _require_admin_key(ctx, body):
        return 403, {"error": "Invalid ADMIN_KEY."}
    uid, cid = body.get("user_id"), body.get("id")
    if not isinstance(uid, int) or not isinstance(cid, int):
        raise BadRequest("user_id and id are required.")
    store.delete_connection(store.connect(), uid, cid)
    return 200, {"ok": True}


ROUTES = {
    ("POST", "/api/login"): login,
    ("POST", "/api/logout"): logout,
    ("GET", "/api/me"): me,
    ("GET", "/api/options"): options,
    ("GET", "/api/integrations"): integrations,
    ("POST", "/api/admin/verify"): admin_verify,
    ("GET", "/api/admin/users"): admin_users,
    ("POST", "/api/admin/users/create"): admin_create_user,
    ("POST", "/api/admin/users/delete"): admin_delete_user,
    ("POST", "/api/admin/connections/save"): admin_save_connection,
    ("POST", "/api/admin/connections/default"): admin_default_connection,
    ("POST", "/api/admin/connections/delete"): admin_delete_connection,
    ("POST", "/api/drafts"): drafts,
    ("POST", "/api/tickets"): save,
    ("GET", "/api/tickets"): saved,
    ("POST", "/api/tickets/retry"): retry,
    ("POST", "/api/tickets/sync"): sync_my_tickets,
    ("GET", "/api/mcp"): mcp_status,
    ("GET", "/api/mcp/draft-requests"): mcp_draft_requests_list,
    ("POST", "/api/mcp/draft-requests"): mcp_draft_request_create,
    ("POST", "/api/mcp/draft-requests/cancel"): mcp_draft_request_cancel,
    ("POST", "/api/mcp/draft-requests/delete"): mcp_draft_request_delete,
    **codebase_routes.ROUTES,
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
            self.reply(*route(body, parse_qs(url.query), {"user": user, "token": token, "headers": self.headers}))
        except codebase_routes.CodebaseError as e:
            self.reply(400, {"error": str(e)})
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
