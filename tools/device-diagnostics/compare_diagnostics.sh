#!/bin/sh
# SPDX-License-Identifier: MIT
# compare_diagnostics.sh BEFORE.json AFTER.json (offline)
set -eu
. "$(cd "$(dirname "$0")" && pwd)/_py.sh"
exec "$PY" "$D/devdiag.py" compare "$@"
