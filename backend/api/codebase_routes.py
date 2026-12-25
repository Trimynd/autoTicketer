"""Web routes for each person's own CodebaseHQ connection (Settings and Codebase pages).

Credentials are per user and never fall back to backend/.env: one person must not browse with another's key.
The API key is stored in tickets.db and is never sent back to the browser.
"""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from db import store
from git.codebase.client import CodebaseClient, normalize_account, normalize_project

MAX_PAGES = 2  # Codebase returns 20 tickets a page; 2 pages = up to 40 tickets fast
PERIODS = ("day", "week", "month", "all")
CACHE_TTL = 120.0
TICKETS_TTL = 45.0
_CACHE_LOCK = threading.Lock()
_META_CACHE: dict[tuple[str, str, str], tuple[float, dict]] = {}
_TICKETS_CACHE: dict[tuple[str, str, str, str, str], tuple[float, dict]] = {}
_HOURS_CACHE: dict[tuple[str, str, str, str, str], tuple[float, dict]] = {}


def _clear_user_caches():
    with _CACHE_LOCK:
        _META_CACHE.clear()
        _TICKETS_CACHE.clear()
        _HOURS_CACHE.clear()


class CodebaseError(Exception):
    """Shown to the user. Never a 401: the web app would read that as 'your login expired'."""


def _call(fn, *args, empty=None, **kwargs):
    """Run a Codebase request. `empty` is returned on 404, which Codebase uses for 'no (more) results'."""
    try:
        return fn(*args, **kwargs)
    except RuntimeError as e:
        text = str(e)
        if "(404)" in text and empty is not None:
            return empty
        if "(401)" in text or "(403)" in text:
            raise CodebaseError("Codebase rejected the account, username or API key.") from e
        raise CodebaseError(text[:300]) from e
    except OSError as e:
        raise CodebaseError(f"Can't reach CodebaseHQ: {e}") from e


def _connection(ctx):
    row = store.get_codebase_settings(store.connect(), ctx["user"]["id"])
    if not row:
        raise CodebaseError("Connect your CodebaseHQ account in Settings first.")
    return row, CodebaseClient(row["account"], row["username"], row["api_key"])


def _project(value, default):
    project = normalize_project(value or default)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", project):
        raise CodebaseError("That doesn't look like a project name.")
    return project


def _short_name(username):
    return username.split("/")[-1]


def _public(row):
    return {
        "configured": bool(row),
        "account": row["account"] if row else "",
        "username": row["username"] if row else "",
        "project": row["project"] if row else "",
        "has_api_key": bool(row),
    }


def _get_meta_cached(row, client, project, force=False):
    key = (row["account"], row["username"], project)
    now = time.monotonic()
    if not force:
        with _CACHE_LOCK:
            hit = _META_CACHE.get(key)
            if hit and now - hit[0] < CACHE_TTL:
                return hit[1]

    with ThreadPoolExecutor(max_workers=5) as pool:
        f_proj = pool.submit(_call, client.list_projects)
        f_stat = pool.submit(_call, client.list_statuses, project, empty=[])
        f_prio = pool.submit(_call, client.list_priorities, project, empty=[])
        f_cat = pool.submit(_call, client.list_categories, project, empty=[])
        f_assg = pool.submit(_call, client.list_assignees, project, empty=[])
        data = {
            "project": project,
            "codebase_username": _short_name(row["username"]),
            "projects": f_proj.result(),
            "statuses": f_stat.result(),
            "priorities": f_prio.result(),
            "categories": f_cat.result(),
            "assignees": f_assg.result(),
        }

    with _CACHE_LOCK:
        _META_CACHE[key] = (time.monotonic(), data)
    return data


def get_settings(_body, _query, ctx):
    return 200, _public(store.get_codebase_settings(store.connect(), ctx["user"]["id"]))


def save_settings(body, _query, ctx):
    conn = store.connect()
    old = store.get_codebase_settings(conn, ctx["user"]["id"])
    account = normalize_account(str(body.get("account", "")))
    username = str(body.get("username", "")).strip()
    api_key = str(body.get("api_key", "")).strip() or (old["api_key"] if old else "")
    if not (account and username and api_key):
        raise CodebaseError("Enter the account, username and API key.")
    projects = _call(CodebaseClient(account, username, api_key).list_projects)  # also tests the key
    if not projects:
        raise CodebaseError("Connected, but this user has no projects.")
    wanted = normalize_project(str(body.get("project", "")))
    names = {p["permalink"] for p in projects}
    if wanted and wanted not in names:
        if not old or wanted != old["project"]:
            raise CodebaseError(f"No project '{wanted}'. Yours are: {', '.join(sorted(names))}")
        wanted = ""
    store.save_codebase_settings(conn, ctx["user"]["id"], account, username, api_key, wanted or projects[0]["permalink"])
    _clear_user_caches()
    return 200, {**_public(store.get_codebase_settings(conn, ctx["user"]["id"])), "projects": projects}


