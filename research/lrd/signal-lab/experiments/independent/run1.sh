#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
PY="$(cd "$(dirname "$0")/../.." && pwd)/_work/venv/bin/python"; PY="${LRD_PYTHON:-$PY}"; S="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$S/../../_work/independent"; cd "$S/../../_work/independent"
( "$PY" "$S/main.py" f0.json 40 0 48000 18,20,22,24,27,30 > f0.log 2>&1; "$PY" "$S/main.py" hi.json 6 0 48000 33,36,38,40,42,44 > hi.log 2>&1 ; "$PY" "$S/main.py" r96.json 14 0 96000 22,24 > r96.log 2>&1) &
( "$PY" "$S/main.py" f700.json 40 700 48000 18,20,22,24,27,30 > f700.log 2>&1; "$PY" "$S/main.py" r192.json 14 0 192000 22,24 > r192.log 2>&1 ) & wait
