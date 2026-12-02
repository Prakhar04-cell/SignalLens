#!/usr/bin/env bash
set -euo pipefail

# Bootstrap SignalLens on an AWS EC2 Ubuntu / Debian / Amazon Linux server.
echo "[1/4] Checking Python 3..."
if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -y
  sudo apt-get install -y python3 python3-venv python3-pip
elif command -v dnf >/dev/null 2>&1; then
  sudo dnf install -y python3 python3-pip
fi

echo "[2/4] Creating virtual environment..."
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "[3/4] Running dataset evaluation check..."
.venv/bin/python evaluate.py --min-accuracy 0.85

echo "[4/4] Starting SignalLens on 0.0.0.0:8000..."
echo "Tip: Allow inbound TCP 8000 in your EC2 Security Group (or reverse-proxy with Nginx on 80/443)."
exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
