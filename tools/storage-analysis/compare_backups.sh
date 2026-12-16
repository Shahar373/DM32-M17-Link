#!/usr/bin/env bash
# M17Link storage tools (Phase 18B): compare two reads, read-only.
# Usage: ./compare_backups.sh FOLDER   (FOLDER/read1/q128.bin and FOLDER/read2/q128.bin)
#        ./compare_backups.sh FIRST.bin SECOND.bin
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py="$(command -v python3 || command -v python || true)"
if [ -z "$py" ]; then echo "Python 3 is required (install it with your package manager)." >&2; exit 9; fi
export PYTHONIOENCODING=utf-8
if [ "$#" -lt 1 ]; then exec "$py" "$here/storage_tools.py" gui; fi
if [ "$#" -eq 1 ]; then "$py" "$here/storage_tools.py" compare --folder "$1"; else "$py" "$here/storage_tools.py" compare "$1" "$2"; fi
[ -n "${M17_NO_OPEN:-}" ] || "$py" "$here/storage_tools.py" open
