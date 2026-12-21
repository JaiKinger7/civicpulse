#!/usr/bin/env bash
# Mac / Linux launcher:  bash run.sh
set -e
cd "$(dirname "$0")"
PY=python3
command -v "$PY" >/dev/null 2>&1 || PY=python
if [ ! -x venv/bin/python ]; then
  echo "Creating virtual environment (first run only)..."
  "$PY" -m venv venv
fi
venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
echo "CivicPulse running at http://127.0.0.1:8000  (Ctrl+C to stop)"
cd backend
exec ../venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
