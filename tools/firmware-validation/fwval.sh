#!/bin/sh
# SPDX-License-Identifier: MIT
# Linux / WSL entry point of the firmware validation toolkit: fwval.sh <command> [options] (fwval.py --help).
# Uses tools/firmware-validation/.venv when present. Read only, as fwval.py.
HERE=$(cd "$(dirname "$0")" && pwd)
PY=python3
[ -x "$HERE/.venv/bin/python" ] && PY="$HERE/.venv/bin/python"
exec "$PY" "$HERE/fwval.py" "$@"
