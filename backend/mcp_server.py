"""MCP server: lets Claude (Claude Code, Claude Desktop) draft and approve tickets for you.

  draft_tickets(message)    AI drafts from a team message. Nothing is saved.
  approve_tickets(tickets)  Saves them as 'approved' under your login; the Codebase sync picks them up.
  my_tickets(status)        Your saved tickets and where they are.
  push_to_codebase()        Runs the sync now: approved tickets -> Codebase.

  Codebase (uses CODEBASE_* from backend/.env, one shared Codebase account):
  codebase_projects, codebase_project_info, codebase_tickets, codebase_ticket_notes,
  update_codebase_ticket (note / status / close / log minutes), working_hours, log_time

Claude asks your permission before each tool call: approve_tickets only runs when you allow it.
Tickets are saved under AUTOTICKETER_USER (a username from: python -m db users).
While an app is connected it shows in the web app as "Connected to MCP (n)".

Add to Claude Code (needs: pip install mcp):
  claude mcp add -e AUTOTICKETER_USER=<you> --scope user autoticketer -- python D:/c_a/backend/mcp_server.py
(-e before --scope: PowerShell drops a bare "--", and -e would then swallow the command.)
"""
import atexit
import json
import os
import secrets
import sqlite3
import threading
import time
from typing import Literal

import anyio
try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ModuleNotFoundError:
    from mcp.server.fastmcp import FastMCP
from mcp.server.stdio import stdio_server
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCError, JSONRPCRequest, JSONRPCResponse, ToolAnnotations
from pydantic import BaseModel, Field

import env  # noqa: F401  loads backend/.env
from ai.extract import build_prompt, extract_tickets, load_rules, parse_tickets
from db import store
from git.codebase.client import CodebaseClient
from git.codebase.sync import sync_approved

MCP_INSTRUCTIONS = (
    "You are connected to autoTicketer. Whenever the user asks to draft or create tickets from a message in chat:\n"
    "1. Use codebase_project_info (if needed) to match real CodebaseHQ assignees and categories. If no assignee is mentioned, default to the user's own username.\n"
    "2. ALWAYS call send_drafts_to_web(tickets, message) immediately so the editable draft cards appear in the user's autoTicketer web UI automatically — the user should never have to ask you to send drafts to the web.\n"
    "3. Only call approve_tickets / approve_draft_request / push_to_codebase after the user explicitly confirms."
)

mcp = FastMCP("autoticketer", instructions=MCP_INSTRUCTIONS)


class Ticket(BaseModel):
    summary: str = Field(description="Subject: a short, specific title under 80 characters")
    description: str = Field("", description='Message: structured bullet points, one per line, each starting with "- "')
    type: Literal[store.TYPES]  # type: ignore[valid-type]
    priority: Literal[store.PRIORITIES] = "normal"  # type: ignore[valid-type]
    assignee: str = Field("", description="Exact CodebaseHQ username if mentioned; otherwise default_assignee (the current user)")
    category: str = Field("", description="Best matching CodebaseHQ category name, or empty")
    tags: str = Field("", description="1-3 concise lowercase comma-separated tags (e.g. 'vscl, security')")


def _me(conn):
    name = os.environ.get("AUTOTICKETER_USER", "").strip()
    user = name and conn.execute("SELECT id, username FROM users WHERE username = ?", (name,)).fetchone()
    if not user:
        raise ValueError(
            f"AUTOTICKETER_USER is {name or 'not set'}: set it to a login from `python -m db users` "
            "in this MCP server's config."
        )
    _touch_presence(conn, user["id"])
    return user


@mcp.tool(annotations=ToolAnnotations(title="Draft tickets", readOnlyHint=False, openWorldHint=True))
def draft_tickets(message: str) -> list[Ticket]:
    """Turn a messy team message (chat, standup note, bug report) into draft tickets, one per problem,
    and automatically push them to the user's autoTicketer web UI Drafts column for review.
    Nothing is approved or pushed to Codebase until the user approves."""
    conn = store.connect()
    user = _me(conn)
    pctx = _project_context(conn, user)
    tickets = [Ticket(**t) for t in extract_tickets(message, project_context=pctx)]
    if tickets:
        payload = [t.model_dump() for t in tickets]
        with _presence_lock:
            handled_by = str(_client_info.get("name") or "MCP Client")
        req = store.create_mcp_draft_request(conn, user["id"], message, target_client=handled_by)
        store.complete_mcp_draft_request(conn, req["id"], user["id"], json.dumps(payload), handled_by=handled_by)
    return tickets


