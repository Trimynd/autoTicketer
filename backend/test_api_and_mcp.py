"""Offline integration test for REST API, Swagger UI, and MCP JSON-RPC. Run: python test_api_and_mcp.py"""

import json
import threading
import urllib.request

from api.server import create_server
from db import store


class MockClient:
    def list_projects(self):
        return [{"name": "Demo Project", "permalink": "demo-project", "status": "active"}]

    def list_statuses(self, project):
        return [{"id": "1", "name": "New", "treat_as_closed": False}]

    def list_priorities(self, project):
        return [{"id": "10", "name": "Normal"}]

    def list_categories(self, project):
        return [{"id": "20", "name": "R&D"}]

    def list_assignees(self, project):
        return [{"id": "99", "username": "alex", "first_name": "Alex", "last_name": "D", "email": ""}]

    def list_tickets(self, project, query="", page=1):
        return [{"id": 348, "summary": "Sample ticket", "status": "New"}]

    def get_working_hours(self, project, period="month", user_id=None, date_from=None, date_to=None):
        return {"project": project, "period": period, "total_minutes": 120, "total_hours": 2.0, "session_count": 1, "by_user": []}


def _req(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, str]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, resp.read().decode("utf-8")


def test_server():
    conn = store.connect(":memory:")
    server = create_server(host="127.0.0.1", port=0, client_factory=MockClient, db_conn_factory=lambda: conn)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        st, body = _req(f"{base}/health")
        assert st == 200 and json.loads(body)["status"] == "ok"

        st, body = _req(f"{base}/docs")
        assert st == 200 and "SwaggerUIBundle" in body

        st, body = _req(f"{base}/openapi.json")
        spec = json.loads(body)
        assert st == 200 and spec["openapi"] == "3.0.3" and "/api/projects/{project}/working-hours" in spec["paths"]

        st, body = _req(f"{base}/api/projects/demo-project/working-hours")
        assert st == 200 and json.loads(body)["total_hours"] == 2.0

        # MCP initialize + tools/list + tools/call
        st, body = _req(f"{base}/mcp", "POST", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert st == 200 and json.loads(body)["result"]["serverInfo"]["name"] == "autoTicketer-mcp"

        st, body = _req(f"{base}/mcp", "POST", {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = json.loads(body)["result"]["tools"]
        assert len(tools) >= 10

        st, body = _req(f"{base}/mcp", "POST", {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "get_working_hours", "arguments": {"project": "demo-project"}},
        })
        result_text = json.loads(body)["result"]["content"][0]["text"]
        assert json.loads(result_text)["total_hours"] == 2.0
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    test_server()
    print("ok")
