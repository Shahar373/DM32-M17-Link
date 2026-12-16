#!/bin/sh
# SPDX-License-Identifier: MIT
# READ ONLY collection: collect_diagnostics.sh /dev/ttyUSB0 [--client PATH] [--label TEXT]. Lists the requests and asks
# you to type READ before it connects. Nothing is uploaded
set -eu
. "$(cd "$(dirname "$0")" && pwd)/_py.sh"
[ $# -ge 1 ] || { echo "usage: $0 PORT [--client PATH] [--label TEXT]"; "$PY" "$D/devdiag.py" ports; exit 2; }
P=$1; shift
exec "$PY" "$D/devdiag.py" collect --port "$P" "$@"