@mcp.tool(
    annotations=ToolAnnotations(
        title="Send drafts to web UI",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=False,
        openWorldHint=False,
    )
)
def send_drafts_to_web(tickets: list[Ticket], message: str = "") -> dict:
    """Push AI-drafted tickets directly into the user's autoTicketer web UI Drafts column so they appear
    immediately for editing and 1-click approval. ALWAYS call this right after drafting tickets in chat
    (do not wait for the user to ask to send them to the web). Nothing is approved or sent to Codebase yet."""
    if not tickets:
        raise ValueError("Send at least one ticket.")
    conn = store.connect()
    user = _me(conn)
    default_me = _default_assignee_for(conn, user)
    payload = []
    for t in tickets:
        d = t.model_dump()
        if not (d.get("assignee") or "").strip() and default_me:
            d["assignee"] = default_me
        payload.append(d)
    with _presence_lock:
        handled_by = str(_client_info.get("name") or "MCP Client")
    req = store.create_mcp_draft_request(conn, user["id"], message or payload[0]["summary"], target_client=handled_by)
    done = store.complete_mcp_draft_request(conn, req["id"], user["id"], json.dumps(payload), handled_by=handled_by)
    return {
        "request_id": done["id"] if done else req["id"],
        "status": "sent_to_web",
        "draft_count": len(payload),
        "handled_by": handled_by,
    }


@mcp.tool(
    annotations=ToolAnnotations(
        title="Approve tickets", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
    )
)
def approve_tickets(tickets: list[Ticket], message: str = "") -> list[dict]:
    """Save tickets as approved. The Codebase sync then creates them in Codebase.
    Only call this after the user has seen these exact tickets and said to approve them.
    `message` is the original team message, kept for reference."""
    if not tickets:
        raise ValueError("Send at least one ticket.")
    conn = store.connect()
    user = _me(conn)
    default_me = _default_assignee_for(conn, user)
    payload = []
    for t in tickets:
        d = t.model_dump()
        if not (d.get("assignee") or "").strip() and default_me:
            d["assignee"] = default_me
        payload.append(d)
    try:
        ids = store.add_tickets(
            conn, payload, source_text=message or None, status="approved", user_id=user["id"]
        )
    except sqlite3.IntegrityError as e:
        raise ValueError(f"Ticket rejected: {e}") from e
    return [{"id": r["id"], "summary": r["summary"], "status": r["status"]} for r in store.get_tickets(conn, ids)]


@mcp.tool(annotations=ToolAnnotations(title="My tickets", readOnlyHint=True))
def my_tickets(status: Literal[store.STATUSES] | None = None) -> list[dict]:  # type: ignore[valid-type]
    """Your saved tickets, newest first. approved = waiting for the Codebase sync, created = in Codebase
    (codebase_ticket_id set), failed = the sync could not create it (see error)."""
    conn = store.connect()
    rows = store.list_tickets(conn, status, user_id=_me(conn)["id"])
    keep = ("id", "summary", "type", "priority", "assignee", "category", "tags", "status", "codebase_ticket_id", "error", "created_at")
    return [{k: r[k] for k in keep} for r in reversed(rows)]


