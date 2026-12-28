#!/bin/bash
set -u
cd "$(dirname "$0")"

if [[ ! -f ".env" ]]; then
  if [[ ! -f ".env.example" ]]; then
    echo "[ERROR] .env.example is missing."
    exit 1
  fi
  cp ".env.example" ".env" || exit 1
  echo "Created .env from .env.example."
else
  echo ".env already exists; keeping the current configuration."
fi

open -t ".env"
