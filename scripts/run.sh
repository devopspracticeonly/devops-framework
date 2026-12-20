#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
target=scripts/framework.py
# For the full-stack app, route the standard deployment command to its dedicated chart.
if [[ ${2:-} == --app && ( ${3:-} == taskboard || ${3:-} == secureboard ) ]]; then
  case "${1:-}" in
    deploy|verify|rollback|cleanup)
      action="$1"; app="$3"; shift 3
      target="scripts/$app.py"
      set -- "$action" "$@"
      ;;
  esac
fi
if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; assert sys.version_info >= (3,9)' 2>/dev/null; then
  exec python3 "$target" "$@"
elif command -v python >/dev/null 2>&1 && python -c 'import sys; assert sys.version_info >= (3,9)' 2>/dev/null; then
  exec python "$target" "$@"
elif command -v py >/dev/null 2>&1; then
  exec py -3 "$target" "$@"
else
  echo "Install native Python 3.9+" >&2; exit 1
fi