def meta(_body, query, ctx):
    row, client = _connection(ctx)
    project = _project(query.get("project", [""])[0], row["project"])
    force = query.get("refresh", [""])[0] == "1"
    return 200, _get_meta_cached(row, client, project, force=force)


def tickets(_body, query, ctx):
    row, client = _connection(ctx)
    project = _project(query.get("project", [""])[0], row["project"])
    me = _short_name(row["username"])
    scope = query.get("scope", ["mine"])[0]
    status = query.get("status", ["all"])[0]
    force = query.get("refresh", [""])[0] == "1"

    ckey = (row["account"], row["username"], project, scope, status)
    now = time.monotonic()
    if not force:
        with _CACHE_LOCK:
            hit = _TICKETS_CACHE.get(ckey)
            if hit and now - hit[0] < TICKETS_TTL:
                return 200, hit[1]

    terms = [f"status:{status}"] if status in ("open", "closed") else []
    if scope == "assigned_to_me":
        terms.append(f'assignee:"{me}"')
    elif scope.startswith("assignee:"):
        terms.append('assignee:"%s"' % scope.removeprefix("assignee:").replace('"', ""))

    found, more = [], False
    for page in range(1, MAX_PAGES + 1):
        batch = _call(client.list_tickets, project, query=" ".join(terms), page=page, empty=[])
        found += batch
        if len(batch) < 20:
            break
    else:
        more = True
    if scope == "reported_by_me":
        found = [t for t in found if t["reporter"].lower() == me.lower()]
    elif scope == "mine":
        found = [t for t in found if t["assignee"].lower() == me.lower() or t["reporter"].lower() == me.lower()]

    if found:
        m = _get_meta_cached(row, client, project)
        statuses = {s["id"]: s["name"] for s in m["statuses"]}
        priorities = {p["id"]: p["name"] for p in m["priorities"]}
        for t in found:
            t["status"] = statuses.get(t["status"], t["status"])
            t["priority"] = priorities.get(t["priority"], t["priority"])
    payload = {"project": project, "codebase_username": me, "tickets": found, "more": more}
    with _CACHE_LOCK:
        _TICKETS_CACHE[ckey] = (time.monotonic(), payload)
    return 200, payload


def create_ticket(body, _query, ctx):
    row, client = _connection(ctx)
    project = _project(str(body.get("project", "")), row["project"])
    summary = str(body.get("summary", "")).strip()
    if not summary:
        raise CodebaseError("Ticket summary is required.")
    ticket_type = str(body.get("ticket_type", "task")).strip().lower()
    if ticket_type not in ("bug", "enhancement", "feature", "task", "change_request"):
        ticket_type = "task"
    m = _get_meta_cached(row, client, project)
    me = _short_name(row["username"]).lower()
    my_user = next((u for u in m["assignees"] if u["username"].lower() == me), None)
    assignee_id = str(body.get("assignee_id") or "") or (my_user["id"] if my_user else None)
    priority_id = str(body.get("priority_id") or "") or (
        next((p["id"] for p in m["priorities"] if p["name"].lower() == "normal"), None)
        or (m["priorities"][0]["id"] if m["priorities"] else None)
    )
    status_id = str(body.get("status_id") or "") or (
        next((s["id"] for s in m["statuses"] if s["name"].lower() == "new"), None)
        or (m["statuses"][0]["id"] if m["statuses"] else None)
    )
    category_id = str(body.get("category_id") or "") or None
    description = str(body.get("description", "")).strip()
    tags = str(body.get("tags", "")).strip()
    created = _call(
        client.create_ticket,
        project,
        summary=summary,
        ticket_type=ticket_type,
        priority_id=priority_id,
        status_id=status_id,
        description=description,
        assignee_id=assignee_id,
        category_id=category_id,
        tags=tags,
    )
    _clear_user_caches()
    return 201, created


