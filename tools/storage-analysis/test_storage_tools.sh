#!/usr/bin/env bash
# M17Link storage tools (Phase 18B): self-test on SYNTHETIC images, then the messenger demo (needs cc).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py="$(command -v python3 || command -v python || true)"
if [ -z "$py" ]; then echo "Python 3 is required (install it with your package manager)." >&2; exit 9; fi
export PYTHONIOENCODING=utf-8
"$py" "$here/storage_tools.py" selftest
if command -v cc >/dev/null || command -v gcc >/dev/null; then "$py" "$here/run_messenger_demo.py" --quick; fi
echo "ALL STORAGE TOOL TESTS PASSED"
