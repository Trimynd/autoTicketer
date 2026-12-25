"""Offline test for db -> git/codebase hand-off (no live API calls). Run: python test_codebase_sync.py"""

import threading

from db import store
from git.codebase import sync
from git.codebase.sync import SyncBusy, sync_approved, sync_forever


class FakeCodebaseClient:
    def __init__(self):
        self.created = []

    def list_priorities(self, project):
        return [{"id": "10", "name": "Normal"}, {"id": "20", "name": "High"}]

    def list_statuses(self, project):
        return [{"id": "1", "name": "New", "treat_as_closed": False}]

    def list_assignees(self, project):
        return [{"id": "99", "username": "rahul-sharma", "first_name": "Rahul", "last_name": "Sharma", "email": ""}]

    def create_ticket(self, project, summary, ticket_type, priority_id, status_id, description="", assignee_id=None):
        if "FAIL" in summary:
            raise RuntimeError("simulated API error")
        self.created.append({
            "project": project,
            "summary": summary,
            "ticket_type": ticket_type,
            "priority_id": priority_id,
            "status_id": status_id,
            "assignee_id": assignee_id,
        })
        return {"id": 400 + len(self.created), "summary": summary}


def test_sync():
    conn = store.connect(":memory:")
    ids = store.add_tickets(conn, [
        {"summary": "Login fails", "description": "500 on submit", "type": "bug", "priority": "high", "assignee": "rahul"},
        {"summary": "FAIL me", "description": "", "type": "task", "priority": "normal", "assignee": None},
    ])
    store.approve(conn)

    client = FakeCodebaseClient()
    dry = sync_approved(conn, client, project="demo-project", dry_run=True)
    assert len(dry) == 2 and len(client.created) == 0
    assert dry[0]["assignee_id"] == "99" and dry[0]["priority_id"] == "20"

    res = sync_approved(conn, client, project="demo-project", dry_run=False)
    assert res[0]["status"] == "created" and res[0]["codebase_ticket_id"] == 401
    assert res[1]["status"] == "failed" and "simulated API error" in res[1]["error"]

    created_rows = store.list_tickets(conn, "created")
    failed_rows = store.list_tickets(conn, "failed")
    assert len(created_rows) == 1 and created_rows[0]["codebase_ticket_id"] == 401
    assert len(failed_rows) == 1 and failed_rows[0]["id"] == ids[1]



def test_one_sync_at_a_time():
    conn = store.connect(":memory:")
    store.add_tickets(conn, [{"summary": "A", "type": "task"}], status="approved")
    assert store.try_lock(conn, sync.LOCK, 60)  # another sync is sending right now
    try:
        sync_approved(conn, FakeCodebaseClient(), "p")
        raise AssertionError("ran while another sync held the lock")
    except SyncBusy:
        pass
    store.unlock(conn, sync.LOCK)
    assert sync_approved(conn, FakeCodebaseClient(), "p")[0]["status"] == "created"
    assert store.try_lock(conn, sync.LOCK, 60)  # the run let go of the lock
    assert not store.try_lock(conn, sync.LOCK, 60)
    conn.execute("UPDATE locks SET until = datetime('now', '-1 minute')")  # holder crashed
    assert store.try_lock(conn, sync.LOCK, 60)  # expired lock is taken over


def test_sync_forever():
    conn = store.connect(":memory:")
    store.add_tickets(conn, [{"summary": "A", "type": "task"}], status="approved")
    client, runs, stop = FakeCodebaseClient(), [], threading.Event()

    def on_run(result):
        runs.append(result)
        if len(runs) == 2:
            stop.set()

    sync_forever(0.01, on_run, make_client=lambda: (client, "p"), connect=lambda: conn, stop=stop)
    assert runs[0][0]["status"] == "created" and runs[1] == [] and len(client.created) == 1  # sent once

    def bad_settings():
        raise ValueError("Set CODEBASE_API_KEY in backend/.env.")

    errors, stop = [], threading.Event()
    sync_forever(0.01, lambda r: (errors.append(r), stop.set()), make_client=bad_settings, connect=lambda: conn, stop=stop)
    assert isinstance(errors[0], ValueError)  # reported, loop not crashed


if __name__ == "__main__":
    test_sync()
    test_one_sync_at_a_time()
    test_sync_forever()
    print("ok")
