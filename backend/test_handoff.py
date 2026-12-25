"""Checks the ai/ -> db/ hand-off without calling Gemini. Run: python test_handoff.py"""
import json
import sqlite3

from ai.extract import extract_tickets
from db import store

# A messy reply like a small model gives: chatter with a stray [] and brackets,
# fenced JSON, one bad value, one empty ticket, trailing text with a ']'.
FAKE_REPLY = "If nothing is actionable I'd return [], but [see below]:\n```json\n" + json.dumps([
    {"summary": "Login fails on Safari", "description": "Submit does nothing", "type": "Bug",
     "priority": "URGENT!!", "assignee": "rahul"},
    {"summary": "Add dark mode", "description": "", "type": "feature", "priority": "low", "assignee": ""},
    {"summary": "  ", "type": "bug"},
]) + "\n```\nLet me know if you need more] tickets."


def test_handoff():
    tickets = extract_tickets("login broken on safari!! rahul pls. also dark mode?", ask=lambda prompt: FAKE_REPLY)
    assert [t["summary"] for t in tickets] == ["Login fails on Safari", "Add dark mode"]
    assert tickets[0]["type"] == "bug" and tickets[0]["priority"] == "normal"  # unknown priority -> normal
    assert tickets[1]["type"] == "task"                                        # unknown type -> task

    conn = store.connect(":memory:")
    ids = store.add_tickets(conn, tickets, source_text="raw message")
    rows = store.list_tickets(conn, "pending")
    assert [r["id"] for r in rows] == ids and rows[1]["assignee"] is None

    assert store.approve(conn, [ids[0]]) == 1
    assert [r["id"] for r in store.list_tickets(conn, "approved")] == [ids[0]]

    try:  # the DB itself rejects values outside the contract
        store.add_tickets(conn, [{"summary": "x", "type": "nonsense"}])
        raise AssertionError("bad type was accepted")
    except sqlite3.IntegrityError:
        pass
    assert len(store.list_tickets(conn)) == 2  # failed insert left nothing behind


def test_logins():
    store.ITERATIONS = 1_000  # fast hashing for the test only
    conn = store.connect(":memory:")
    a, b = store.add_user(conn, "asha", "pw-asha-123"), store.add_user(conn, "ben", "pw-ben-1234")
    try:
        store.add_user(conn, "ASHA", "x" * 8)  # names are unique, ignoring case
        raise AssertionError("duplicate name was accepted")
    except sqlite3.IntegrityError:
        pass

    assert store.login(conn, "asha", "wrong") is None
    assert store.login(conn, "nobody", "pw-asha-123") is None
    token = store.login(conn, " Asha ", "pw-asha-123")
    assert store.session_user(conn, token)["id"] == a
    assert store.session_user(conn, "forged") is None and store.session_user(conn, None) is None
    assert token not in str(conn.execute("SELECT * FROM sessions").fetchall()[0][:])  # only the hash is stored

    [mine] = store.add_tickets(conn, [{"summary": "Asha's", "type": "task"}], status="failed", user_id=a)
    [theirs] = store.add_tickets(conn, [{"summary": "Ben's", "type": "task"}], status="failed", user_id=b)
    assert [r["id"] for r in store.list_tickets(conn, user_id=a)] == [mine]
    assert store.approve(conn, [mine, theirs], user_id=a) == 1  # can't retry someone else's
    assert store.list_tickets(conn, "failed")[0]["id"] == theirs

    store.logout(conn, token)
    assert store.session_user(conn, token) is None
    token = store.login(conn, "asha", "pw-asha-123")
    assert store.set_password(conn, "asha", "new-pw-1234")
    assert store.session_user(conn, token) is None  # password change logs out
    assert store.login(conn, "asha", "pw-asha-123") is None and store.login(conn, "asha", "new-pw-1234")



def test_mcp_presence():
    conn = store.connect(":memory:")
    a, b = store.add_user(conn, "asha", "x" * 8), store.add_user(conn, "ben", "x" * 8)
    store.mcp_connect(conn, "c1", a, "claude-code", "2.1.0")
    store.mcp_connect(conn, "c2", b, "antigravity")
    assert [c["name"] for c in store.mcp_clients(conn, a)] == ["claude-code"]  # only your own apps
    conn.execute("UPDATE mcp_clients SET last_seen = datetime('now', '-5 minutes') WHERE id = 'c1'")
    assert store.mcp_clients(conn, a) == []  # stopped checking in: not shown
    store.mcp_seen(conn, "c1")
    assert len(store.mcp_clients(conn, a)) == 1
    store.mcp_disconnect(conn, "c1")
    assert store.mcp_clients(conn, a) == []



def test_security():
    import os

    import env
    from api.__main__ import Limit

    tries = Limit(2, 60)
    assert tries.take("asha") and tries.take("asha") and not tries.take("asha")  # third try refused
    assert tries.take("ben")  # per key
    tries.clear("asha")
    assert tries.take("asha")  # a good login resets it

    os.environ["TEST_API_KEY"] = 'sk-"fake\\secret-123'
    try:
        reply = json.dumps({"error": "Gemini API 400: bad key " + os.environ["TEST_API_KEY"]})
        assert "fake" not in env.redact(reply) and "[hidden]" in env.redact(reply)  # also inside JSON
        assert env.redact("ticket 12345678") == "ticket 12345678"  # only secret-named variables
    finally:
        del os.environ["TEST_API_KEY"]


if __name__ == "__main__":
    test_handoff()
    test_logins()
    test_mcp_presence()
    test_security()
    print("ok")
