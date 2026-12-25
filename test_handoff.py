"""Checks the ai/ -> db/ hand-off without calling Gemini. Run: python test_handoff.py"""
import json
import sqlite3

from ai.extract import extract_tickets
from db import store

# A messy reply like a small model gives: fenced, chatty, one bad value, one empty ticket.
FAKE_REPLY = "Sure! Here you go:\n```json\n" + json.dumps([
    {"summary": "Login fails on Safari", "description": "Submit does nothing", "type": "Bug",
     "priority": "URGENT!!", "assignee": "rahul"},
    {"summary": "Add dark mode", "description": "", "type": "feature", "priority": "low", "assignee": ""},
    {"summary": "  ", "type": "bug"},
]) + "\n```"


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


if __name__ == "__main__":
    test_handoff()
    print("ok")
