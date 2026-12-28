#!/bin/bash
set -u
cd "$(dirname "$0")"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "[ERROR] Python environment not found. Run 'uv sync' in this folder first."
  read -r -p "Press Return to close this window..."
  exit 1
fi

".venv/bin/python" -m weread_quiz daily --route daily-coins
status=$?
echo
printf "Process exited with status %s.\n" "$status"
read -r -p "Press Return to close this window..."
exit "$status"
