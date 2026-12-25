"""Messy text -> clean ticket dicts, using Gemma through the Gemini API.

Gemma on the Gemini API takes no system instruction and no JSON mode, so the
instructions go in the prompt and the reply is checked here before it reaches db/.
"""
import json
import os
import time
import urllib.error
import urllib.request

from db.store import PRIORITIES, TYPES

MODEL = os.environ.get("GEMINI_MODEL", "gemma-4-26b-a4b-it")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PROMPT = """You turn messages from a software team into tickets for an issue tracker.

Rules:
- One ticket per separate problem or request. If nothing is actionable, return [].
- summary: a short, specific title under 80 characters, like "Login fails on Safari after submit".
- description: what is wrong or wanted, keeping every detail from the message (steps, errors, pages, versions). Do not invent details.
- type: one of {types}. bug = something broken, enhancement = new or changed behaviour, task = chore.
- priority: one of {priorities}. Use normal unless the message says how urgent it is.
- assignee: the person's name only if the message assigns someone, otherwise "".

Reply with only a JSON array, no other text:
[{{"summary": "...", "description": "...", "type": "...", "priority": "...", "assignee": "..."}}]

Message:
<message>
{text}
</message>"""


def ask_model(prompt):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Set GEMINI_API_KEY first.")
    req = urllib.request.Request(
        URL.format(model=MODEL),
        data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    for attempt in range(4):  # Gemini often answers 503/429 for a few seconds under load
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.load(resp)
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < 3:
                time.sleep(2 ** (attempt + 1))  # 2s, 4s, 8s
                continue
            raise RuntimeError(f"Gemini API {e.code}: {e.read().decode(errors='replace')[:300]}") from e
    try:
        parts = body["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))  # skip Gemma 4's reasoning
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"Gemini returned no text: {json.dumps(body)[:300]}") from e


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
        })
    return tickets


def extract_tickets(text, ask=ask_model):
    prompt = PROMPT.format(types=", ".join(TYPES), priorities=", ".join(PRIORITIES), text=text)
    return parse_tickets(ask(prompt))
