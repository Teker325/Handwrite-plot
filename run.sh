#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY=""
for cand in "${HANDWRITE_PYTHON:-}" "$HERE/.venv/bin/python3" "$HERE/.venv/bin/python" "$(dirname "$HERE")/.venv/bin/python3" "$(dirname "$HERE")/.venv/bin/python"; do
  if [[ -n "$cand" && -x "$cand" ]]; then
    PY="$cand"
    break
  fi
done
if [[ -z "$PY" ]]; then
  if command -v python3 >/dev/null 2>&1; then
    PY="$(command -v python3)"
  elif command -v python >/dev/null 2>&1; then
    PY="$(command -v python)"
  else
    echo "Python 3.11+ not found. Install python3 or set HANDWRITE_PYTHON." >&2
    exit 1
  fi
fi

LIBS="$(dirname "$HERE")/.pylibs"
if [[ -d "$LIBS" ]]; then
  export PYTHONPATH="$LIBS${PYTHONPATH:+:$PYTHONPATH}"
fi
export PYTHONIOENCODING="utf-8"

cd "$HERE"
echo "Handwrite-plot: $PY"
exec "$PY" server.py "$@"
