#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
#
# Phase 25A: home-screen draw time and redraw work for designs D (4), E (5) and E.3 (6). HOST + SIMULATION:
# the UI code compiled for this computer, driven by uiSim with synthetic data. Draw times are host CPU times and only
# their ratio between designs means anything; row counts are exact for the simulated frame buffer.
#   tools/home-e3/measure.sh [RF_TREE]       writes docs/phase25a/data/perf.tsv (E3_PERF_OUT overrides)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
RF=${1:-$ROOT/firmware/_work/pr}
OUT=${E3_PERF_OUT:-$ROOT/docs/phase25a/data/perf.tsv}
HOST=$RF/tests/host
mkdir -p "$(dirname "$OUT")" "$HOST/out/p25a"
printf 'design\thome\tscenario\tdraw_us_host\tidle_tick_rows\tchange_rows\n' > "$OUT"
for pair in D:4 E:5 E.3:6; do
	name=${pair%%:*} home=${pair##*:}
	log=$(make -s -B -C "$HOST" uiSimDM32 M17L_HOME="$home" M17L_SPLASH_MIN=1 M17L_MAIN="$ROOT/tools/home-e3/bench_main.c" 2>&1)
	[ -z "$log" ] || { echo "$log"; echo "build printed output (warnings?)" >&2; exit 1; }
	mv "$HOST/uiSimDM32" "$HOST/out/p25a/bench_$home"
	(cd "$HOST" && ./out/p25a/bench_"$home") | tail -n +2 | sed "s/^/$name\t$home\t/" >> "$OUT"
done
cat "$OUT"