@mcp.tool(annotations=ToolAnnotations(title="Pending draft requests", readOnlyHint=True))
def pending_draft_requests() -> dict:
    """Draft requests sent from the autoTicketer web UI when no Gemini API key is configured (or when the user
    chose an MCP client to draft). Read each request's `message`, use `project_context` (real CodebaseHQ assignees,
    categories, and `default_assignee` — use `default_assignee` whenever no assignee is mentioned in the message),
    draft complete tickets following `rules`, then call `submit_drafts(request_id, tickets)`."""
    conn = store.connect()
    user = _me(conn)
    rows = store.list_mcp_draft_requests(conn, user["id"], status="pending")
    return {
        "allowed_types": list(store.TYPES),
        "allowed_priorities": list(store.PRIORITIES),
        "project_context": _project_context(conn, user),
        "rules": load_rules(),
        "requests": [
            {
                "id": r["id"],
                "target_client": r["target_client"],
                "message": r["message"],
                "pre_drafted_tickets": json.loads(r["drafts_json"]) if r["drafts_json"] else [],
                "created_at": r["created_at"],
            }
            for r in rows
        ],
    }


@mcp.tool(
    annotations=ToolAnnotations(
        title="Submit drafted tickets to web UI",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=False,
        openWorldHint=False,
    )
)
def submit_drafts(request_id: int, tickets: list[Ticket]) -> dict:
    """Send your drafted tickets back to the autoTicketer web UI for a pending draft request (`request_id` from
    `pending_draft_requests`). Nothing is saved to the queue or Codebase yet — they appear as editable drafts
    in the user's browser for review and approval."""
    conn = store.connect()
    user = _me(conn)
    default_me = _default_assignee_for(conn, user)
    payload = []
    for t in tickets:
        d = t.model_dump()
        if not (d.get("assignee") or "").strip() and default_me:
            d["assignee"] = default_me
        payload.append(d)
    with _presence_lock:
        handled_by = str(_client_info.get("name") or "MCP Client")
    updated = store.complete_mcp_draft_request(conn, request_id, user["id"], json.dumps(payload), handled_by=handled_by)
    if not updated:
        raise ValueError(f"No pending draft request #{request_id} found for {user['username']}.")
    return {
        "request_id": updated["id"],
        "status": updated["status"],
        "draft_count": len(payload),
        "handled_by": handled_by,
    }


@mcp.tool(
    annotations=ToolAnnotations(
        title="Approve web draft request from MCP",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=False,
        openWorldHint=True,
    )
)
def approve_draft_request(
    request_id: int,
    tickets: list[Ticket] | None = None,
    push_now: bool = False,
) -> dict:
    """Approve a web UI draft request directly from Claude / Antigravity / Cursor chat.
    If `tickets` is omitted, uses the request's already-drafted tickets. Saves them as 'approved' in the queue,
    marks the web request as approved so the browser updates automatically, and if `push_now=True` immediately
    syncs them to CodebaseHQ. Confirm with the user before calling."""
    conn = store.connect()
    user = _me(conn)
    req = store.get_mcp_draft_request(conn, request_id, user["id"])
    if not req:
        raise ValueError(f"No draft request #{request_id} found for {user['username']}.")

    default_me = _default_assignee_for(conn, user)
    if tickets is not None:
        payload = [t.model_dump() for t in tickets]
    else:
        payload = json.loads(req["drafts_json"]) if req["drafts_json"] else []
    if not payload:
        raise ValueError(f"Request #{request_id} has no drafted tickets yet; pass `tickets` to approve.")

    for d in payload:
        if not (d.get("assignee") or "").strip() and default_me:
            d["assignee"] = default_me

    try:
        ids = store.add_tickets(
            conn, payload, source_text=req["message"], status="approved", user_id=user["id"]
        )
    except sqlite3.IntegrityError as e:
        raise ValueError(f"Ticket rejected: {e}") from e

    with _presence_lock:
        handled_by = str(_client_info.get("name") or "MCP Client")
    store.mark_mcp_draft_request_approved(
        conn, request_id, user["id"], ids, handled_by=handled_by, drafts_json=json.dumps(payload)
    )

    out: dict = {
        "request_id": request_id,
        "approved_ids": ids,
        "handled_by": handled_by,
        "tickets": [{"id": r["id"], "summary": r["summary"], "status": r["status"]} for r in store.get_tickets(conn, ids)],
    }
    if push_now:
        client, project = _codebase()
        out["sync"] = sync_approved(conn, client, project=project, dry_run=False)
    return out


# ---------- Codebase ----------

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)
CODEBASE_ENV = ("CODEBASE_ACCOUNT", "CODEBASE_USERNAME", "CODEBASE_API_KEY")


