#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
PY="$(cd "$(dirname "$0")/../.." && pwd)/_work/venv/bin/python"; PY="${LRD_PYTHON:-$PY}"; S="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$S/../../_work/independent"; cd "$S/../../_work/independent"
("$PY" "$S/alt.py" 22,24 10 >alt.log 2>&1; "$PY" "$S/sens.py" s700.json 700 12 22 > s700.log 2>&1) &
"$PY" "$S/sens.py" s0.json 0 14 20,22,24 > s0.log 2>&1 &
wait; echo ok >done
