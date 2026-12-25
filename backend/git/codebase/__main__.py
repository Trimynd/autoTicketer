"""CLI entrypoint: python -m git.codebase [--dry-run] (run from backend/)."""

import argparse
import os
from pathlib import Path

from db import store
from git.codebase.client import CodebaseClient
from git.codebase.sync import sync_approved


def _load_dotenv() -> None:
    for candidate in (Path(".env"), Path("../.env"), Path("../temp/.env")):
        if not candidate.exists():
            continue
        for line in candidate.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync approved tickets to CodebaseHQ.")
    parser.add_argument("--dry-run", action="store_true", help="Preview without creating tickets.")
    args = parser.parse_args()

    _load_dotenv()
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
