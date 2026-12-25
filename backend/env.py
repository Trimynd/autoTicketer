"""Loads backend/.env into os.environ on import. Variables already set in the shell win.

Import it first in every entry point, before anything reads os.environ:
    import env  # noqa: F401
"""
import json
import os
import re
from pathlib import Path

SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASS", re.I)


def load(path=Path(__file__).with_name(".env")):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip().removeprefix("export ")
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))



def redact(text):
    """`text` with every secret in the environment (any *KEY*, *TOKEN*, *SECRET*, *PASS* variable) replaced by
    [hidden]. Run anything that leaves the backend (replies, tool results, error messages) through it."""
    for name, value in os.environ.items():
        if len(value) >= 8 and SECRET_NAME.search(name):
            for form in {value, json.dumps(value)[1:-1]}:  # raw, and as it appears inside JSON
                text = text.replace(form, "[hidden]")
    return text


load()
