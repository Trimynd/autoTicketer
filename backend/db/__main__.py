"""Review the queue.

  python -m db list [pending|approved|created|failed]
  python -m db approve all | ID [ID ...]
"""
import sys

import env  # noqa: F401  loads backend/.env (TICKETS_DB)
from db import store

args = sys.argv[1:]
conn = store.connect()

if args[:1] == ["list"]:
    for r in store.list_tickets(conn, args[1] if len(args) > 1 else None):
        extra = f" -> Codebase #{r['codebase_ticket_id']}" if r["codebase_ticket_id"] else ""
        extra += f"  ERROR: {r['error']}" if r["error"] else ""
        print(f"#{r['id']:<4} {r['status']:<8} [{r['type']}/{r['priority']}] {r['summary']}"
              f"{' @' + r['assignee'] if r['assignee'] else ''}{extra}")
elif args[:1] == ["approve"] and len(args) > 1:
    ids = None if args[1:] == ["all"] else [int(a) for a in args[1:]]
    print(f"Approved {store.approve(conn, ids)} ticket(s).")
else:
    sys.exit(__doc__)
