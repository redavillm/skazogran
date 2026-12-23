#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
command -v python3 >/dev/null 2>&1 || { echo "Python 3.11+ is required."; exit 1; }
command -v node >/dev/null 2>&1 || { echo "Node.js 20+ is required."; exit 1; }
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
[ -d frontend/node_modules ] || npm --prefix frontend install
npm --prefix frontend run build
(sleep 2 && python -m webbrowser http://127.0.0.1:8000 >/dev/null 2>&1) &
exec python -m uvicorn backend.skazogran.main:app --host 127.0.0.1 --port 8000

