"""Loads backend/.env into os.environ on import. Variables already set in the shell win.

Import it first in every entry point, before anything reads os.environ:
    import env  # noqa: F401
"""
import os
from pathlib import Path


def load(path=Path(__file__).with_name(".env")):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip().removeprefix("export ")
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load()
