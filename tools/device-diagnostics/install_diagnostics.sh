#!/bin/sh
# SPDX-License-Identifier: MIT
# Linux/WSL: the diagnostics tool's own virtual environment (.venv here) with pyserial and pytest. Never contacts a radio
set -eu
D=$(cd "$(dirname "$0")" && pwd)
[ -x "$D/.venv/bin/python" ] || python3 -m venv "$D/.venv"
"$D/.venv/bin/python" -m pip install -q -r "$D/requirements.txt"
"$D/.venv/bin/python" "$D/devdiag.py" check
