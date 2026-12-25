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
import os
import secrets
import sqlite3
import threading
import time
from typing import Literal

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.server.stdio import stdio_server
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCRequest, ToolAnnotations
from pydantic import BaseModel, Field

import env  # noqa: F401  loads backend/.env
from ai.extract import extract_tickets
from db import store
from git.codebase.client import CodebaseClient
from git.codebase.sync import sync_approved

mcp = FastMCP("autoticketer")


class Ticket(BaseModel):
    summary: str = Field(description="Subject: a short, specific title under 80 characters")
    description: str = Field("", description='Message: bullet points, one per line, each starting with "- "')
    type: Literal[store.TYPES]  # type: ignore[valid-type]
    priority: Literal[store.PRIORITIES] = "normal"  # type: ignore[valid-type]
    assignee: str = Field("", description="Name of the person it is for, or empty")


def _me(conn):
    name = os.environ.get("AUTOTICKETER_USER", "").strip()
    user = name and conn.execute("SELECT id, username FROM users WHERE username = ?", (name,)).fetchone()
    if not user:
        raise ValueError(
            f"AUTOTICKETER_USER is {name or 'not set'}: set it to a login from `python -m db users` "
            "in this MCP server's config."
        )
    return user


@mcp.tool(annotations=ToolAnnotations(title="Draft tickets", readOnlyHint=True, openWorldHint=True))
def draft_tickets(message: str) -> list[Ticket]:
    """Turn a messy team message (chat, standup note, bug report) into draft tickets, one per problem.
    Nothing is saved. Show the drafts to the user and let them change anything before approving."""
    return [Ticket(**t) for t in extract_tickets(message)]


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
    try:
        ids = store.add_tickets(
            conn, [t.model_dump() for t in tickets], source_text=message or None, status="approved", user_id=user["id"]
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
    keep = ("id", "summary", "type", "priority", "assignee", "status", "codebase_ticket_id", "error", "created_at")
    return [{k: r[k] for k in keep} for r in reversed(rows)]


# ---------- Codebase ----------

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)
CODEBASE_ENV = ("CODEBASE_ACCOUNT", "CODEBASE_USERNAME", "CODEBASE_API_KEY")


def _codebase(project=None, need_project=True):
    """(client, project): project defaults to CODEBASE_PROJECT."""
    missing = [k for k in CODEBASE_ENV if not os.environ.get(k)]
    project = (project or os.environ.get("CODEBASE_PROJECT", "")).strip()
    if need_project and not project:
        missing.append("CODEBASE_PROJECT (or pass project)")
    if missing:
        raise ValueError(f"Set {', '.join(missing)} in backend/.env.")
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


def _connected(client_info):
    """Note which app connected, keep checking in while it stays, remove it on exit."""
    conn = store.connect()
    try:
        user_id = _me(conn)["id"]
    except ValueError:
        user_id = None  # not shown to anyone until AUTOTICKETER_USER is set
    store.mcp_connect(conn, CLIENT_ID, user_id, client_info.get("name") or "unknown", client_info.get("version"))
    atexit.register(lambda: store.mcp_disconnect(store.connect(), CLIENT_ID))

    def heartbeat():
        beat = store.connect()  # sqlite connections stay in their own thread
        while True:
            time.sleep(HEARTBEAT_SECONDS)
            try:
                store.mcp_seen(beat, CLIENT_ID)
            except sqlite3.Error:
                pass  # busy DB: the next beat catches up

    threading.Thread(target=heartbeat, daemon=True).start()


async def serve():
    """mcp.run() over stdio, reading the client's name from its `initialize` request on the way in."""
    async with stdio_server() as (read, write):
        send, recv = anyio.create_memory_object_stream[SessionMessage | Exception](0)

        async def tap():
            async with send:
                async for msg in read:
                    if isinstance(msg, SessionMessage):
                        req = msg.message.root
                        if isinstance(req, JSONRPCRequest) and req.method == "initialize":
                            _connected((req.params or {}).get("clientInfo") or {})
                    await send.send(msg)

        async with anyio.create_task_group() as tg:
            tg.start_soon(tap)
            server = mcp._mcp_server  # what FastMCP.run_stdio_async uses
            await server.run(recv, write, server.create_initialization_options())
            tg.cancel_scope.cancel()


if __name__ == "__main__":
    anyio.run(serve)
