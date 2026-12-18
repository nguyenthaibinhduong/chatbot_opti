#!/bin/sh
set -eu

if [ "$#" -eq 0 ]; then
  exec python main.py --sync
fi

if [ "$1" = "main.py" ]; then
  shift
  if [ "$#" -eq 0 ] && { [ -n "${GEMINI_API_KEY:-}" ] || [ -n "${API_KEY:-}" ]; }; then
    exec python main.py --sync
  fi
  exec python main.py "$@"
fi

exec "$@"
