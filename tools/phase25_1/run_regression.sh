#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Phase 25.1: the host regression matrix, each suite in its own pytest process (their conftest.py modules share a
# name), with one summary line per suite. HOST / SIMULATION / SYNTHETIC only: no radio, SDR, serial port, microphone
# or Telegram. Missing prerequisites are reported as NOT RUN, never as passed.
#
#   tools/phase25_1/run_regression.sh [OUT_DIR]       (default build/phase25-1-regression)
#
# Optional environment: M17LINK_FW_TREE (a prepared RadioFoundry tree, build_profiles.sh --prepare) for the
# simulator suites (messenger-ui, home-e3); without it they are NOT RUN. AUDIOLAB_REQUIRE_FULL=1 as in CI.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=${1:-$ROOT/build/phase25-1-regression}
mkdir -p "$OUT"
cd "$ROOT"
export AUDIOLAB_NO_DEVICES=1 PYTHONUTF8=1
SUM="$OUT/summary.tsv"
printf 'suite\tresult\tsummary\n' > "$SUM"
run() {  # name, command...
	local name=$1; shift
	echo "=== $name: $*"
	"$@" > "$OUT/$name.log" 2>&1
	local rc=$?
	local line
	line=$(grep -E "(passed|failed|error|no tests ran)" "$OUT/$name.log" | tail -1)
	[ -n "$line" ] || line=$(tail -1 "$OUT/$name.log")
	printf '%s\t%s\t%s\n' "$name" "$([ $rc = 0 ] && echo PASS || echo "FAIL($rc)")" "$line" | tee -a "$SUM"
}
notrun() { printf '%s\tNOT RUN\t%s\n' "$1" "$2" | tee -a "$SUM"; }

if [ ! -f build/libm17link_core.so ] && ! ls build/*m17link_core* >/dev/null 2>&1; then
	cmake -S . -B build -DCMAKE_BUILD_TYPE=Release >/dev/null && cmake --build build -j >/dev/null
fi
run ctest ctest --test-dir build --output-on-failure
for s in gateway home_station station_map system sdk sdr integration tools memory firmware_validation storage; do
	[ -d "tests/$s" ] && run "$s" python -m pytest -q -p no:cacheprovider -rs "tests/$s"
done
run four-apps-one-process python -m pytest -q -p no:cacheprovider tests/gateway tests/home_station tests/station_map tests/system
run audio-lab python -m pytest -q -p no:cacheprovider -rs tests/audio-lab
(cd tools/audio-lab && run audio-lab-selftest python -m audiolab selftest)
run storage-c bash -c "cmake -S research/storage -B build/storage-asan -DM17S_SANITIZE=ON -DCMAKE_BUILD_TYPE=Debug >/dev/null && cmake --build build/storage-asan -j >/dev/null && ctest --test-dir build/storage-asan --output-on-failure"
run messenger-c make -s -C tests/messenger-ui OUT="$OUT/messenger-ui" run
if [ -n "${M17LINK_FW_TREE:-}" ] && [ -d "$M17LINK_FW_TREE/tests/host" ]; then
	M17LINK_REQUIRE_SIM=1 run messenger-ui python -m pytest -q -p no:cacheprovider -rs tests/messenger-ui
	M17LINK_REQUIRE_SIM=1 run home-e3 python -m pytest -q -p no:cacheprovider -rs tests/home-e3
else
	notrun messenger-ui "no prepared tree (M17LINK_FW_TREE)"
	notrun home-e3 "no prepared tree (M17LINK_FW_TREE)"
fi
run case-collisions python tools/repo/check_case_collisions.py
run doc-links python tools/repo/check_links.py
run dashboard-current python tools/repo/make_project_dashboard.py --check
echo "summary: $SUM"
! grep -qP '\tFAIL' "$SUM"
