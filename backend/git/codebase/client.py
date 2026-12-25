"""Full CodebaseHQ API v3 service client (Python 3 standard library only)."""

import base64
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Optional

from env import redact


def normalize_account(account: str) -> str:
    raw = account.strip()
    if "://" in raw:
        raw = urllib.parse.urlparse(raw).netloc or raw
    if "." in raw:
        raw = raw.split(".")[0]
    return raw.strip("/")


def normalize_project(project: str) -> str:
    raw = project.strip()
    if "://" in raw:
        parts = [p for p in urllib.parse.urlparse(raw).path.split("/") if p]
        if parts:
            raw = parts[0]
    return raw.strip("/")


def _escape_xml(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


class CodebaseClient:
    BASE_URL = "https://api3.codebasehq.com"

    def __init__(self, account: str, username: str, api_key: str):
        self.account = normalize_account(account)
        self.username = username.strip()
        self.api_key = api_key.strip()
        full_user = self.username if "/" in self.username else f"{self.account}/{self.username}"
        token = base64.b64encode(f"{full_user}:{self.api_key}".encode()).decode()
        self._auth_header = f"Basic {token}"

    def _request(self, method: str, path: str, xml_body: Optional[str] = None) -> ET.Element:
        url = f"{self.BASE_URL}{path}"
        headers = {
            "Authorization": self._auth_header,
            "Accept": "application/xml",
            "Content-Type": "application/xml",
        }
        data = xml_body.encode("utf-8") if xml_body else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return ET.fromstring(raw) if raw.strip() else ET.Element("empty")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(redact(f"Codebase API {method} {path} failed ({e.code}): {body}")) from e

    @staticmethod
    def _text(el: ET.Element, tag: str, default: str = "") -> str:
        node = el.find(tag)
        return node.text.strip() if node is not None and node.text else default

    @classmethod
    def _parse_ticket(cls, t: ET.Element) -> dict:
        status_el = t.find("status")
        priority_el = t.find("priority")
        cat_el = t.find("category")
        tid = cls._text(t, "ticket-id") or cls._text(t, "id")
        return {
            "id": int(tid) if tid.isdigit() else tid,
            "summary": cls._text(t, "summary"),
            "ticket_type": cls._text(t, "ticket-type"),
            "status": cls._text(status_el, "name") if status_el is not None else cls._text(t, "status-id"),
            "priority": cls._text(priority_el, "name") if priority_el is not None else cls._text(t, "priority-id"),
            "category": cls._text(cat_el, "name") if cat_el is not None else "",
            "assignee": cls._text(t, "assignee"),
            "reporter": cls._text(t, "reporter"),
            "updated_at": cls._text(t, "updated-at"),
            "created_at": cls._text(t, "created-at"),
        }

    # --- Projects & Metadata ---
    def list_projects(self) -> list[dict]:
        root = self._request("GET", "/projects")
        return [
            {
                "name": self._text(p, "name"),
                "permalink": self._text(p, "permalink"),
                "status": self._text(p, "status"),
            }
            for p in root.findall("project")
        ]

    def list_statuses(self, project: str) -> list[dict]:
        proj = normalize_project(project)
        root = self._request("GET", f"/{proj}/tickets/statuses")
        return [
            {
                "id": self._text(s, "id"),
                "name": self._text(s, "name"),
                "treat_as_closed": self._text(s, "treat-as-closed") == "true",
            }
            for s in root.findall("ticketing-status")
        ]

    def list_priorities(self, project: str) -> list[dict]:
        proj = normalize_project(project)
        root = self._request("GET", f"/{proj}/tickets/priorities")
        return [
            {"id": self._text(p, "id"), "name": self._text(p, "name")}
            for p in root.findall("ticketing-priority")
        ]

    def list_categories(self, project: str) -> list[dict]:
        proj = normalize_project(project)
        root = self._request("GET", f"/{proj}/tickets/categories")
        return [
            {"id": self._text(c, "id"), "name": self._text(c, "name")}
            for c in root.findall("ticketing-category")
        ]

    def list_assignees(self, project: str) -> list[dict]:
        proj = normalize_project(project)
        root = self._request("GET", f"/{proj}/assignments")
        return [
            {
                "id": self._text(u, "id"),
                "username": self._text(u, "username"),
                "first_name": self._text(u, "first-name"),
                "last_name": self._text(u, "last-name"),
                "email": self._text(u, "email-address"),
            }
            for u in root.findall("user")
        ]

    # --- Tickets ---
    def list_tickets(self, project: str, query: str = "", page: int = 1) -> list[dict]:
        proj = normalize_project(project)
        params = {}
        if query:
            params["query"] = query
        if page > 1:
            params["page"] = str(page)
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        root = self._request("GET", f"/{proj}/tickets{qs}")
        return [self._parse_ticket(t) for t in root.findall("ticket")]

    def get_ticket_notes(self, project: str, ticket_id: int | str) -> list[dict]:
        proj = normalize_project(project)
        root = self._request("GET", f"/{proj}/tickets/{ticket_id}/notes")
        return [
            {
                "id": self._text(n, "id"),
                "content": self._text(n, "content"),
                "user_id": self._text(n, "user-id"),
                "time_added": self._text(n, "time-added"),
                "created_at": self._text(n, "created-at"),
            }
            for n in root.findall("ticket-note")
        ]

    def create_ticket(
        self,
        project: str,
        summary: str,
        ticket_type: str = "task",
        priority_id: Optional[str] = None,
        status_id: Optional[str] = None,
        description: str = "",
        assignee_id: Optional[str] = None,
        category_id: Optional[str] = None,
        tags: str = "",
    ) -> dict:
        proj = normalize_project(project)
        parts = [
            f"<summary>{_escape_xml(summary)}</summary>",
            f"<ticket-type>{_escape_xml(ticket_type)}</ticket-type>",
        ]
        if priority_id:
            parts.append(f"<priority-id>{_escape_xml(str(priority_id))}</priority-id>")
        if status_id:
            parts.append(f"<status-id>{_escape_xml(str(status_id))}</status-id>")
        if assignee_id:
            parts.append(f"<assignee-id>{_escape_xml(str(assignee_id))}</assignee-id>")
        if category_id:
            parts.append(f"<category-id>{_escape_xml(str(category_id))}</category-id>")
        if tags:
            parts.append(f"<tags>{_escape_xml(tags)}</tags>")
        if description:
            parts.append(f"<description>{_escape_xml(description)}</description>")

        t = self._request("POST", f"/{proj}/tickets", f"<ticket>{''.join(parts)}</ticket>")
        return self._parse_ticket(t)

    def update_ticket(
        self,
        project: str,
        ticket_id: int | str,
        content: str = "",
        status_id: Optional[str] = None,
        priority_id: Optional[str] = None,
        category_id: Optional[str] = None,
        ticket_type: Optional[str] = None,
        assignee_id: Optional[str] = None,
        summary: Optional[str] = None,
        tags: Optional[str] = None,
        minutes: Optional[int] = None,
        private: bool = False,
    ) -> dict:
        """Update, reopen, or close a ticket by posting a ticket note."""
        proj = normalize_project(project)
        changes = []
        if status_id:
            changes.append(f"<status-id>{_escape_xml(str(status_id))}</status-id>")
        if priority_id:
            changes.append(f"<priority-id>{_escape_xml(str(priority_id))}</priority-id>")
        if category_id:
            changes.append(f"<category-id>{_escape_xml(str(category_id))}</category-id>")
        if ticket_type:
            changes.append(f"<ticket-type>{_escape_xml(str(ticket_type))}</ticket-type>")
        if assignee_id:
            changes.append(f"<assignee-id>{_escape_xml(str(assignee_id))}</assignee-id>")
        if summary:
            changes.append(f"<summary>{_escape_xml(summary)}</summary>")
        if tags:
            changes.append(f"<tags>{_escape_xml(tags)}</tags>")
        changes_xml = f"<changes>{''.join(changes)}</changes>" if changes else ""
        time_xml = f"<time-added>{int(minutes)}</time-added>" if minutes else ""
        priv_xml = "<private type=\"boolean\">true</private>" if private else ""
        body = (
            "<ticket-note>"
            f"<content>{_escape_xml(content)}</content>"
            f"{time_xml}"
            f"{priv_xml}"
            f"{changes_xml}"
            "</ticket-note>"
        )
        note = self._request("POST", f"/{proj}/tickets/{ticket_id}/notes", body)
        return {
            "note_id": self._text(note, "id"),
            "ticket_id": ticket_id,
            "content": self._text(note, "content"),
            "time_added": self._text(note, "time-added"),
        }

    # --- Time Tracking & Working Hours ---
    def get_time_sessions(
        self,
        project: str,
        period: str = "month",
        user_id: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> list[dict]:
        """period: 'all', 'day', 'week', or 'month'."""
        proj = normalize_project(project)
        suffix = "" if period == "all" else f"/{period}"
        params = {}
        if user_id:
            params["user"] = user_id
        if date_from:
            params["from"] = date_from
        if date_to:
            params["to"] = date_to
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""

        root = self._request("GET", f"/{proj}/time_sessions{suffix}{qs}")
        sessions = []
        for s in root.findall("time-session"):
            mins_str = self._text(s, "minutes", "0")
            sessions.append({
                "id": self._text(s, "id"),
                "summary": self._text(s, "summary"),
                "minutes": int(mins_str) if mins_str.isdigit() else 0,
                "session_date": self._text(s, "session-date"),
                "user_id": self._text(s, "user-id"),
            })
        return sessions

    def get_working_hours(
        self,
        project: str,
        period: str = "month",
        user_id: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> dict:
        """Aggregate working hours overall and per user."""
        sessions = self.get_time_sessions(project, period=period, user_id=user_id, date_from=date_from, date_to=date_to)
        users_by_id = {u["id"]: u for u in self.list_assignees(project)}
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
        return {
            "project": normalize_project(project),
            "period": period,
            "total_minutes": total_minutes,
            "total_hours": round(total_minutes / 60.0, 2),
            "session_count": len(sessions),
            "by_user": sorted(by_user.values(), key=lambda x: x["minutes"], reverse=True),
        }

    def log_time(self, project: str, summary: str, minutes: int, session_date: Optional[str] = None) -> dict:
        proj = normalize_project(project)
        date_xml = f"<session-date>{_escape_xml(session_date)}</session-date>" if session_date else ""
        body = (
            "<time-session>"
            f"<summary>{_escape_xml(summary)}</summary>"
            f"<minutes>{int(minutes)}</minutes>"
            f"{date_xml}"
            "</time-session>"
        )
        s = self._request("POST", f"/{proj}/time_sessions", body)
        return {
            "id": self._text(s, "id"),
            "summary": self._text(s, "summary"),
            "minutes": int(self._text(s, "minutes", "0") or 0),
            "session_date": self._text(s, "session-date"),
        }

    def delete_time_session(self, project: str, session_id: str) -> bool:
        proj = normalize_project(project)
        self._request("DELETE", f"/{proj}/time_sessions/{session_id}")
        return True
