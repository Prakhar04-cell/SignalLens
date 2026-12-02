#!/usr/bin/env bash
set -euo pipefail

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

.venv/bin/pip install -r requirements.txt
.venv/bin/python evaluate.py
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
