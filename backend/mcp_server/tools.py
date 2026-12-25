"""Shared MCP tool definitions and JSON-RPC 2.0 dispatcher."""

import json
import os
from pathlib import Path
from typing import Any, Callable, Optional

from db import store
from git.codebase.client import CodebaseClient
from git.codebase.sync import sync_approved

MCP_PROTOCOL_VERSION = "2024-11-05"


def load_dotenv() -> None:
    for candidate in (Path(".env"), Path("../.env"), Path("../temp/.env")):
        if not candidate.exists():
            continue
        for line in candidate.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def get_client_from_env() -> CodebaseClient:
    load_dotenv()
    return CodebaseClient(
        account=os.environ["CODEBASE_ACCOUNT"],
        username=os.environ["CODEBASE_USERNAME"],
        api_key=os.environ["CODEBASE_API_KEY"],
    )


def _default_project(args: dict) -> str:
    load_dotenv()
    proj = (args.get("project") or os.environ.get("CODEBASE_PROJECT", "")).strip()
    if not proj:
        raise ValueError("Missing 'project' argument and CODEBASE_PROJECT env var.")
    return proj


TOOLS: list[dict] = [
    {
        "name": "list_projects",
        "description": "List all accessible CodebaseHQ projects and their permalinks.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_tickets",
        "description": "List/search tickets in a CodebaseHQ project (e.g. query='status:open' or 'status:closed').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "Project permalink (optional if CODEBASE_PROJECT is set)"},
                "query": {"type": "string", "description": "Search query, e.g. 'status:open' or 'status:closed'", "default": "status:open"},
                "page": {"type": "integer", "description": "Page number (20 tickets per page)", "default": 1},
            },
        },
    },
    {
        "name": "get_ticket_notes",
        "description": "Get all notes/updates for a specific CodebaseHQ ticket.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "ticket_id": {"type": "integer"},
            },
            "required": ["ticket_id"],
        },
    },
    {
        "name": "get_project_metadata",
        "description": "Get valid statuses, priorities, categories, and assignees for a CodebaseHQ project.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}},
        },
    },
    {
        "name": "create_ticket",
        "description": "Create a new ticket in CodebaseHQ.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "summary": {"type": "string"},
                "ticket_type": {"type": "string", "enum": ["task", "bug", "enhancement"], "default": "task"},
                "priority_id": {"type": "string"},
                "status_id": {"type": "string"},
                "description": {"type": "string", "default": ""},
                "assignee_id": {"type": "string"},
                "category_id": {"type": "string"},
            },
            "required": ["summary"],
        },
    },
    {
        "name": "update_ticket",
        "description": "Update, reopen, or close a CodebaseHQ ticket by posting a note (and optionally log minutes).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "ticket_id": {"type": "integer"},
                "content": {"type": "string", "default": ""},
                "status_id": {"type": "string", "description": "Target status ID (from get_project_metadata)"},
                "priority_id": {"type": "string"},
                "assignee_id": {"type": "string"},
                "minutes": {"type": "integer", "description": "Optional working minutes to log"},
            },
            "required": ["ticket_id"],
        },
    },
    {
        "name": "get_working_hours",
        "description": "Calculate working hours overall and per user for a project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "period": {"type": "string", "enum": ["day", "week", "month", "all"], "default": "month"},
                "user_id": {"type": "string"},
                "date_from": {"type": "string", "description": "YYYY-MM-DD"},
                "date_to": {"type": "string", "description": "YYYY-MM-DD"},
            },
        },
    },
    {
        "name": "log_time",
        "description": "Log a time session in CodebaseHQ.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "summary": {"type": "string"},
                "minutes": {"type": "integer"},
                "session_date": {"type": "string", "description": "YYYY-MM-DD"},
            },
            "required": ["summary", "minutes"],
        },
    },
    {
        "name": "queue_ticket",
        "description": "Add a ticket to the local SQLite staging queue (status: pending).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "description": {"type": "string", "default": ""},
                "type": {"type": "string", "enum": ["bug", "enhancement", "task"], "default": "task"},
                "priority": {"type": "string", "enum": ["critical", "high", "normal", "low"], "default": "normal"},
                "assignee": {"type": "string"},
            },
            "required": ["summary"],
        },
    },
    {
        "name": "list_queue",
        "description": "List tickets in the local SQLite staging queue.",
        "inputSchema": {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["pending", "approved", "created", "failed"]}},
        },
    },
    {
        "name": "approve_queue",
        "description": "Approve pending/failed tickets in the local SQLite queue.",
        "inputSchema": {
            "type": "object",
            "properties": {"ids": {"type": "array", "items": {"type": "integer"}}},
        },
    },
    {
        "name": "sync_approved_tickets",
        "description": "Push all approved tickets from the SQLite queue to CodebaseHQ.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
        },
    },
]


