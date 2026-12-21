#!/usr/bin/env bash
# Mac / Linux test runner:  bash test.sh
set -e
cd "$(dirname "$0")"
PY=python3
command -v "$PY" >/dev/null 2>&1 || PY=python
[ -x venv/bin/python ] || "$PY" -m venv venv
venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
cd backend
../venv/bin/python -m pytest -v
