#!/usr/bin/env bash
# M17Link offline backup analyzer (Phase 18A), Linux/macOS launcher. Read-only; nothing is uploaded.
# Usage: ./analyze_backup.sh BACKUP.bin [OTHER.bin] [--out FOLDER]
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py="$(command -v python3 || command -v python || true)"
if [ -z "$py" ]; then echo "Python 3 is required (https://www.python.org/)." >&2; exit 1; fi
if [ "$#" -lt 1 ]; then "$py" "$here/analyze_backup.py" --help; exit 2; fi
export PYTHONIOENCODING=utf-8
exec "$py" "$here/analyze_backup.py" "$@"
