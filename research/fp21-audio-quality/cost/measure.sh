#!/bin/sh
# SPDX-License-Identifier: MIT
# FP2.1: codec cost. (1) CK803S bare-metal link: flash, static RAM, worst-case static stack. (2) instructions per
# 20 ms frame on the repository's ARM soft-float proxy (qemu-arm). Neither is a C-SKY cycle count or a radio timing:
# c2fx, whose radio timing a third party measured, is built the same way as the yardstick.
# Needs: tools/audio-lab/fp21/build.sh, research/codec2/fetch.sh, firmware/scripts/fetch_toolchain.sh,
#        gcc-arm-linux-gnueabi, qemu-user. Output: ../results/cost.tsv
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../.." && pwd)
W=$HERE/../_work/cost
RF=$ROOT/tools/audio-lab/build/fp21/radiofoundry
C=$ROOT/research/codec2/_work/c2fx
GCC=${CSKY_GCC:-$ROOT/firmware/_work/toolchain/opt/csky-elf/bin/csky-elf-gcc}
ARM=${ARM_CC:-arm-linux-gnueabi-gcc}
N=${FRAMES:-50}
[ -x "$GCC" ] && command -v qemu-arm >/dev/null && command -v "$ARM" >/dev/null || { echo "missing tools (see header)" >&2; exit 2; }
mkdir -p "$W" "$HERE/../results"
list() { (cd "$C" && make -s -f - print <<MK
include c2fx.mk
print:
	@echo \$($1)
MK
); }
abs() { for s in "$@"; do echo "$C/$s"; done; }
FX=$(abs $(list C2FX_SRCS_DECODER) $(list C2FX_SRCS_ENCODER) $(list C2FX_SRCS_DSP))
MBE="$(ls "$RF"/core/mbe/*.c) $RF/core/fec/golay.c"
INC="-I$C/include -I$C/src -I$C/src/dsp -I$C/src/tables -I$RF/core -I$RF/hal"
DEF="-DCONFIG_MBE2400=1 -DCONFIG_IMBE=1"
# Test input: the first English evaluation clip, 8 kHz s16
ffmpeg -hide_banner -loglevel error -y -i "$(ls "$HERE"/../_work/corpus/en_*.wav | head -1)" -f s16le -ar 8000 -ac 1 "$W/in.raw"
ffmpeg -hide_banner -loglevel error -y -i "$(ls "$HERE"/../_work/corpus/en_*.wav | head -1)" -f s16le -ar 8000 -ac 1 "$W/in.raw"

printf 'codec\top\ttext\tdata\tbss\tstack_B\tarm_insn_per_20ms\n' > "$HERE/../results/cost.tsv"
"$GCC" -mcpu=ck803s -mdsp -O2 -std=gnu99 -w -ffunction-sections -fdata-sections --specs=nosys.specs -Wl,--gc-sections \
	-DCFG=0 -DENC=0 $INC "$HERE/cost_main.c" -o "$W/none.elf"
base=$("${GCC%gcc}size" -B "$W/none.elf" | tail -1 | awk '{print $1, $2, $3}')
for cfg in 1:c2fx-3200 2:mbe-2400 3:imbe-4400; do
	id=${cfg%:*}; name=${cfg#*:}
	for enc in 1 0; do
		op=$([ $enc = 1 ] && echo encode || echo decode)
		if [ $id = 1 ]; then src=$FX; else src=$MBE; fi
		d=$W/$name-$op; rm -rf "$d"; mkdir -p "$d"; objs=""
		for s in "$HERE/cost_main.c" $src; do
			o=$d/$(basename "$s" .c).o
			"$GCC" -mcpu=ck803s -mdsp -O2 -std=gnu99 -w -ffunction-sections -fdata-sections -fstack-usage \
				-DCFG=$id -DENC=$enc $DEF $INC -c "$s" -o "$o"
			objs="$objs $o"
		done
		"$GCC" -mcpu=ck803s -mdsp --specs=nosys.specs -Wl,--gc-sections -o "$d/a.elf" $objs -lm
		set -- $("${GCC%gcc}size" -B "$d/a.elf" | tail -1); t=$1; da=$2; b=$3
		set -- $base; t=$((t - $1)); da=$((da - $2)); b=$((b - $3))
		entry=$(case $id:$enc in 1:1) echo c2fx_encode;; 1:0) echo c2fx_decode;; 2:1) echo mbe2400_enc_frame;;
			2:0) echo mbe2400_dec_frame;; 3:1) echo imbe_enc_frame;; 3:0) echo imbe_dec_frame;; esac)
		st=$(python3 "$ROOT/research/codec2/cross/stack_depth.py" --objdump "${GCC%gcc}objdump" "$d/a.elf" "$entry" |
			sed -n "s/^$entry: \([0-9]*\) B.*/\1/p")
		# ARM proxy: instructions(N frames) - instructions(0 frames), per frame
		for n in 0 $N; do
			"$ARM" -static -O2 -mthumb -march=armv7-a -mfloat-abi=soft -std=gnu99 -w -DINPUT_FILES -DCFG=$id -DENC=$enc \
				-DFRAMES=$n $DEF $INC "$HERE/cost_main.c" $src -lm -o "$d/arm-$n"
		done
		: > "$d/bits"
		if [ $enc = 0 ]; then
			PYTHONPATH=$ROOT/tools/audio-lab python3 - "$W/in.raw" "$d/bits" $id <<'PY'
import ctypes, sys, numpy as np
from fp21 import vocoders as V
pcm = np.fromfile(sys.argv[1], np.int16); cid = int(sys.argv[3])
if cid == 1:
    out = V.c2_encode(pcm, 3200, "fx")
else:
    lib = V._mbe_lib(); kind = 2400 if cid == 2 else 4400; h = lib.shim_open(kind); n = lib.shim_frame_bytes(kind); out = b""
    for i in range(0, pcm.size // 160 * 160, 160):
        fr = np.ascontiguousarray(pcm[i:i + 160]); b = ctypes.create_string_buffer(n)
        lib.shim_encode(h, fr.ctypes.data, b); out += b.raw
open(sys.argv[2], "wb").write(out)
PY
		fi
		count() {
			rm -f "$d/fifo"; mkfifo "$d/fifo"; wc -l < "$d/fifo" > "$d/count" &
			qemu-arm -one-insn-per-tb -d exec,nochain -D "$d/fifo" "$1" "$W/in.raw" "$d/bits"
			wait; rm -f "$d/fifo"; cat "$d/count"
		}
		a=$(count "$d/arm-0"); z=$(count "$d/arm-$N")
		printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' $name $op $t $da $b "$st" $(( (z - a) / N )) | tee -a "$HERE/../results/cost.tsv"
	done
done
