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
# shellcheck disable=SC2086
if $CC $W -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all $INC -o "$OUT/devdiag_test_san" $SRC 2>/dev/null; then
	"$OUT/devdiag_test_san" "$CYC" | tee "$OUT/sanitizers.json"
else
	echo "sanitizers: not available with $CC (skipped)" | tee "$OUT/sanitizers.json"
fi
