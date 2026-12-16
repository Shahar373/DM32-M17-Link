#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 22C: build click_study (HOST) into research/audio-lab/phase22c/build/ (git-ignored by the top-level build/ rule).
# usage: build_click_study.sh [c2fx source dir]
#   default c2fx: firmware/_work/pr/third_party/c2fx (the pinned RadioFoundry tree, c2fx 1.0.0 d0b42dc), else
#   research/codec2/_work/c2fx (research/codec2/fetch.sh). Compiles the sources unchanged.
set -eu
D=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$D/../../.." && pwd)
C=${1:-$ROOT/firmware/_work/pr/third_party/c2fx}
[ -f "$C/include/c2fx.h" ] || C=$ROOT/research/codec2/_work/c2fx
[ -f "$C/include/c2fx.h" ] || { echo "c2fx sources not found; run research/codec2/fetch.sh" >&2; exit 1; }
X=$ROOT/research/codec2/c2x1600
SRCS="src/c2fx_version.c src/tables/c2_3200_tab.c src/dsp/c2fx_exp2_tab.c src/c2fx_frame.c src/c2fx_quant.c src/c2fx_lpc.c src/c2fx_envelope.c src/c2fx_phase.c src/c2fx_synth.c src/c2fx_lost.c src/c2fx_decode.c src/tables/c2fx_window.c src/c2fx_analysis.c src/c2fx_pitch.c src/c2fx_voicing.c src/c2fx_encode.c src/dsp/c2fx_fft.c src/dsp/c2fx_math.c src/dsp/c2fx_tables.c"
S=""; for s in $SRCS; do S="$S $C/$s"; done
mkdir -p "$D/build"
# shellcheck disable=SC2086
gcc -O2 -Wall -I"$C/include" -I"$C/src" -I"$C/src/tables" -I"$C/src/dsp" -I"$X" -o "$D/build/click_study" \
	"$D/click_study.c" $S "$X/c2x1600.c" "$X/c2x1600_env.c" -lm
echo "built $D/build/click_study (c2fx: $C, $(git -C "$C" log -1 --format=%h 2>/dev/null || echo 'no git'))"
