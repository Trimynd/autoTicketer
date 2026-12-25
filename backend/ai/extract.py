"""Messy text -> clean ticket dicts, using a model on the Gemini API.

Instructions go in the prompt and the reply is checked here before it reaches db/,
so any GEMINI_MODEL works, including Gemma (no system instruction, no JSON mode).
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from db.store import PRIORITIES, TYPES
from env import redact

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")
# minimal = fastest (~1s Flash Lite, ~4s Gemma 4). Empty = model's default.
THINKING = os.environ.get("GEMINI_THINKING", "minimal")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

INTENT_DIR = Path(__file__).with_name("intent")

# The rules live in intent/*.md so they can be edited without touching code.
# The output format stays here because parse_tickets() depends on it.
FORMAT = """Allowed values:
- type: {types}
- priority: {priorities}{context_block}

Reply with only a JSON array, no other text. Use [] if nothing is actionable.
[{{"summary": "...", "description": "...", "type": "...", "priority": "...", "assignee": "...", "category": "...", "tags": "..."}}]

Message:
<message>
{text}
</message>"""


def load_rules():
    """Every .md file in intent/, in name order, joined together."""
    files = sorted(INTENT_DIR.glob("*.md"))
    if not files:
        raise RuntimeError(f"No rules found: add a .md file to {INTENT_DIR}")
    return "\n\n".join(f.read_text(encoding="utf-8").strip() for f in files)


def _format_context(project_context=None):
    if not project_context:
        return ""
    lines = []
    if project_context.get("default_assignee"):
        lines.append(f"- default_assignee (use this if NO person is mentioned in the message): {project_context['default_assignee']}")
    if project_context.get("assignees"):
        names = [
            f"{(u.get('first_name', '') + ' ' + u.get('last_name', '')).strip() or u['username']} (@{u['username']})"
            for u in project_context["assignees"]
        ]
        lines.append("- project assignees (use exact @username): " + ", ".join(names))
    if project_context.get("categories"):
        cats = [c["name"] for c in project_context["categories"] if c.get("name")]
        if cats:
            lines.append("- project categories: " + ", ".join(cats))
    return ("\n" + "\n".join(lines)) if lines else ""


def build_prompt(text, project_context=None):
    return load_rules() + "\n\n" + FORMAT.format(
        types=", ".join(TYPES),
        priorities=", ".join(PRIORITIES),
        context_block=_format_context(project_context),
        text=text,
    )


def ask_model(prompt):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Set GEMINI_API_KEY first.")
    payload = {"contents": [{"parts": [{"text": prompt}]}]}
    if THINKING:
        payload["generationConfig"] = {"thinkingConfig": {"thinkingLevel": THINKING}}
    req = urllib.request.Request(
        URL.format(model=MODEL),
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    for attempt in range(4):  # Gemini often answers 503/429, or stalls, for a few seconds under load
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.load(resp)
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < 3:
                time.sleep(2 ** (attempt + 1))  # 2s, 4s, 8s
                continue
            raise RuntimeError(redact(f"Gemini API {e.code}: {e.read().decode(errors='replace')[:300]}")) from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:  # network trouble, no HTTP answer
            if attempt < 3:
                time.sleep(2 ** (attempt + 1))
                continue
            raise RuntimeError(f"Couldn't reach Gemini ({getattr(e, 'reason', e)}). Check the connection and try again.") from e
    try:
        parts = body["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))  # skip reasoning parts
    except (KeyError, IndexError) as e:
        raise RuntimeError(redact(f"Gemini returned no text: {json.dumps(body)[:300]}")) from e


def parse_tickets(reply):
    """Pull the JSON array out of the reply and keep only well-formed tickets.

    Small models wrap JSON in ``` fences or add chatter, and sometimes invent
    values, so anything outside the allowed lists falls back to a safe default.
    """
    decoder, items, saw_empty = json.JSONDecoder(), None, False
    for i, ch in enumerate(reply):  # first '[' that decodes to a list of objects
        if ch != "[":
            continue
        try:
            value, _ = decoder.raw_decode(reply, i)
        except json.JSONDecodeError:
            continue
        if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
            items = value
            break
        saw_empty = saw_empty or value == []
    if items is None:
        if saw_empty:
            return []  # model said nothing is actionable
        raise ValueError(f"No JSON array in model reply: {reply[:300]}")
    tickets = []
    for t in items:
        summary = str(t.get("summary", "")).strip() if isinstance(t, dict) else ""
        if not summary:
            continue
        kind = str(t.get("type", "")).strip().lower()
        priority = str(t.get("priority", "")).strip().lower()
        tickets.append({
            "summary": summary[:200],
            "description": str(t.get("description", "")).strip(),
            "type": kind if kind in TYPES else "task",
            "priority": priority if priority in PRIORITIES else "normal",
            "assignee": str(t.get("assignee") or "").strip(),
            "category": str(t.get("category") or "").strip(),
            "tags": str(t.get("tags") or "").strip(),
        })
    return tickets


def extract_tickets(text, ask=ask_model, project_context=None):
    prompt = build_prompt(text, project_context=project_context)
    tickets = parse_tickets(ask(prompt))
    default_assignee = (project_context or {}).get("default_assignee", "")
    if default_assignee:
        for t in tickets:
            if not t.get("assignee"):
                t["assignee"] = default_assignee
    return tickets


_STOP_ASSIGNEES = {
    "the", "a", "an", "to", "fix", "this", "that", "it", "me", "us", "ticket", "tickets", "bug", "issue", "task",
}


def _extract_assignee(chunk: str) -> tuple[str, str]:
    """Pull an assignee name from common phrasings and return (assignee, cleaned_text)."""
    patterns = [
        r"@([A-Za-z][A-Za-z0-9._-]{1,30})",
        r"\b(?:assign(?:ed)?(?:\s+to)?|for(?:\s+the)?(?:\s+ass+ign(?:ee|e))?|give)\s+([A-Za-z][A-Za-z0-9._-]{1,30})(?=\s+to\b|\s*[:,]|\s*$)",
    ]
    for pat in patterns:
        m = re.search(pat, chunk, flags=re.IGNORECASE)
        if m:
            cand = m.group(1).strip()
            if cand.lower() not in _STOP_ASSIGNEES:
                cleaned = (chunk[:m.start()] + " " + chunk[m.end():]).strip()
                return cand, cleaned
    return "", chunk


def _infer_type(text: str) -> str:
    low = text.lower()
    if re.search(r"\b(bug|fix|crash|crashes|broken|error|fail|fails|failing|issue|security|vuln|leak|stuck)\b", low):
        return "bug"
    if re.search(r"\b(add|feature|enhance|enhancement|improve|export|support|redesign|upgrade|dark mode)\b", low):
        return "enhancement"
    return "task"


def _infer_priority(text: str) -> str:
    low = text.lower()
    if re.search(r"\b(critical|urgent|p0|outage|prod(?:uction)?\s+down|blocker)\b", low):
        return "critical"
    if re.search(r"\b(high|security|asap|important|vulnerability|p1)\b", low):
        return "high"
    if re.search(r"\b(low|minor|later|nice to have|p3)\b", low):
        return "low"
    return "normal"


def _clean_summary(text: str) -> str:
    s = re.sub(r"\s+", " ", text).strip(" -:;,.!?")
    s = re.sub(
        r"^(?:please\s+)?(?:create|make|write|open|file|add)\s+(?:a\s+|the\s+)?ticket\s*(?:for\s+|to\s+)?",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"^(?:to|for)\s+", "", s, flags=re.IGNORECASE).strip(" -:;,.!?")
    if not s:
        s = re.sub(r"\s+", " ", text).strip()
    if s:
        s = s[0].upper() + s[1:]
    return s[:80]


def _infer_tags(text: str, ticket_type: str) -> str:
    low = text.lower()
    tags = []
    keywords = [
        ("security", r"\b(security|vuln|auth|xss|csrf|sql\s*injection|token)\b"),
        ("backend", r"\b(api|server|backend|db|database|sqlite|python|endpoint)\b"),
        ("frontend", r"\b(ui|frontend|react|css|modal|button|page|browser|safari|chrome)\b"),
        ("devops", r"\b(docker|deploy|ci|cd|script|start\.bat|start\.sh|repo|git)\b"),
    ]
    for tag, pat in keywords:
        if re.search(pat, low) and tag not in tags:
            tags.append(tag)
    # Also pick up short repo/module names like "vscl" or "server-usage"
    for tok in re.findall(r"\b([a-z][a-z0-9_-]{2,18})\b", low):
        if tok in {"vscl", "codebase", "gitlab", "mcp", "server-usage"} and tok not in tags:
            tags.insert(0, tok)
    if not tags:
        tags.append(ticket_type)
    return ", ".join(tags[:3])


def _match_category(text: str, categories: list[dict]) -> str:
    if not categories:
        return ""
    low = text.lower()
    for c in categories:
        name = (c.get("name") or "").strip()
        if name and name.lower() in low:
            return name
    for c in categories:
        name = (c.get("name") or "").strip()
        if name.lower() in {"general", "development", "engineering", "default"}:
            return name
    return (categories[0].get("name") or "").strip()


def _resolve_assignee_name(raw: str, assignees: list[dict], default_assignee: str) -> str:
    q = (raw or "").strip().lower()
    if not q:
        return default_assignee
    for u in assignees:
        full = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip().lower()
        if q in {
            (u.get("username") or "").lower(),
            (u.get("first_name") or "").lower(),
            (u.get("last_name") or "").lower(),
            full,
        }:
            return u.get("username") or raw.strip()
    for u in assignees:
        full = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip().lower()
        if q in (u.get("username") or "").lower() or q in full:
            return u.get("username") or raw.strip()
    return raw.strip()


def local_draft_tickets(text: str, project_context=None) -> list[dict]:
    """Deterministic zero-key fallback drafter when no Gemini API key or sampling MCP is available."""
    raw = (text or "").strip()
    if not raw:
        return []
    ctx = project_context or {}
    assignees = ctx.get("assignees") or []
    categories = ctx.get("categories") or []
    default_assignee = (ctx.get("default_assignee") or "").strip()

    # Split on blank lines or explicit "Also," / numbered item boundaries
    parts = [p.strip() for p in re.split(r"\n\s*\n+|(?<=[.!?])\s+(?=also\b)", raw, flags=re.IGNORECASE) if p.strip()]
    if len(parts) == 1 and "\n" in raw:
        lines = [ln.strip(" -*•\t") for ln in raw.splitlines() if ln.strip()]
        if len(lines) > 1 and all(len(ln) >= 12 for ln in lines):
            parts = lines

    tickets = []
    for chunk in parts:
        raw_assignee, cleaned = _extract_assignee(chunk)
        assignee = _resolve_assignee_name(raw_assignee, assignees, default_assignee)
        summary = _clean_summary(cleaned or chunk)
        if not summary:
            continue
        t_type = _infer_type(chunk)
        priority = _infer_priority(chunk)
        tags = _infer_tags(chunk, t_type)
        category = _match_category(chunk, categories)

        bullets = [f"- Objective: {summary}"]
        desc_lines = [ln.strip(" -*•\t") for ln in chunk.splitlines() if ln.strip()]
        if desc_lines:
            bullets.append(f"- Context: {' '.join(desc_lines)}")
        if t_type == "bug":
            bullets.append("- Expected: Identify root cause, apply fix, and verify the issue no longer reproduces")
        elif t_type == "enhancement":
            bullets.append("- Done when: Implemented, tested, and verified against the requested behavior")
        else:
            bullets.append("- Done when: Task completed and verified")

        tickets.append({
            "summary": summary,
            "description": "\n".join(bullets),
            "type": t_type,
            "priority": priority,
            "assignee": assignee,
            "category": category,
            "tags": tags,
        })
    return tickets
