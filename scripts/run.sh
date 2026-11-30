#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi
. .venv/bin/activate
python -m pip install -e .
playwright install chromium
if [[ ! -f .env ]]; then
  echo "Missing .env. Copy .env.example to .env and set DASHBOARD_TOKEN." >&2
  exit 1
fi
set -a
. ./.env
set +a
exec uvicorn app.main:app --host "${CONTROL_LAB_HOST:-127.0.0.1}" --port "${CONTROL_LAB_PORT:-8000}"
