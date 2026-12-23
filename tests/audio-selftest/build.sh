#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 22C: build the Audio Test host tests (HOST, SYNTHETIC). Needs the pinned c2fx sources
# (research/codec2/fetch.sh, or tools/audio-lab/build_native.sh which fetches them).
#   tests/audio-selftest/build.sh OUT_DIR [LEVEL] [extra CFLAGS...]
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
OUT=$1; LEVEL=${2:-3}; shift; [ $# -gt 0 ] && shift
C2=${C2R_WORK:-$ROOT/research/codec2/_work}/c2fx
X=$ROOT/research/codec2/c2x1600
A=$ROOT/tools/audio-lab/native/adiag
[ -f "$C2/include/c2fx.h" ] || { echo "c2fx sources missing: run research/codec2/fetch.sh" >&2; exit 2; }
mkdir -p "$OUT"
SRCS="src/c2fx_version.c src/tables/c2_3200_tab.c src/dsp/c2fx_exp2_tab.c src/c2fx_frame.c src/c2fx_quant.c src/c2fx_lpc.c
src/c2fx_envelope.c src/c2fx_phase.c src/c2fx_synth.c src/c2fx_lost.c src/c2fx_decode.c src/tables/c2fx_window.c
src/c2fx_analysis.c src/c2fx_pitch.c src/c2fx_voicing.c src/c2fx_encode.c src/dsp/c2fx_fft.c src/dsp/c2fx_math.c
src/dsp/c2fx_tables.c"
CS=""; for s in $SRCS; do CS="$CS $C2/$s"; done
INC="-I$A -I$ROOT/firmware/apps -I$C2/include -I$C2/src -I$C2/src/tables -I$C2/src/dsp -I$X"
# the module and the test strictly; the codecs (upstream) with their own defaults
${CC:-cc} -std=c11 -O1 -g -Wall -Wextra -Werror -DM17L_ATEST_LEVEL="$LEVEL" "$@" $INC -c "$ROOT/firmware/apps/m17l_atest.c" -o "$OUT/m17l_atest.o"
${CC:-cc} -std=c11 -O1 -g -Wall -Wextra -Werror -DM17L_AUDIO_DIAG=1 "$@" $INC -c "$A/m17l_adiag.c" -o "$OUT/m17l_adiag.o"
# with -DM17L_SHARED_POOL=8192u among the extra flags: the recording pool is the shared block (m17l_pool.h), and its own test
POOL=
case " $* " in *" -DM17L_SHARED_POOL="*)
	${CC:-cc} -std=c11 -O1 -g -Wall -Wextra -Werror -DM17L_POOL_HOST "$@" $INC -c "$ROOT/firmware/apps/m17l_pool.c" -o "$OUT/m17l_pool.o"
	POOL="$OUT/m17l_pool.o"
	${CC:-cc} -std=gnu11 -O1 -g -Wall -Wextra -Werror -DM17L_ATEST_LEVEL="$LEVEL" "$@" $INC "$HERE/pool_test.c" "$OUT/m17l_atest.o" \
		"$OUT/m17l_adiag.o" $POOL $CS "$X/c2x1600.c" "$X/c2x1600_env.c" -lm -o "$OUT/pool_test" ;;
esac
${CC:-cc} -std=gnu11 -O1 -g -Wall -Wextra -DM17L_ATEST_LEVEL="$LEVEL" "$@" $INC "$HERE/atest_host_test.c" "$OUT/m17l_atest.o" \
	"$OUT/m17l_adiag.o" $POOL $CS "$X/c2x1600.c" "$X/c2x1600_env.c" -lm -o "$OUT/atest_test_l$LEVEL"
echo "$OUT/atest_test_l$LEVEL"
