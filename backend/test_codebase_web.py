"""Offline test for the Codebase web routes. Run: python test_codebase_web.py"""
import os
import tempfile

os.environ["TICKETS_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

from api import codebase_routes as routes  # noqa: E402
from db import store  # noqa: E402


class Fake:
    def __init__(self, account, username, api_key):
        self.key = api_key

    def list_projects(self):
        if self.key == "bad":
            raise RuntimeError("Codebase API GET /projects failed (401): no")
        return [{"name": "Demo", "permalink": "demo", "status": "active"}]

    def list_tickets(self, project, query="", page=1):
        if page > 1:
            raise RuntimeError("failed (404)")
        assert query == 'status:open assignee:"sam"', query
        return [{"id": i, "status": "1", "priority": "2", "reporter": "sam"} for i in range(20)]

    def list_statuses(self, project):
        return [{"id": "1", "name": "New"}]

    def list_priorities(self, project):
        return [{"id": "2", "name": "High"}]


routes.CodebaseClient = Fake
conn = store.connect()
ctx = {"user": {"id": store.add_user(conn, "a", "password123")}}
other = {"user": {"id": store.add_user(conn, "b", "password123")}}
body = {"account": "https://acme.codebasehq.com", "username": "acme/sam", "api_key": "good", "project": ""}

try:
    routes.save_settings({**body, "api_key": "bad"}, {}, ctx)
    raise AssertionError("bad key accepted")
except routes.CodebaseError:
    pass
assert not routes.get_settings({}, {}, ctx)[1]["configured"]

saved = routes.save_settings(body, {}, ctx)[1]
assert saved["account"] == "acme" and saved["project"] == "demo" and "good" not in str(saved)
assert not routes.get_settings({}, {}, other)[1]["configured"], "settings leaked to another user"

found = routes.tickets({}, {}, ctx)[1]["tickets"]
assert len(found) == 20 and found[0]["status"] == "New" and found[0]["priority"] == "High"
print("ok")
