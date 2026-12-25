#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
trap 'kill 0' EXIT

echo "Starting backend API (auto-reload) on http://127.0.0.1:8000 ..."
PY_BIN="python3"
if [ -x "$ROOT_DIR/backend/.venv/bin/python" ]; then
  PY_BIN="$ROOT_DIR/backend/.venv/bin/python"
fi
(cd "$ROOT_DIR/backend" && "$PY_BIN" -m api.watch) &

if [ ! -d "$ROOT_DIR/frontend/node_modules" ]; then
  echo "Installing frontend dependencies..."
  (cd "$ROOT_DIR/frontend" && npm install)
fi

echo "Starting frontend on http://localhost:5173 ..."
(cd "$ROOT_DIR/frontend" && npm run dev) &

wait