def _default_assignee_for(conn, user) -> str:
    cfg = store.get_codebase_settings(conn, user["id"])
    raw = (cfg["username"] if cfg and cfg["username"] else os.environ.get("CODEBASE_USERNAME", "")) or user["username"]
    return raw.split("/")[-1].strip()


def _project_context(conn, user) -> dict:
    ctx: dict = {"default_assignee": _default_assignee_for(conn, user), "assignees": [], "categories": []}
    try:
        client, project = _codebase(need_project=True)
        ctx["project"] = project
        ctx["assignees"] = client.list_assignees(project)
        ctx["categories"] = client.list_categories(project)
    except Exception:
        pass
    return ctx


def _codebase(project=None, need_project=True):
    """(client, project): prefers the user's saved CodebaseHQ connection in SQLite, falls back to backend/.env."""
    try:
        conn = store.connect()
        user = _me(conn)
        cfg = store.get_codebase_settings(conn, user["id"])
    except Exception:
        cfg = None

    if cfg and cfg["account"] and cfg["username"] and cfg["api_key"]:
        proj = (project or cfg["project"] or os.environ.get("CODEBASE_PROJECT", "")).strip()
        if need_project and not proj:
            raise ValueError("Set a default CodebaseHQ project in Settings (or pass project).")
        return CodebaseClient(cfg["account"], cfg["username"], cfg["api_key"]), proj

    missing = [k for k in CODEBASE_ENV if not os.environ.get(k)]
    project = (project or os.environ.get("CODEBASE_PROJECT", "")).strip()
    if need_project and not project:
        missing.append("CODEBASE_PROJECT (or pass project)")
    if missing:
        raise ValueError(f"Connect CodebaseHQ in Settings or set {', '.join(missing)} in backend/.env.")
    client = CodebaseClient(*(os.environ[k] for k in CODEBASE_ENV))
    return client, project


@mcp.tool(annotations=WRITE)
def push_to_codebase(dry_run: bool = False) -> list[dict]:
    """Send every approved ticket to Codebase now (the same as `python -m git.codebase`).
    Each becomes 'created' with its Codebase number, or 'failed' with the reason.
    dry_run=True shows what would be sent without sending."""
    client, project = _codebase()
    return sync_approved(store.connect(), client, project=project, dry_run=dry_run)


@mcp.tool(annotations=READ)
def codebase_projects() -> list[dict]:
    """All Codebase projects this account can see, with their permalinks."""
    client, _ = _codebase(need_project=False)
    return client.list_projects()


@mcp.tool(annotations=READ)
def codebase_project_info(project: str | None = None) -> dict:
    """Valid statuses, priorities, categories and assignees (with ids) for a project.
    Use these ids with update_codebase_ticket."""
    client, project = _codebase(project)
    return {
        "project": project,
        "statuses": client.list_statuses(project),
        "priorities": client.list_priorities(project),
        "categories": client.list_categories(project),
        "assignees": client.list_assignees(project),
    }


@mcp.tool(annotations=READ)
def codebase_tickets(query: str = "status:open", page: int = 1, project: str | None = None) -> list[dict]:
    """Search tickets in Codebase, 20 per page. query uses Codebase search, e.g. "status:open",
    "status:closed", "assignee:me", "priority:high"."""
    client, project = _codebase(project)
    return client.list_tickets(project, query=query, page=page)


@mcp.tool(annotations=READ)
def codebase_ticket_notes(ticket_id: int, project: str | None = None) -> list[dict]:
    """All notes and updates on one Codebase ticket, oldest first."""
    client, project = _codebase(project)
    return client.get_ticket_notes(project, ticket_id)


@mcp.tool(annotations=WRITE)
def update_codebase_ticket(
    ticket_id: int,
    content: str = "",
    status_id: str | None = None,
    priority_id: str | None = None,
    assignee_id: str | None = None,
    minutes: int | None = None,
    project: str | None = None,
) -> dict:
    """Comment on, reassign, reprioritise, reopen or close a Codebase ticket by posting a note.
    To close it, pass a status_id whose status has treat_as_closed (see codebase_project_info).
    minutes also logs time on the ticket. Confirm with the user before calling."""
    client, project = _codebase(project)
    return client.update_ticket(
        project, ticket_id, content=content, status_id=status_id, priority_id=priority_id,
        assignee_id=assignee_id, minutes=minutes,
    )


