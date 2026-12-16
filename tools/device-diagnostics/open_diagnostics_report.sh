#!/bin/sh
# SPDX-License-Identifier: MIT
# Opens the newest report (or the given file) in the browser. Offline
set -eu
. "$(cd "$(dirname "$0")" && pwd)/_py.sh"
exec "$PY" "$D/devdiag.py" open "$@"
