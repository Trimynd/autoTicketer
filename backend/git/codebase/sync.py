"""Sync approved tickets from SQLite queue to CodebaseHQ."""

from typing import Optional
from db import store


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
    """Push all 'approved' tickets to CodebaseHQ and update status in SQLite."""
    rows = store.list_tickets(conn, "approved")
    if not rows:
        return []

    priorities = client.list_priorities(project)
    statuses = client.list_statuses(project)
    assignees = client.list_assignees(project)
    default_status_id = _pick_open_status_id(statuses)

    results = []
    for row in rows:
        priority_id = _pick_priority_id(priorities, row["priority"])
        assignee_id = _match_assignee_id(assignees, row["assignee"])

        if dry_run:
            results.append({
                "queue_id": row["id"],
                "summary": row["summary"],
                "type": row["type"],
                "priority_id": priority_id,
                "status_id": default_status_id,
                "assignee_id": assignee_id,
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