def log_time(body, _query, ctx):
    row, client = _connection(ctx)
    project = _project(str(body.get("project", "")), row["project"])
    summary = str(body.get("summary", "")).strip()
    minutes = body.get("minutes")
    if not summary:
        raise CodebaseError("Time log summary is required.")
    if not isinstance(minutes, int) or minutes <= 0:
        raise CodebaseError("Minutes must be a positive whole number.")
    session_date = str(body.get("session_date") or "").strip() or None
    res = _call(client.log_time, project, summary=summary, minutes=minutes, session_date=session_date)
    _clear_user_caches()
    return 201, res


def update_ticket(body, _query, ctx):
    row, client = _connection(ctx)
    project = _project(str(body.get("project", "")), row["project"])
    ids = {k: str(body.get(k) or "") for k in ("ticket_id", "status_id", "assignee_id", "priority_id", "category_id")}
    if not ids["ticket_id"].isdigit() or any(v and not v.isdigit() for v in ids.values()):
        raise CodebaseError("Invalid ticket, status, priority, category or assignee.")
    content = str(body.get("content") or "").strip()
    summary = str(body.get("summary") or "").strip() or None
    tags = str(body.get("tags") or "").strip() or None
    ticket_type = str(body.get("ticket_type") or "").strip().lower() or None
    private = bool(body.get("private", False))
    minutes = body.get("minutes")
    if minutes is not None and (not isinstance(minutes, int) or minutes < 0):
        raise CodebaseError("Minutes must be a whole number.")
    if not (content or minutes or summary or tags or ticket_type or any(ids[k] for k in ("status_id", "assignee_id", "priority_id", "category_id"))):
        raise CodebaseError("Nothing to change.")
    note = _call(
        client.update_ticket, project, ids["ticket_id"], content=content, minutes=minutes,
        status_id=ids["status_id"] or None, assignee_id=ids["assignee_id"] or None,
        priority_id=ids["priority_id"] or None, category_id=ids["category_id"] or None,
        ticket_type=ticket_type, summary=summary, tags=tags, private=private,
    )
    _clear_user_caches()
    return 200, {"note_id": note["note_id"], "ticket_id": int(ids["ticket_id"])}


def hours(_body, query, ctx):
    row, client = _connection(ctx)
    project = _project(query.get("project", [""])[0], row["project"])
    period = query.get("period", ["month"])[0]
    scope = query.get("scope", ["mine"])[0]
    force = query.get("refresh", [""])[0] == "1"
    if period not in PERIODS:
        raise CodebaseError("Unknown period.")

    ckey = (row["account"], row["username"], project, period, scope)
    now = time.monotonic()
    if not force:
        with _CACHE_LOCK:
            hit = _HOURS_CACHE.get(ckey)
            if hit and now - hit[0] < TICKETS_TTL:
                return 200, hit[1]
    none = {"project": project, "period": period, "scope": scope, "total_minutes": 0, "total_hours": 0, "session_count": 0, "sessions": [], "by_user": []}
    m = _get_meta_cached(row, client, project)
    me = _short_name(row["username"]).lower()

    target_username = None
    if scope in ("mine", "assigned_to_me", "reported_by_me"):
        target_username = me
    elif scope.startswith("assignee:"):
        target_username = scope.removeprefix("assignee:").strip().lower()

    target_uid = None
    if target_username:
        matched = next((u for u in m["assignees"] if u["username"].lower() == target_username), None)
        target_uid = str(matched["id"]).strip() if matched else None

    # Fetch without `?user=` (CodebaseHQ's /time_sessions/{period} ignores or fails on unknown query params)
    sessions = _call(client.get_time_sessions, project, period=period, empty=[])
    if target_username:
        if target_uid:
            sessions = [s for s in sessions if str(s.get("user_id") or "").strip() == target_uid]
        else:
            sessions = []

    if not sessions:
        with _CACHE_LOCK:
            _HOURS_CACHE[ckey] = (time.monotonic(), none)
        return 200, none
    users_by_id = {u["id"]: u for u in m["assignees"]}
    by_user: dict[str, dict] = {}
    total_minutes = 0
    for s in sessions:
        mins = s["minutes"]
        total_minutes += mins
        uid = s["user_id"] or "unknown"
        if uid not in by_user:
            u = users_by_id.get(uid, {})
            name = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip() or u.get("username") or uid
            by_user[uid] = {"user_id": uid, "name": name, "minutes": 0, "hours": 0.0, "sessions": 0}
        by_user[uid]["minutes"] += mins
        by_user[uid]["sessions"] += 1
    for entry in by_user.values():
        entry["hours"] = round(entry["minutes"] / 60.0, 2)
    payload = {
        "project": project,
        "period": period,
        "scope": scope,
        "total_minutes": total_minutes,
        "total_hours": round(total_minutes / 60.0, 2),
        "session_count": len(sessions),
        "sessions": sessions[:20],
        "by_user": sorted(by_user.values(), key=lambda x: x["minutes"], reverse=True),
    }
    with _CACHE_LOCK:
        _HOURS_CACHE[ckey] = (time.monotonic(), payload)
    return 200, payload


