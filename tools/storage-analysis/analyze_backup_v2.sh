#!/usr/bin/env bash
# M17Link storage tools (Phase 18B): analyse one backup, read-only. Usage: ./analyze_backup_v2.sh q128.bin
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py="$(command -v python3 || command -v python || true)"
if [ -z "$py" ]; then echo "Python 3 is required (install it with your package manager)." >&2; exit 9; fi
export PYTHONIOENCODING=utf-8
if [ "$#" -lt 1 ]; then exec "$py" "$here/storage_tools.py" gui; fi
"$py" "$here/storage_tools.py" analyze "$1" "${@:2}"
[ -n "${M17_NO_OPEN:-}" ] || "$py" "$here/storage_tools.py" open
