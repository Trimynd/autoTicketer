"""Messy text -> clean ticket dicts, using a model on the Gemini API.

Instructions go in the prompt and the reply is checked here before it reaches db/,
so any GEMINI_MODEL works, including Gemma (no system instruction, no JSON mode).
"""
import json
import os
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
- priority: {priorities}

Reply with only a JSON array, no other text. Use [] if nothing is actionable.
[{{"summary": "...", "description": "...", "type": "...", "priority": "...", "assignee": "..."}}]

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


def build_prompt(text):
    return load_rules() + "\n\n" + FORMAT.format(
        types=", ".join(TYPES), priorities=", ".join(PRIORITIES), text=text)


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
        })
    return tickets


def extract_tickets(text, ask=ask_model):
    prompt = build_prompt(text)
    return parse_tickets(ask(prompt))
