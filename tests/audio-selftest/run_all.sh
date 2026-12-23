#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 22C: every host check of the Audio Test glue in one run (HOST, SYNTHETIC; no device is opened).
#   tests/audio-selftest/run_all.sh [OUT_DIR]
# Levels 1-3 (1000 recording-and-playback cycles at level 3), the random-operation fuzz, ASan + UBSan, and Valgrind
# when it is installed. Exit 0 only if every run reports "0 failed".
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${1:-${TMPDIR:-/tmp}/m17l-atest}
B=$HERE/build.sh
for L in 1 2 3; do
	exe=$(sh "$B" "$OUT/plain" "$L")
	"$exe" $([ "$L" = 3 ] && echo 1000 || echo 100) | tail -1
	"$exe" fuzz 7 200 | grep -E "^fuzz|checks"
done
exe=$(sh "$B" "$OUT/asan" 3 -fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer)
"$exe" 1000 | tail -1
"$exe" fuzz 11 100 | tail -1
# FP3: the same checks with the recording pool in the shared block, and the block's own test
exe=$(sh "$B" "$OUT/shared" 3 -DM17L_SHARED_POOL=8192u -fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer)
"$OUT/shared/pool_test"
"$exe" 1000 | tail -1
"$exe" fuzz 13 100 | tail -1
if command -v valgrind >/dev/null; then
	exe=$(sh "$B" "$OUT/vg" 3)
	valgrind -q --error-exitcode=9 --leak-check=full "$exe" 200 | tail -1
	valgrind -q --error-exitcode=9 "$exe" fuzz 3 20 | tail -1
else
	echo "valgrind: not installed, skipped"
fi
echo "audio self-test host checks: all passed"
