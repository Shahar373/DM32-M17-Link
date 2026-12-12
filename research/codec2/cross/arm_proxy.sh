#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 5A research: instruction counts per codec frame on a soft-float ARM proxy (Thumb-2, ARMv7-A, no FPU),
# counted under qemu-arm with one instruction per translation block. The DM32's CK803S is not ARM: these counts
# only rank the implementations against each other. They are NOT C-SKY cycle counts and NOT radio timings.
# Count = (run with FRAMES=N) - (run with FRAMES=0), divided by N; both runs load the same input files.
# Input: hts1a (Codec 2 test speech, 8 kHz) and the reference encoder's own 3200/1600 bit-streams of it.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
W=${C2R_WORK:-$HERE/_work}
N=${FRAMES:-20}
CC=${ARM_CC:-arm-linux-gnueabi-gcc}
C=$W/c2fx; R=$W/codec2/src; OUT=$W/arm; mkdir -p "$OUT"
command -v qemu-arm > /dev/null && command -v "$CC" > /dev/null || { echo "needs qemu-arm and $CC" >&2; exit 2; }
SPEECH=$W/codec2/raw/hts1a.raw
"$W/host/c2bench" enc ref 3200 "$SPEECH" "$OUT/hts1a.c3200" 2> /dev/null
"$W/host/c2bench" enc ref 1600 "$SPEECH" "$OUT/hts1a.c1600" 2> /dev/null
list() { (cd "$C" && make -s -f - print <<MK
include c2fx.mk
print:
	@echo \$($1)
MK
); }
FX="$(for s in $(list C2FX_SRCS_DECODER) $(list C2FX_SRCS_DSP) $(list C2FX_SRCS_ENCODER); do echo "$C/$s"; done) $HERE/c2x1600/c2x1600.c $HERE/c2x1600/c2x1600_env.c"
REF="$(for s in codec2.c lpc.c nlp.c postfilter.c sine.c codec2_fft.c kiss_fft.c kiss_fftr.c interp.c lsp.c mbest.c newamp1.c phase.c quantise.c pack.c; do echo "$R/$s"; done) $(ls "$W"/codec2-build/src/codebook*.c)"
INC="-I$C/include -I$C/src -I$C/src/dsp -I$C/src/tables -I$HERE/c2x1600 -I$R -I$W/codec2-build -I$W/codec2-build/codec2"
FL="-static -O2 -mthumb -march=armv7-a -mfloat-abi=soft -std=gnu99 -w -DINPUT_FILES -DNDEBUG"
count() {  # count <binary>: instructions executed
	fifo=$OUT/trace.fifo; rm -f "$fifo"; mkfifo "$fifo"
	wc -l < "$fifo" > "$OUT/count.txt" &
	qemu-arm -one-insn-per-tb -d exec,nochain -D "$fifo" "$1" "$SPEECH" "$OUT/hts1a.c3200" "$OUT/hts1a.c1600" > /dev/null || true
	wait; rm -f "$fifo"; cat "$OUT/count.txt"
}
printf 'impl\top\tinsn_per_frame\n' > "$OUT/counts.tsv"
for impl in fx ref; do
	for run in DEC3200 ENC3200 DEC1600 ENC1600; do
		if [ $impl = fx ]; then cfg=-DCFG_FX1600; src=$FX; else
			cfg="-DCFG_REF -D__EMBEDDED__ -DCODEC2_MODE_EN_DEFAULT=0 -DCODEC2_MODE_3200_EN=1 -DCODEC2_MODE_1600_EN=1"; src=$REF; fi
		for f in 0 "$N"; do
			# shellcheck disable=SC2086
			"$CC" $FL $cfg -DRUN_$run -DFRAMES=$f $INC -o "$OUT/$impl-$run-$f" "$HERE/cross/codec_main.c" $src -lm
		done
		a=$(count "$OUT/$impl-$run-0"); b=$(count "$OUT/$impl-$run-$N")
		printf '%s\t%s\t%s\n' "$impl" "$run" $(( (b - a) / N )) | tee -a "$OUT/counts.tsv"
	done
done
