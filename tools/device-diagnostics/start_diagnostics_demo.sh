#!/bin/sh
# SPDX-License-Identifier: MIT
# Offline demo (SYNTHETIC values): snapshots, a comparison, then the report. No radio, no serial port, no network
set -eu
. "$(cd "$(dirname "$0")" && pwd)/_py.sh"
"$PY" "$D/devdiag.py" demo
"$PY" "$D/devdiag.py" open
