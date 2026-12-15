#!/bin/zsh
# Start the planner server. HOST=0.0.0.0 lets your iPhone reach it on the same Wi-Fi (token-protected).
cd "$(dirname "$0")/.."
[ -d .venv ] || { /opt/homebrew/bin/python3.12 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }
exec .venv/bin/uvicorn app.server:app --host "${HOST:-0.0.0.0}" --port "${PORT:-8765}"
