#!/bin/sh
# SPDX-License-Identifier: MIT
# Build and run the device diagnostics module's host tests: plain, then ASan+UBSan (SYNTHETIC; no radio).
#   tests/device_diagnostics/c/run.sh [cycles] [outdir]
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../.." && pwd)
CYC=${1:-20000}
OUT=${2:-${TMPDIR:-/tmp}/m17l-devdiag-test}
mkdir -p "$OUT"
CC=${CC:-cc}
SRC="$HERE/devdiag_test.c $ROOT/firmware/rf_tree/core/m17link/m17link_devdiag.c $HERE/dl_fmt_double.c"
INC="-I$HERE -I$ROOT/firmware/rf_tree/core"
W="-std=c11 -Wall -Wextra -Werror -Wshadow -Wconversion -Wno-sign-conversion -DM17L_DIAG_HOST"
# shellcheck disable=SC2086
$CC $W -O2 $INC -o "$OUT/devdiag_test" $SRC
"$OUT/devdiag_test" "$CYC" | tee "$OUT/plain.json"
# The sanitizers where this compiler has them (probed on an empty program: a compile error in the sources fails the run)
SAN="-fsanitize=address,undefined -fno-sanitize-recover=all"
if echo 'int main(void){return 0;}' | $CC $SAN -x c -o "$OUT/san_probe" - 2>/dev/null; then
	# shellcheck disable=SC2086
	$CC $W -O1 -g $SAN $INC -o "$OUT/devdiag_test_san" $SRC
	"$OUT/devdiag_test_san" "$CYC" | tee "$OUT/sanitizers.json"
else
	SAN=""
	echo "sanitizers: not available with $CC (skipped)" | tee "$OUT/sanitizers.json"
fi
# Section 53 (the Audio Test's telemetry passed on): alone, and with the Audio Test's own m17l_atest.c when
# M17L_ATEST_SRC names a folder holding m17l_atest.c and m17l_atest.h (PR #17's firmware/apps; level 1 needs no codec)
A="$HERE/atest_compat_test.c $ROOT/firmware/rf_tree/core/m17link/m17link_devdiag.c $HERE/dl_fmt_double.c"
# shellcheck disable=SC2086
$CC $W -O1 -g $SAN $INC -o "$OUT/atest_compat" $A
"$OUT/atest_compat" | tee "$OUT/atest_compat.json"
if [ -n "${M17L_ATEST_SRC:-}" ] && [ -f "$M17L_ATEST_SRC/m17l_atest.c" ]; then
	# shellcheck disable=SC2086
	$CC $W -Wno-conversion -O1 -g $SAN $INC -I"$M17L_ATEST_SRC" \
		-DWITH_ATEST -DM17L_ATEST_LEVEL=1 -o "$OUT/atest_compat_real" $A "$M17L_ATEST_SRC/m17l_atest.c"
	"$OUT/atest_compat_real" | tee "$OUT/atest_compat_real.txt"
else
	echo "atest: the Audio Test's sources not given (M17L_ATEST_SRC): real-module check skipped" | tee "$OUT/atest_compat_real.txt"
fi
