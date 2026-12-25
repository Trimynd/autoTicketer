"""Stdlib ThreadingHTTPServer routing REST endpoints, Swagger UI, and MCP."""

import json
import os
import re
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Optional

from ai.extract import extract_tickets
from api.openapi import SWAGGER_HTML, build_openapi_spec
from db import store
from git.codebase.client import CodebaseClient
from git.codebase.sync import sync_approved
from mcp_server.tools import get_client_from_env, handle_mcp_request


def make_handler(
    client_factory: Callable[[], CodebaseClient] = get_client_from_env,
    db_conn_factory: Callable[[], Any] = store.connect,
):
    class ApiHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length == 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw) if raw.strip() else {}

        def do_OPTIONS(self) -> None:
            self._send_json(204, {})

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = urllib.parse.parse_qs(parsed.query)

            try:
                if path == "/health":
                    return self._send_json(200, {"status": "ok"})
                if path == "/openapi.json":
                    host = self.headers.get("Host", "localhost:8000")
                    return self._send_json(200, build_openapi_spec(f"http://{host}"))
                if path in ("/docs", "/"):
                    return self._send_html(200, SWAGGER_HTML)
                if path == "/ui":
                    ui_file = Path(__file__).resolve().parents[2] / "temp" / "index.html"
                    if ui_file.exists():
                        return self._send_html(200, ui_file.read_text(encoding="utf-8"))
                    return self._send_json(404, {"error": "temp/index.html not found"})
                if path == "/api/projects":
                    return self._send_json(200, client_factory().list_projects())
                if path == "/api/ai/extract":
                    text = (body.get("message") or "").strip()
                    if not text:
                        return self._send_json(400, {"error": "Missing 'message'"})
                    tickets = extract_tickets(text)
                    conn = db_conn_factory()
                    ids = store.add_tickets(conn, tickets, source_text=text)
                    return self._send_json(201, {"queued_ids": ids, "tickets": tickets})

                if path == "/api/queue":
                    status = qs.get("status", [None])[0]
                    conn = db_conn_factory()
                    return self._send_json(200, [dict(r) for r in store.list_tickets(conn, status)])

                m = re.fullmatch(r"/api/projects/([^/]+)/(statuses|priorities|categories|assignees)", path)
                if m:
                    proj, kind = m.group(1), m.group(2)
                    c = client_factory()
                    fn = getattr(c, f"list_{kind}")
                    return self._send_json(200, fn(proj))

                m = re.fullmatch(r"/api/projects/([^/]+)/tickets", path)
                if m:
                    proj = m.group(1)
                    query = qs.get("query", ["status:open"])[0]
                    page = int(qs.get("page", ["1"])[0])
                    return self._send_json(200, client_factory().list_tickets(proj, query=query, page=page))

                m = re.fullmatch(r"/api/projects/([^/]+)/tickets/(\d+)/notes", path)
                if m:
                    proj, tid = m.group(1), int(m.group(2))
                    return self._send_json(200, client_factory().get_ticket_notes(proj, tid))

                m = re.fullmatch(r"/api/projects/([^/]+)/(time-sessions|working-hours)", path)
                if m:
                    proj, kind = m.group(1), m.group(2)
                    period = qs.get("period", ["month"])[0]
                    uid = qs.get("user_id", [None])[0]
                    d_from = qs.get("from", [None])[0]
                    d_to = qs.get("to", [None])[0]
                    c = client_factory()
                    if kind == "time-sessions":
                        return self._send_json(200, c.get_time_sessions(proj, period=period, user_id=uid, date_from=d_from, date_to=d_to))
                    return self._send_json(200, c.get_working_hours(proj, period=period, user_id=uid, date_from=d_from, date_to=d_to))

                return self._send_json(404, {"error": f"Not found: {path}"})
            except Exception as exc:
                return self._send_json(500, {"error": str(exc)})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/")
            try:
                body = self._read_json()
                if path == "/mcp":
                    resp = handle_mcp_request(body, client_factory=client_factory)
                    return self._send_json(200, resp or {})

                if path == "/api/ai/extract":
                    text = (body.get("message") or "").strip()
                    if not text:
                        return self._send_json(400, {"error": "Missing 'message'"})
                    tickets = extract_tickets(text)
                    conn = db_conn_factory()
                    ids = store.add_tickets(conn, tickets, source_text=text)
                    return self._send_json(201, {"queued_ids": ids, "tickets": tickets})

                if path == "/api/queue":
                    conn = db_conn_factory()
                    ids = store.add_tickets(conn, [body])
                    return self._send_json(201, {"queued_ids": ids})

                if path == "/api/queue/approve":
                    conn = db_conn_factory()
                    count = store.approve(conn, body.get("ids"))
                    return self._send_json(200, {"approved_count": count})

                if path == "/api/queue/sync":
                    conn = db_conn_factory()
                    proj = (body.get("project") or os.environ.get("CODEBASE_PROJECT", "")).strip()
                    if not proj:
                        return self._send_json(400, {"error": "Missing project"})
                    res = sync_approved(conn, client_factory(), project=proj, dry_run=bool(body.get("dry_run", False)))
                    return self._send_json(200, res)

                m = re.fullmatch(r"/api/projects/([^/]+)/tickets", path)
                if m:
                    proj = m.group(1)
                    created = client_factory().create_ticket(
                        project=proj,
                        summary=body["summary"],
                        ticket_type=body.get("ticket_type", "task"),
                        priority_id=body.get("priority_id"),
                        status_id=body.get("status_id"),
                        description=body.get("description", ""),
                        assignee_id=body.get("assignee_id"),
                        category_id=body.get("category_id"),
                    )
                    return self._send_json(201, created)

                m = re.fullmatch(r"/api/projects/([^/]+)/tickets/(\d+)/notes", path)
                if m:
                    proj, tid = m.group(1), int(m.group(2))
                    note = client_factory().update_ticket(
                        project=proj,
                        ticket_id=tid,
                        content=body.get("content", ""),
                        status_id=body.get("status_id"),
                        priority_id=body.get("priority_id"),
                        assignee_id=body.get("assignee_id"),
                        minutes=body.get("minutes"),
                    )
                    return self._send_json(201, note)

                m = re.fullmatch(r"/api/projects/([^/]+)/time-sessions", path)
                if m:
                    proj = m.group(1)
                    sess = client_factory().log_time(
                        project=proj,
                        summary=body["summary"],
                        minutes=int(body["minutes"]),
                        session_date=body.get("session_date"),
                    )
                    return self._send_json(201, sess)

                return self._send_json(404, {"error": f"Not found: {path}"})
            except Exception as exc:
                return self._send_json(500, {"error": str(exc)})

        def do_DELETE(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/")
            try:
                m = re.fullmatch(r"/api/projects/([^/]+)/time-sessions/([^/]+)", path)
                if m:
                    proj, sid = m.group(1), m.group(2)
                    client_factory().delete_time_session(proj, sid)
                    return self._send_json(200, {"deleted": sid})
                return self._send_json(404, {"error": f"Not found: {path}"})
            except Exception as exc:
                return self._send_json(500, {"error": str(exc)})

        def log_message(self, format: str, *args) -> None:
            pass  # keep test output clean

    return ApiHandler


def create_server(host: str = "127.0.0.1", port: int = 8000, **kwargs) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(**kwargs))
