#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
# Phase 27A: the Preview 1 RC1 host regression matrix. tools/phase25_1/run_regression.sh (CTest, every Python suite in
# its own pytest process, the audio lab, storage, messenger, E.3, repository checks), then the suites the three merged
# phases added (tests/preview, tests/device_diagnostics and its C tests, tests/audio-selftest) and RadioFoundry's own
# host suites with every overlay (0001..1500). HOST / SIMULATION / SYNTHETIC only: no radio, SDR, serial port,
# microphone or Telegram. A missing prerequisite is reported as NOT RUN, never as passed.
#
#   M17LINK_FW_TREE=firmware/_work/pr tools/phase27a/run_regression.sh [OUT_DIR]   (default build/phase27a-regression)
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=${1:-$ROOT/build/phase27a-regression}
mkdir -p "$OUT"
cd "$ROOT"
export AUDIOLAB_NO_DEVICES=1 PYTHONUTF8=1
"$ROOT/tools/phase25_1/run_regression.sh" "$OUT"
base=$?
SUM="$OUT/summary.tsv"
run() {  # name, command...
	local name=$1; shift
	echo "=== $name: $*"
	"$@" > "$OUT/$name.log" 2>&1
	local rc=$?
	local line
	line=$(grep -E "(passed|failed|error|no tests ran|checks|OK|PASS)" "$OUT/$name.log" | tail -1)
	[ -n "$line" ] || line=$(tail -1 "$OUT/$name.log")
	printf '%s\t%s\t%s\n' "$name" "$([ $rc = 0 ] && echo PASS || echo "FAIL($rc)")" "$line" | tee -a "$SUM"
}
notrun() { printf '%s\tNOT RUN\t%s\n' "$1" "$2" | tee -a "$SUM"; }

run device-diagnostics python -m pytest -q -p no:cacheprovider -rs tests/device_diagnostics
run device-diagnostics-c tests/device_diagnostics/c/run.sh
M17L_ATEST_SRC=firmware/apps run device-diagnostics-c-atest tests/device_diagnostics/c/run.sh
run device-diagnostics-dashboard python tools/device-diagnostics/make_dashboard.py --check
run device-diagnostics-kit python tools/device-diagnostics/make_kit.py --check
run audio-selftest tests/audio-selftest/run_all.sh
if [ -n "${M17LINK_FW_TREE:-}" ] && [ -d "$M17LINK_FW_TREE/tests/host" ]; then
	M17LINK_REQUIRE_SIM=1 run preview python -m pytest -q -p no:cacheprovider -rs tests/preview
	run rf-host-tests make -C "$M17LINK_FW_TREE/tests/host" -j"$(nproc)"
	run rf-host-run make -C "$M17LINK_FW_TREE/tests/host" -j"$(nproc)" run
	run rf-ui-run make -C "$M17LINK_FW_TREE/tests/host" -j"$(nproc)" run-ui
	run rf-rc1-flows make -C "$M17LINK_FW_TREE/tests/host" run-m17l-rc1
else
	notrun preview "no prepared tree (M17LINK_FW_TREE)"
	notrun rf-host-tests "no prepared tree (M17LINK_FW_TREE)"
fi
echo "summary: $SUM"
[ $base = 0 ] && ! grep -qP '\tFAIL' "$SUM"
