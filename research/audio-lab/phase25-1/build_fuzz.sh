#!/bin/sh
# usage: build_fuzz.sh <PR worktree>  -> ./adiag_fuzz (ASan+UBSan)
set -eu
WT=$1; D=$(cd "$(dirname "$0")" && pwd); C=$WT/research/codec2/_work/c2fx; X=$WT/research/codec2/c2x1600; A=$WT/tools/audio-lab/native/adiag
SRCS="src/c2fx_version.c src/tables/c2_3200_tab.c src/dsp/c2fx_exp2_tab.c src/c2fx_frame.c src/c2fx_quant.c src/c2fx_lpc.c src/c2fx_envelope.c src/c2fx_phase.c src/c2fx_synth.c src/c2fx_lost.c src/c2fx_decode.c src/tables/c2fx_window.c src/c2fx_analysis.c src/c2fx_pitch.c src/c2fx_voicing.c src/c2fx_encode.c src/dsp/c2fx_fft.c src/dsp/c2fx_math.c src/dsp/c2fx_tables.c"
S=""; for s in $SRCS; do S="$S $C/$s"; done
gcc -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=undefined -DM17L_AUDIO_DIAG=1 -Wall -Wextra \
  -I$C/include -I$C/src -I$C/src/tables -I$C/src/dsp -I$X -I$A -o "$D/adiag_fuzz" "$D/adiag_fuzz.c" $A/m17l_adiag.c $S $X/c2x1600.c $X/c2x1600_env.c -lm
