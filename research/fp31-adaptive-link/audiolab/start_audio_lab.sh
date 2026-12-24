#!/bin/sh
# SPDX-License-Identifier: MIT
# The Audio Lab on Linux or macOS. Needs Python 3.10+; uses the system's C compiler, or the one pip installs.
set -eu
cd "$(dirname "$0")"
H=${M17LAB_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/m17link-audiolab}
[ -f "$H/ready.txt" ] || { python3 -m venv "$H/venv"; "$H/venv/bin/pip" install -q -r requirements.txt; : > "$H/ready.txt"; }
M17LAB_HOME=$H exec "$H/venv/bin/python" -m s5lab "$@"
