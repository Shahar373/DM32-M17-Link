#!/bin/sh
# SPDX-License-Identifier: MIT
# Linux / macOS: start the Gateway, Station Map and Home Station demos together (OFFLINE, SIMULATED). See launch_demo.py.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
PY=${PYTHON:-}
[ -n "$PY" ] || { [ -x "$ROOT/.venv/bin/python" ] && PY="$ROOT/.venv/bin/python" || PY=python3; }
exec "$PY" "$ROOT/tools/demo/launch_demo.py" "$@"