def call_tool(name: str, args: dict, client_factory: Callable[[], CodebaseClient] = get_client_from_env) -> Any:
    if name == "list_projects":
        return client_factory().list_projects()
    if name == "list_tickets":
        return client_factory().list_tickets(_default_project(args), query=args.get("query", "status:open"), page=int(args.get("page", 1)))
    if name == "get_ticket_notes":
        return client_factory().get_ticket_notes(_default_project(args), args["ticket_id"])
    if name == "get_project_metadata":
        c = client_factory()
        proj = _default_project(args)
        return {
            "project": proj,
            "statuses": c.list_statuses(proj),
            "priorities": c.list_priorities(proj),
            "categories": c.list_categories(proj),
            "assignees": c.list_assignees(proj),
        }
    if name == "create_ticket":
        return client_factory().create_ticket(
            project=_default_project(args),
            summary=args["summary"],
            ticket_type=args.get("ticket_type", "task"),
            priority_id=args.get("priority_id"),
            status_id=args.get("status_id"),
            description=args.get("description", ""),
            assignee_id=args.get("assignee_id"),
            category_id=args.get("category_id"),
        )
    if name == "update_ticket":
        return client_factory().update_ticket(
            project=_default_project(args),
            ticket_id=args["ticket_id"],
            content=args.get("content", ""),
            status_id=args.get("status_id"),
            priority_id=args.get("priority_id"),
            assignee_id=args.get("assignee_id"),
            minutes=args.get("minutes"),
        )
    if name == "get_working_hours":
        return client_factory().get_working_hours(
            project=_default_project(args),
            period=args.get("period", "month"),
            user_id=args.get("user_id"),
            date_from=args.get("date_from"),
            date_to=args.get("date_to"),
        )
    if name == "log_time":
        return client_factory().log_time(
            project=_default_project(args),
            summary=args["summary"],
            minutes=int(args["minutes"]),
            session_date=args.get("session_date"),
        )
    if name == "queue_ticket":
        conn = store.connect()
        ids = store.add_tickets(conn, [args])
        return {"queued_ids": ids}
    if name == "list_queue":
        conn = store.connect()
        return [dict(r) for r in store.list_tickets(conn, args.get("status"))]
    if name == "approve_queue":
        conn = store.connect()
        count = store.approve(conn, args.get("ids"))
        return {"approved_count": count}
    if name == "sync_approved_tickets":
        conn = store.connect()
        return sync_approved(conn, client_factory(), project=_default_project(args), dry_run=bool(args.get("dry_run", False)))
    raise KeyError(f"Unknown tool: {name}")


def handle_mcp_request(msg: dict, client_factory: Callable[[], CodebaseClient] = get_client_from_env) -> Optional[dict]:
    """Process a single JSON-RPC 2.0 MCP message. Returns None for notifications."""
    req_id = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "autoTicketer-mcp", "version": "0.1.0"},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            data = call_tool(tool_name, tool_args, client_factory=client_factory)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(data, indent=2)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                },
            }
    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }
