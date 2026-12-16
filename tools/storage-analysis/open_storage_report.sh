#!/usr/bin/env bash
# M17Link storage tools (Phase 18B): open the latest report.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py="$(command -v python3 || command -v python || true)"
if [ -z "$py" ]; then echo "Python 3 is required (install it with your package manager)." >&2; exit 9; fi
export PYTHONIOENCODING=utf-8
exec "$py" "$here/storage_tools.py" open "$@"
