# SPDX-License-Identifier: MIT
# sourced by the launchers: the tool's virtual environment, else python3
D=$(cd "$(dirname "$0")" && pwd)
PY="$D/.venv/bin/python"; [ -x "$PY" ] || PY=python3
