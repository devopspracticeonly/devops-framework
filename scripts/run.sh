#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
action="${1:?Provide an action}"
shift
target=scripts/framework.py
case "$action" in
  deploy|verify|rollback|build)
    target=scripts/college.py
    if [[ ${1:-} == --app ]]; then
      [[ ${2:-} == college ]] || { echo "Only college is supported" >&2; exit 2; }
      shift 2
    fi
    ;;
  precheck|refresh|history) ;;
  *) echo "Unsupported action: $action" >&2; exit 2 ;;
esac
if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; assert sys.version_info >= (3,9)' 2>/dev/null; then
  exec python3 "$target" "$action" "$@"
elif command -v python >/dev/null 2>&1 && python -c 'import sys; assert sys.version_info >= (3,9)' 2>/dev/null; then
  exec python "$target" "$action" "$@"
elif command -v py >/dev/null 2>&1; then
  exec py -3 "$target" "$action" "$@"
else
  echo 'Install native Python 3.9+' >&2; exit 1
fi
