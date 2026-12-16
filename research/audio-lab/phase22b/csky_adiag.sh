#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 22B: C-SKY (CK803S, csky-elf-gcc 14.2.0, the firmware's toolchain) size and static stack of the audio
# diagnostic candidate m17l_adiag.c, alone and with the codecs it calls. CSKY-BUILD figures: built, never run, never
# flashed. Needs firmware/scripts/fetch_toolchain.sh and research/codec2/fetch.sh. Output: results/csky_adiag.txt
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../.." && pwd)
TC=${M17LINK_FW_WORK:-$ROOT/firmware/_work}/toolchain/opt/csky-elf/bin/csky-elf-
[ -x "${TC}gcc" ] || { echo "csky-elf-gcc not found (firmware/scripts/fetch_toolchain.sh)" >&2; exit 2; }
C=${C2R_WORK:-$ROOT/research/codec2/_work}/c2fx
[ -d "$C/src" ] || { echo "c2fx not fetched (research/codec2/fetch.sh)" >&2; exit 2; }
A=$ROOT/tools/audio-lab/native/adiag
X=$ROOT/research/codec2/c2x1600
OUT=${OUT:-$ROOT/tools/audio-lab/build/csky-adiag}
RES=$HERE/results
mkdir -p "$OUT" "$RES"
ARCH="-mcpu=ck803s -mdsp"
INC="-I$A -I$C/include -I$C/src -I$C/src/dsp -I$C/src/tables -I$X"
SRCS="src/c2fx_version.c src/tables/c2_3200_tab.c src/dsp/c2fx_exp2_tab.c src/c2fx_frame.c src/c2fx_quant.c
src/c2fx_lpc.c src/c2fx_envelope.c src/c2fx_phase.c src/c2fx_synth.c src/c2fx_lost.c src/c2fx_decode.c
src/tables/c2fx_window.c src/c2fx_analysis.c src/c2fx_pitch.c src/c2fx_voicing.c src/c2fx_encode.c
src/dsp/c2fx_fft.c src/dsp/c2fx_math.c src/dsp/c2fx_tables.c"
{
echo "# Phase 22B audio diagnostic candidate on C-SKY CK803S (csky-elf-gcc $("${TC}gcc" -dumpversion)). CSKY-BUILD: never run."
for opt in Os O2; do
	d=$OUT/$opt; rm -rf "$d"; mkdir -p "$d"
	# the module alone (what the switch adds on top of codecs the image already links)
	"${TC}gcc" $ARCH -$opt -std=gnu99 -ffunction-sections -fdata-sections -fstack-usage -DM17L_AUDIO_DIAG=1 $INC \
		-c "$A/m17l_adiag.c" -o "$d/m17l_adiag.o"
	echo "== -$opt module object (text data bss):"
	"${TC}size" "$d/m17l_adiag.o" | tail -1
	echo "== -$opt per-function frames (.su):"
	sort -t: -k4 "$d/m17l_adiag.su" | sed 's|.*/||' | awk -F'\t' '{print "   " $1 "\t" $2 "\t" $3}'
	# the module switched off
	"${TC}gcc" $ARCH -$opt -std=gnu99 $INC -c "$A/m17l_adiag.c" -o "$d/off.o"
	echo "== -$opt switch off (text data bss): $("${TC}size" "$d/off.o" | tail -1 | awk '{print $1, $2, $3}')"
	objs="$d/m17l_adiag.o"
	for s in $SRCS; do o=$d/$(basename "$s" .c).o; "${TC}gcc" $ARCH -$opt -std=gnu99 -ffunction-sections -fdata-sections -fstack-usage $INC -c "$C/$s" -o "$o"; objs="$objs $o"; done
	for s in c2x1600.c c2x1600_env.c; do o=$d/$(basename "$s" .c).o; "${TC}gcc" $ARCH -$opt -std=gnu99 -ffunction-sections -fdata-sections -fstack-usage $INC -c "$X/$s" -o "$o"; objs="$objs $o"; done
	"${TC}gcc" $ARCH -$opt -std=gnu99 -ffunction-sections -fdata-sections -fstack-usage -DM17L_AUDIO_DIAG=1 $INC -c "$HERE/csky_main.c" -o "$d/main.o"
	# shellcheck disable=SC2086
	"${TC}gcc" $ARCH -$opt --specs=nosys.specs -Wl,--gc-sections -Wl,-Map,"$d/adiag.map" -o "$d/adiag.elf" "$d/main.o" $objs -lm 2> "$d/link.log"
	echo "== -$opt linked test image with a 3 s pool (text data bss): $("${TC}size" -B "$d/adiag.elf" | tail -1 | awk '{print $1, $2, $3}')"
	echo "== -$opt worst-case static stack per entry point (module + codec callees):"
	python3 "$ROOT/research/codec2/cross/stack_depth.py" --objdump "${TC}objdump" "$d/adiag.elf" \
		m17l_adiag_init m17l_adiag_exit m17l_adiag_monitor_start m17l_adiag_record_start m17l_adiag_mic_block \
		m17l_adiag_record_stop m17l_adiag_process_step m17l_adiag_play_start m17l_adiag_play_block \
		m17l_adiag_cancel m17l_adiag_status | sed 's/^/   /'
done
echo "== sizeof on CK803S (from the -Os object's symbols):"
"${TC}nm" -S -t d --size-sort "$OUT/Os/main.o" | awk '{print "   " $4 "\t" $2+0 " B"}'
} | tee "$RES/csky_adiag.txt"
