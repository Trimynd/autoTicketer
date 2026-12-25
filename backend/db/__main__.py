"""Review the queue and manage logins.

  python -m db list [pending|approved|created|failed]
  python -m db approve all | ID [ID ...]
  python -m db users
  python -m db adduser NAME      asks for the password (never pass it on the command line)
  python -m db passwd NAME       new password, logs NAME out everywhere
"""
import getpass
import sqlite3
import sys

import env  # noqa: F401  loads backend/.env (TICKETS_DB)
from db import store

args = sys.argv[1:]
conn = store.connect()


def ask_password():
    first = getpass.getpass("Password (8+ characters): ")
    if len(first) < 8:
        sys.exit("Too short, nothing changed.")
    if getpass.getpass("Again: ") != first:
        sys.exit("They don't match, nothing changed.")
    return first


if args[:1] == ["list"]:
    for r in store.list_tickets(conn, args[1] if len(args) > 1 else None):
        extra = f" -> Codebase #{r['codebase_ticket_id']}" if r["codebase_ticket_id"] else ""
        extra += f"  ERROR: {r['error']}" if r["error"] else ""
        print(f"#{r['id']:<4} {r['status']:<8} [{r['type']}/{r['priority']}] {r['summary']}"
              f"{' @' + r['assignee'] if r['assignee'] else ''}{extra}")
elif args[:1] == ["approve"] and len(args) > 1:
    ids = None if args[1:] == ["all"] else [int(a) for a in args[1:]]
    print(f"Approved {store.approve(conn, ids)} ticket(s).")
elif args == ["users"]:
    for u in store.list_users(conn):
        print(f"{u['id']:<4} {u['username']}  (since {u['created_at']})")
elif args[:1] == ["adduser"] and len(args) == 2:
    try:
        store.add_user(conn, args[1], ask_password())
    except sqlite3.IntegrityError:
        sys.exit(f"{args[1]} already exists or is empty. To change a password: python -m db passwd {args[1]}")
    print(f"Added {args[1]}.")
elif args[:1] == ["passwd"] and len(args) == 2:
    if not store.set_password(conn, args[1], ask_password()):
        sys.exit(f"No user called {args[1]}.")
    print(f"Changed the password for {args[1]}.")
else:
    sys.exit(__doc__)