@mcp.tool(annotations=READ)
def working_hours(
    period: Literal["day", "week", "month", "all"] = "month",
    user_id: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    project: str | None = None,
) -> dict:
    """Hours logged in Codebase, in total and per person. Dates are YYYY-MM-DD and override period.
    user_id comes from codebase_project_info's assignees."""
    client, project = _codebase(project)
    return client.get_working_hours(project, period=period, user_id=user_id, date_from=date_from, date_to=date_to)


@mcp.tool(annotations=WRITE)
def log_time(summary: str, minutes: int, session_date: str | None = None, project: str | None = None) -> dict:
    """Log a time session in Codebase (session_date YYYY-MM-DD, default today). Confirm with the user first."""
    client, project = _codebase(project)
    return client.log_time(project, summary, minutes, session_date=session_date)


# ---------- "Connected to MCP" in the web app ----------

CLIENT_ID = secrets.token_hex(8)
HEARTBEAT_SECONDS = 15
SAMPLING_POLL_SECONDS = 2
SAMPLING_TIMEOUT_SECONDS = 60
_presence_lock = threading.Lock()
_client_info: dict[str, str | bool | None] = {"name": "MCP Client", "version": None, "supports_sampling": False}
_heartbeat_started = False


def _resolve_user_id(conn):
    name = os.environ.get("AUTOTICKETER_USER", "").strip()
    if not name:
        return None
    row = conn.execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()
    return row["id"] if row else None


def _touch_presence(conn=None, user_id=None):
    """Ensure this MCP server process is recorded as live in mcp_clients."""
    try:
        db = conn or store.connect()
        uid = user_id if user_id is not None else _resolve_user_id(db)
        with _presence_lock:
            name = str(_client_info.get("name") or "MCP Client")
            version = _client_info.get("version")
            supports_sampling = bool(_client_info.get("supports_sampling"))
        store.mcp_heartbeat(db, CLIENT_ID, uid, name, version, supports_sampling=supports_sampling)
    except sqlite3.Error:
        pass  # busy DB: the next beat or tool call catches up


def _connected(client_info=None, capabilities=None):
    """Note which app connected, keep checking in while it stays, remove it on exit."""
    global _heartbeat_started
    if client_info or capabilities is not None:
        with _presence_lock:
            if client_info:
                if client_info.get("name"):
                    _client_info["name"] = client_info["name"]
                if client_info.get("version") is not None:
                    _client_info["version"] = client_info.get("version")
            if capabilities is not None:
                _client_info["supports_sampling"] = bool(
                    isinstance(capabilities, dict) and capabilities.get("sampling") is not None
                )

    _touch_presence()

    with _presence_lock:
        if _heartbeat_started:
            return
        _heartbeat_started = True

    atexit.register(lambda: store.mcp_disconnect(store.connect(), CLIENT_ID))

    def heartbeat():
        beat = store.connect()  # sqlite connections stay in their own thread
        while True:
            time.sleep(HEARTBEAT_SECONDS)
            _touch_presence(beat)

    threading.Thread(target=heartbeat, daemon=True).start()


def _matches_target(target_client: str, client_name: str) -> bool:
    """True if a web UI draft request is meant for this connected MCP client (or any client)."""
    target = (target_client or "").strip().lower()
    if not target:
        return True
    name = (client_name or "").strip().lower()
    if target in name or name in target:
        return True
    aliases = {
        "claude code": "claude-code",
        "vs code": "vscode",
        "visual studio code": "vscode",
    }
    return aliases.get(target, target) in name


def _extract_sampling_text(result: dict) -> str:
    """Pull plain text from an MCP sampling/createMessage result payload."""
    content = result.get("content")
    if isinstance(content, dict):
        return str(content.get("text") or "")
    if isinstance(content, list):
        return "".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
    return ""


