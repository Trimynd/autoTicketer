"""CLI entrypoint (run from backend/):

  python -m git.codebase              send approved tickets to Codebase once
  python -m git.codebase --dry-run    show what would be sent
  python -m git.codebase --every 60   keep syncing every 60 s (python -m api already does this)
"""

import argparse
import sys
import time

import env  # noqa: F401  loads backend/.env
from db import store
from git.codebase.sync import SyncBusy, client_from_env, sync_approved, sync_forever


def report(result) -> None:
    if isinstance(result, Exception):
        print(f"{time.strftime('%H:%M:%S')} sync failed: {result}", file=sys.stderr)
    for r in result if isinstance(result, list) else []:
        print(f"{time.strftime('%H:%M:%S')} {r}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync approved tickets to CodebaseHQ.")
    parser.add_argument("--dry-run", action="store_true", help="Preview without creating tickets.")
    parser.add_argument("--every", type=float, metavar="SECONDS", help="Keep running, syncing this often.")
    args = parser.parse_args()

    try:
        client, project = client_from_env()
    except ValueError as e:
        sys.exit(str(e))
    if args.every:
        print(f"Syncing to Codebase every {args.every:g} s. Ctrl+C to stop.")
        try:
            sync_forever(args.every, report)
        except KeyboardInterrupt:
            pass
        return

    try:
        results = sync_approved(store.connect(), client, project=project, dry_run=args.dry_run)
    except SyncBusy as e:
        sys.exit(str(e))

    if not results:
        print("No approved tickets to sync.")
        return
    for r in results:
        print(r)


if __name__ == "__main__":
    main()
