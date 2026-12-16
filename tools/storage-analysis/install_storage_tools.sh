#!/usr/bin/env bash
# M17Link storage tools (Phase 18B): checks what the tools need. Installs nothing; contacts no radio.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py="$(command -v python3 || command -v python || true)"
if [ -z "$py" ]; then echo "Python 3 is required (install it with your package manager)." >&2; exit 9; fi
export PYTHONIOENCODING=utf-8
"$py" -c "import sys; assert sys.version_info >= (3, 8); print(\"[x] Python\", sys.version.split()[0])"
"$py" -c "import tkinter" 2>/dev/null && echo "[x] tkinter" || echo "[ ] tkinter missing (optional: the window will not open)"
command -v cc >/dev/null || command -v gcc >/dev/null && echo "[x] C compiler" || echo "[ ] no C compiler (optional: messenger demo)"
exec "$py" "$here/storage_tools.py" selftest
