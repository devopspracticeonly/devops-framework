#!/usr/bin/env bash
set -euo pipefail
# Native Windows Python receives the original container paths from subprocess.
cd "$(dirname "$0")/.."
if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; assert sys.version_info >= (3,9)' 2>/dev/null; then
  exec python3 scripts/framework.py "$@"
elif command -v python >/dev/null 2>&1 && python -c 'import sys; assert sys.version_info >= (3,9)' 2>/dev/null; then
  exec python scripts/framework.py "$@"
elif command -v py >/dev/null 2>&1; then
  exec py -3 scripts/framework.py "$@"
else
  echo "Install Python 3.9+ and add to PATH" >&2; exit 1
fi
