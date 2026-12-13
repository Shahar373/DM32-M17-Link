#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
#
# Build and run the c2x1600 decoder's bit-exactness gate (bench/c2x1600_golden.c), the check every decoder
# optimisation must pass before it is measured (docs/development/CODEC2_OPTIMIZATION_REPORT.md).
#
#   research/codec2/fetch.sh                       # once: c2fx into research/codec2/_work/c2fx
#   research/codec2/bench/golden.sh                # c2fx's own DSP, -O2
#   research/codec2/bench/golden.sh --radio-dsp    # the radio's FFT/log2/exp2/cos (RadioFoundry core/mbe, MIT);
#                                                  # needs firmware/_work/pr (firmware/scripts/fetch.sh)
#   research/codec2/bench/golden.sh --sanitize     # ASan + UBSan, -O1
#
# Extra arguments after the options go to the golden program (a .c1600 speech file, --loops N, --bench-loops N).
# The speech digest's file (not committed: Codec 2's test speech, LGPL) is rebuilt with build_host.sh's tools:
#   cat _work/codec2/raw/hts1a.raw _work/codec2/raw/hts2a.raw _work/codec2/raw/kristoff.raw > /tmp/speech.raw
#   _work/host/c2bench enc ref 1600 /tmp/speech.raw /tmp/speech.c1600      (275 frames, digest 0x25931957)
# Exit status: the golden program's (0: every digest as recorded).
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
C=$HERE/_work/c2fx
RF=$ROOT/firmware/_work/pr/core
OUT=${TMPDIR:-/tmp}/c2x1600_golden.$$
CFLAGS="-O2 -g -std=gnu99"
EXTRA=""
radio=0
while [ $# -gt 0 ]; do
	case "$1" in
	--radio-dsp) radio=1; shift ;;
	--sanitize) CFLAGS="-O1 -g -std=gnu99 -fsanitize=address,undefined -fno-sanitize-recover=all"; shift ;;
	*) break ;;
	esac
done
[ -f "$C/c2fx.mk" ] || { echo "golden.sh: no c2fx in $C: run research/codec2/fetch.sh" >&2; exit 2; }
list() {
	(cd "$C" && make -s -f - print <<MK
include c2fx.mk
print:
	@echo $1
MK
)
}
INC="-I$C/include -I$C/src -I$C/src/dsp -I$C/src/tables -I$HERE/c2x1600"
if [ $radio -eq 1 ]; then
	[ -f "$RF/mbe/mbe_dsp.c" ] || { echo "golden.sh: no RadioFoundry tree in $RF" >&2; exit 2; }
	SRCS=$(list '$(C2FX_SRCS_DECODER) $(C2FX_SRCS_ENCODER)')
	EXTRA="-DC2FX_EXTERNAL_DSP -DFXP_SPLIT16 -I$RF/mbe -I$RF $HERE/bench/mbe_hooks.c $RF/mbe/mbe_dsp.c $RF/mbe/mbe_tab.c"
else
	SRCS=$(list '$(C2FX_SRCS_DECODER) $(C2FX_SRCS_DSP) $(C2FX_SRCS_ENCODER)')
fi
# shellcheck disable=SC2086
cc $CFLAGS -w $INC $EXTRA -o "$OUT" "$HERE/bench/c2x1600_golden.c" "$HERE/c2x1600/c2x1600.c" \
	"$HERE/c2x1600/c2x1600_env.c" $(for s in $SRCS; do echo "$C/$s"; done) -lm
rc=0
"$OUT" "$@" || rc=$?
rm -f "$OUT"
exit $rc
