"""Turn a message into pending tickets in the SQLite queue.

  python -m ai "login page crashes on safari, urgent, give it to rahul"
  type notes.txt | python -m ai
"""
import sys

import env  # noqa: F401  loads backend/.env before anything reads os.environ
from ai.extract import extract_tickets
from db import store

text = " ".join(sys.argv[1:]) or sys.stdin.read()
if not text.strip():
    sys.exit(__doc__)

try:
    tickets = extract_tickets(text)
except (RuntimeError, ValueError) as e:
    sys.exit(f"AI step failed: {e}")

if not tickets:
    sys.exit("Nothing actionable found, no tickets added.")

ids = store.add_tickets(store.connect(), tickets, source_text=text)
for id_, t in zip(ids, tickets):
    print(f"#{id_} [{t['type']}/{t['priority']}] {t['summary']}{' @' + t['assignee'] if t['assignee'] else ''}")
print("Added as pending. Review: python -m db list   Approve: python -m db approve all")