def list_conns(_body, _query, ctx):
    rows = store.list_connections(store.connect(), ctx["user"]["id"])
    return 200, {"connections": [{k: r[k] for k in r.keys()} for r in rows]}


def save_conn(body, _query, ctx):
    conn = store.connect()
    uid = ctx["user"]["id"]
    conn_id = body.get("id")
    if conn_id is not None and not isinstance(conn_id, int):
        raise CodebaseError("Invalid connection id.")

    name = str(body.get("name", "")).strip()
    provider = str(body.get("provider", "codebase")).strip().lower()
    if provider not in ("codebase", "gitlab", "github"):
        raise CodebaseError("Provider must be codebase, gitlab, or github.")
    account = str(body.get("account", "")).strip()
    username = str(body.get("username", "")).strip()
    api_key = str(body.get("api_key", "")).strip()
    project = str(body.get("project", "")).strip()
    is_default = bool(body.get("is_default", False))

    old = store.get_connection(conn, uid, conn_id=conn_id) if conn_id is not None else None
    effective_key = api_key or (old["api_key"] if old else "")

    projects = []
    if provider == "codebase":
        account = normalize_account(account)
        if not (account and username and effective_key):
            raise CodebaseError("Enter the CodebaseHQ account, username, and API key.")
        projects = _call(CodebaseClient(account, username, effective_key).list_projects)
        if not projects:
            raise CodebaseError("Connected, but this user has no projects.")
        wanted = normalize_project(project)
        names = {p["permalink"] for p in projects}
        if wanted and wanted not in names:
            raise CodebaseError(f"No project '{wanted}'. Yours are: {', '.join(sorted(names))}")
        project = wanted or projects[0]["permalink"]
        if not name:
            name = f"{account} ({project})"
    elif provider == "github":
        account = account or "https://github.com"
        if not effective_key:
            raise CodebaseError("Enter a GitHub Personal Access Token.")
        if not name:
            name = f"GitHub ({project or account})"
    else:
        account = account or "https://gitlab.com"
        if not effective_key:
            raise CodebaseError("Enter a GitLab Personal Access Token.")
        if not name:
            name = f"GitLab ({project or account})"

    saved_id = store.save_connection(
        conn, uid, name=name, provider=provider, account=account,
        username=username, api_key=effective_key, project=project,
        conn_id=conn_id, is_default=is_default,
    )
    _clear_user_caches()
    rows = store.list_connections(conn, uid)
    return 200, {
        "saved_id": saved_id,
        "connections": [{k: r[k] for k in r.keys()} for r in rows],
        "projects": projects,
    }


def set_default_conn(body, _query, ctx):
    cid = body.get("id")
    if not isinstance(cid, int):
        raise CodebaseError("Invalid connection id.")
    conn = store.connect()
    if not store.set_default_connection(conn, ctx["user"]["id"], cid):
        raise CodebaseError("Connection not found.")
    _clear_user_caches()
    rows = store.list_connections(conn, ctx["user"]["id"])
    return 200, {"connections": [{k: r[k] for k in r.keys()} for r in rows]}


def delete_conn(body, _query, ctx):
    cid = body.get("id")
    if not isinstance(cid, int):
        raise CodebaseError("Invalid connection id.")
    conn = store.connect()
    store.delete_connection(conn, ctx["user"]["id"], cid)
    _clear_user_caches()
    rows = store.list_connections(conn, ctx["user"]["id"])
    return 200, {"connections": [{k: r[k] for k in r.keys()} for r in rows]}


ROUTES = {
    ("GET", "/api/settings/codebase"): get_settings,
    ("POST", "/api/settings/codebase"): save_settings,
    ("GET", "/api/connections"): list_conns,
    ("POST", "/api/connections"): save_conn,
    ("POST", "/api/connections/default"): set_default_conn,
    ("POST", "/api/connections/delete"): delete_conn,
    ("GET", "/api/codebase/meta"): meta,
    ("GET", "/api/codebase/tickets"): tickets,
    ("POST", "/api/codebase/tickets/create"): create_ticket,
    ("POST", "/api/codebase/tickets/update"): update_ticket,
    ("GET", "/api/codebase/hours"): hours,
    ("POST", "/api/codebase/time/log"): log_time,
}
