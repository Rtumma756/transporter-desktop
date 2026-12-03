#!/bin/bash
# Transporter Desktop — macOS launcher (double-click, or run from Terminal).
# Creates the app's own Python environment on first run, installs
# dependencies, then opens the web UI. Free, no account needed.
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  osascript -e 'display alert "Python 3.10 or newer is needed" message "Install it from https://www.python.org/downloads/ (or: brew install python) and run this file again."'
  exit 1
fi

if [ ! -d .venv ]; then
  echo "First run: creating the app environment (one time)…"
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
. .venv/bin/activate
python -m pip install --upgrade pip --quiet
pip install -r requirements.txt --quiet || {
  echo "Installing dependencies failed. Check the computer is online, then try again."
  exit 1
}

echo "Starting Transporter Desktop…"
python -m transporter
