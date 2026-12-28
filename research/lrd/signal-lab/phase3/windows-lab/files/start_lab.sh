#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# The same on Linux or a Raspberry Pi: ./start_lab.sh [demo | check | file PATH]. Needs python3-venv.
set -euo pipefail
cd "$(dirname "$0")"
V=_work/venv
[ -x $V/bin/python ] || { mkdir -p _work; python3 -m venv $V; }
[ -e $V/ready ] || { $V/bin/pip -q install $([ -d wheels ] && echo --no-index --find-links wheels) -r requirements.txt; touch $V/ready; }
[ $# -gt 0 ] || set -- serve
exec $V/bin/python app/lab.py "$@"
