"""Sync approved tickets from SQLite queue to CodebaseHQ."""

import os
import threading
from typing import Optional

from db import store
from git.codebase.client import CodebaseClient

NEEDED = ("CODEBASE_ACCOUNT", "CODEBASE_USERNAME", "CODEBASE_API_KEY", "CODEBASE_PROJECT")
LOCK = "codebase-sync"
LOCK_SECONDS = 600  # ponytail: a sync longer than 10 min could overlap the next one; renew per ticket if queues get that big


class SyncBusy(RuntimeError):
    """Another sync is sending tickets right now."""


def missing_settings() -> list[str]:
    return [k for k in NEEDED if not os.environ.get(k)]


def client_from_env() -> tuple[CodebaseClient, str]:
    """(client, project) from CODEBASE_* (backend/.env). Raises ValueError naming what is missing."""
    if missing := missing_settings():
        raise ValueError(f"Set {', '.join(missing)} in backend/.env.")
    client = CodebaseClient(os.environ["CODEBASE_ACCOUNT"], os.environ["CODEBASE_USERNAME"], os.environ["CODEBASE_API_KEY"])
    return client, os.environ["CODEBASE_PROJECT"]


def _pick_priority_id(priorities: list[dict], priority_name: str) -> Optional[str]:
    target = (priority_name or "normal").strip().lower()
    by_name = {p["name"].strip().lower(): p["id"] for p in priorities}
    if target in by_name:
        return by_name[target]
    return by_name.get("normal") or (priorities[0]["id"] if priorities else None)


def _pick_open_status_id(statuses: list[dict]) -> Optional[str]:
    for s in statuses:
        if s["name"].strip().lower() == "new":
            return s["id"]
    for s in statuses:
        if not s.get("treat_as_closed"):
            return s["id"]
    return statuses[0]["id"] if statuses else None


def _match_category_id(categories: list[dict], name: Optional[str]) -> Optional[str]:
    if not name or not name.strip():
        return None
    q = name.strip().lower()
    for c in categories:
        if c["name"].strip().lower() == q or str(c["id"]) == q:
            return c["id"]
    for c in categories:
        if q in c["name"].strip().lower():
            return c["id"]
    return None


def _match_assignee_id(assignees: list[dict], name: Optional[str]) -> Optional[str]:
    if not name or not name.strip():
        return None
    q = name.strip().lower()
    for u in assignees:
        full = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip().lower()
        candidates = {
            u.get("username", "").lower(),
            u.get("first_name", "").lower(),
            u.get("last_name", "").lower(),
            full,
            u.get("email", "").lower(),
        }
        if q in candidates:
            return u["id"]
    # Fallback: partial match on username or full name
    for u in assignees:
        full = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip().lower()
        if q in u.get("username", "").lower() or q in full:
            return u["id"]
    return None


def sync_approved(conn, client, project: str, dry_run: bool = False) -> list[dict]:
    """Push all 'approved' tickets to CodebaseHQ and update status in SQLite.

    One sync at a time (the every-minute one, the CLI, Claude's push_to_codebase), so no
    ticket is created twice. Raises SyncBusy if another sync holds the lock."""
    if not store.list_tickets(conn, "approved"):
        return []  # nothing to do: no lock, no network
    if dry_run:
        return _sync(conn, client, project, dry_run=True)
    if not store.try_lock(conn, LOCK, LOCK_SECONDS):
        raise SyncBusy("Another Codebase sync is running. Try again in a minute.")
    try:
        return _sync(conn, client, project)  # re-reads 'approved' now that it holds the lock
    finally:
        store.unlock(conn, LOCK)


def sync_forever(every: float, on_run, make_client=client_from_env, connect=store.connect, stop=None) -> None:
    """Sync every `every` seconds until `stop` (a threading.Event) is set.
    on_run(results) after each run, on_run(exception) when one fails; a busy lock just waits for the next turn."""
    stop = stop or threading.Event()
    conn = connect()  # this thread's own connection
    while True:
        try:
            client, project = make_client()
            on_run(sync_approved(conn, client, project))
        except SyncBusy:
            pass
        except Exception as e:  # network, auth, bad settings: report and try again next turn
            on_run(e)
        if stop.wait(every):
            return


def _sync(conn, client, project: str, dry_run: bool = False) -> list[dict]:
    rows = store.list_tickets(conn, "approved")
    if not rows:
        return []

    priorities = client.list_priorities(project)
    statuses = client.list_statuses(project)
    categories = client.list_categories(project)
    assignees = client.list_assignees(project)
    default_status_id = _pick_open_status_id(statuses)

    default_me = getattr(client, "username", "")
    default_me = default_me.split("/")[-1] if default_me else ""

    results = []
    for row in rows:
        priority_id = _pick_priority_id(priorities, row["priority"])
        assignee_id = _match_assignee_id(assignees, row["assignee"] or default_me)
        category_val = row["category"] if "category" in row.keys() else ""
        tags_val = row["tags"] if "tags" in row.keys() else ""
        category_id = _match_category_id(categories, category_val)

        if dry_run:
            results.append({
                "queue_id": row["id"],
                "summary": row["summary"],
                "type": row["type"],
                "priority_id": priority_id,
                "status_id": default_status_id,
                "category_id": category_id,
                "assignee_id": assignee_id,
                "tags": tags_val,
                "dry_run": True,
            })
            continue

        try:
            created = client.create_ticket(
                project=project,
                summary=row["summary"],
                ticket_type=row["type"],
                priority_id=priority_id,
                status_id=default_status_id,
                description=row["description"],
                assignee_id=assignee_id,
                category_id=category_id,
                tags=tags_val,
            )
            with conn:
                conn.execute(
                    "UPDATE tickets SET status = 'created', codebase_ticket_id = ?, error = NULL WHERE id = ?",
                    (created["id"], row["id"]),
                )
            results.append({"queue_id": row["id"], "status": "created", "codebase_ticket_id": created["id"]})
        except Exception as exc:
            with conn:
                conn.execute(
                    "UPDATE tickets SET status = 'failed', error = ? WHERE id = ?",
                    (str(exc), row["id"]),
                )
            results.append({"queue_id": row["id"], "status": "failed", "error": str(exc)})

    return results
