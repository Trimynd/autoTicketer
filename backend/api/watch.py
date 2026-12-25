"""Simple stdlib auto-reloader for the backend API: python -m api.watch."""

import os
import subprocess
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _snapshot() -> dict[str, float]:
    mtimes: dict[str, float] = {}
    for p in BACKEND_DIR.rglob("*.py"):
        if ".venv" in p.parts or "__pycache__" in p.parts:
            continue
        try:
            mtimes[str(p)] = p.stat().st_mtime
        except OSError:
            pass
    return mtimes


def main() -> None:
    last = _snapshot()
    proc = subprocess.Popen([sys.executable, "-m", "api", *sys.argv[1:]], cwd=str(BACKEND_DIR))
    try:
        while True:
            time.sleep(1.0)
            if proc.poll() is not None:
                # Wait for a file change before restarting if it crashed, or exit if clean
                if proc.returncode == 0:
                    break
                while _snapshot() == last:
                    time.sleep(1.0)
                last = _snapshot()
                print("[watch] Restarting backend API...")
                proc = subprocess.Popen([sys.executable, "-m", "api", *sys.argv[1:]], cwd=str(BACKEND_DIR))
                continue

            cur = _snapshot()
            if cur != last:
                last = cur
                print("[watch] Code changed — restarting backend API...")
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                proc = subprocess.Popen([sys.executable, "-m", "api", *sys.argv[1:]], cwd=str(BACKEND_DIR))
    except KeyboardInterrupt:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
