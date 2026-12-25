"""MCP server: lets Claude (Claude Code, Claude Desktop) draft and approve tickets for you.

  draft_tickets(message)    AI drafts from a team message. Nothing is saved.
  approve_tickets(tickets)  Saves them as 'approved' under your login; the Codebase sync picks them up.
  my_tickets(status)        Your saved tickets and where they are.

Claude asks your permission before each tool call: approve_tickets only runs when you allow it.
Tickets are saved under AUTOTICKETER_USER (a username from: python -m db users).

Add to Claude Code (needs: pip install mcp):
  claude mcp add autoticketer -e AUTOTICKETER_USER=<you> -- python D:/c_a/backend/mcp_server.py
"""
import os
import sqlite3
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

import env  # noqa: F401  loads backend/.env
from ai.extract import extract_tickets
from db import store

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


if __name__ == "__main__":
    mcp.run()  # stdio