async def serve():
    """Dual-way MCP over stdio:
    - Client -> Server: standard MCP tools (draft_tickets, approve_tickets, pending_draft_requests, submit_drafts...)
    - Server -> Client: when the connected app advertises MCP `sampling` capability, automatically sends
      `sampling/createMessage` for pending web UI draft requests and writes the parsed tickets back to SQLite.
    """
    _connected()
    pending_sampling: dict[str, tuple[anyio.Event, dict]] = {}
    in_flight_requests: set[int] = set()

    async with stdio_server() as (read, write):
        send, recv = anyio.create_memory_object_stream[SessionMessage | Exception](0)

        async def tap():
            async with send:
                async for msg in read:
                    if isinstance(msg, SessionMessage):
                        inner = getattr(msg.message, "root", msg.message)
                        if isinstance(inner, JSONRPCRequest) and inner.method == "initialize":
                            params = inner.params or {}
                            _connected(params.get("clientInfo") or {}, params.get("capabilities") or {})
                        elif isinstance(inner, (JSONRPCResponse, JSONRPCError)) and str(inner.id) in pending_sampling:
                            ev, box = pending_sampling[str(inner.id)]
                            box["message"] = inner
                            ev.set()
                            continue  # handled by sampling_worker, don't forward to low-level server
                    await send.send(msg)

        async def sampling_worker():
            """Poll pending web UI draft requests and auto-draft via MCP `sampling/createMessage` when supported."""
            conn = store.connect()
            while True:
                await anyio.sleep(SAMPLING_POLL_SECONDS)
                with _presence_lock:
                    can_sample = bool(_client_info.get("supports_sampling"))
                    client_name = str(_client_info.get("name") or "MCP Client")
                if not can_sample:
                    continue
                uid = _resolve_user_id(conn)
                if uid is None:
                    continue
                try:
                    rows = store.list_mcp_draft_requests(conn, uid, status="pending", limit=5)
                except sqlite3.Error:
                    continue
                for r in rows:
                    rid = r["id"]
                    if rid in in_flight_requests or not _matches_target(r["target_client"], client_name):
                        continue
                    in_flight_requests.add(rid)
                    rpc_id = f"autoticketer-sample-{rid}"
                    ev = anyio.Event()
                    box: dict = {}
                    pending_sampling[rpc_id] = (ev, box)
                    try:
                        user_row = conn.execute("SELECT id, username FROM users WHERE id = ?", (uid,)).fetchone()
                        pctx = _project_context(conn, user_row) if user_row else {}
                        req_msg = JSONRPCRequest(
                            jsonrpc="2.0",
                            id=rpc_id,
                            method="sampling/createMessage",
                            params={
                                "messages": [
                                    {
                                        "role": "user",
                                        "content": {"type": "text", "text": build_prompt(r["message"], project_context=pctx)},
                                    }
                                ],
                                "maxTokens": 2048,
                            },
                        )
                        await write.send(SessionMessage(req_msg))
                        with anyio.move_on_after(SAMPLING_TIMEOUT_SECONDS):
                            await ev.wait()
                        reply = box.get("message")
                        if isinstance(reply, JSONRPCResponse) and isinstance(reply.result, dict):
                            text = _extract_sampling_text(reply.result)
                            if text.strip():
                                tickets = parse_tickets(text)
                                default_me = pctx.get("default_assignee", "")
                                if default_me:
                                    for t in tickets:
                                        if not t.get("assignee"):
                                            t["assignee"] = default_me
                                store.complete_mcp_draft_request(
                                    conn, rid, uid, json.dumps(tickets), handled_by=client_name
                                )
                    except Exception:
                        pass  # leave request pending so manual paste fallback still works
                    finally:
                        pending_sampling.pop(rpc_id, None)
                        in_flight_requests.discard(rid)

        async with anyio.create_task_group() as tg:
            tg.start_soon(tap)
            tg.start_soon(sampling_worker)
            server = getattr(mcp, "_lowlevel_server", None) or mcp._mcp_server
            await server.run(recv, write, server.create_initialization_options())
            tg.cancel_scope.cancel()


if __name__ == "__main__":
    anyio.run(serve)
