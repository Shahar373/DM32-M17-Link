#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# LRD signal lab on Linux or a Raspberry Pi: ./start_lab.sh [demo | test]. See START_LAB.bat for Windows. Needs python3-venv.
set -euo pipefail
cd "$(dirname "$0")"
V=_work/venv
[ -x $V/bin/python ] || { mkdir -p _work; python3 -m venv $V; }
[ -e $V/ready ] || { $V/bin/pip -q install -r requirements.txt; touch $V/ready; }
case "${1:-}" in
  demo) shift; $V/bin/python -m lrdlab demo "$@"; echo "Open reports/demo.html in a browser" ;;
  test) $V/bin/pip -q install pytest; $V/bin/python -m pytest -q tests ;;
  *) exec $V/bin/python -m lrdlab serve "$@" ;;
esac
