"""CLI entrypoint: python -m git.codebase [--dry-run] (run from backend/)."""

import argparse
import os
import sys

import env  # noqa: F401  loads backend/.env
from db import store
from git.codebase.client import CodebaseClient
from git.codebase.sync import sync_approved


NEEDED = ("CODEBASE_ACCOUNT", "CODEBASE_USERNAME", "CODEBASE_API_KEY", "CODEBASE_PROJECT")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync approved tickets to CodebaseHQ.")
    parser.add_argument("--dry-run", action="store_true", help="Preview without creating tickets.")
    args = parser.parse_args()

    missing = [k for k in NEEDED if not os.environ.get(k)]
    if missing:
        sys.exit(f"Set {', '.join(missing)} in backend/.env first.")
    account = os.environ["CODEBASE_ACCOUNT"]
    username = os.environ["CODEBASE_USERNAME"]
    api_key = os.environ["CODEBASE_API_KEY"]
    project = os.environ["CODEBASE_PROJECT"]

    client = CodebaseClient(account=account, username=username, api_key=api_key)
    conn = store.connect()
    results = sync_approved(conn, client, project=project, dry_run=args.dry_run)

    if not results:
        print("No approved tickets to sync.")
        return
    for r in results:
        print(r)


if __name__ == "__main__":
    main()
