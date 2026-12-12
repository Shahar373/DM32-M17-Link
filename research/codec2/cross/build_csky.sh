#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 5A research: link each codec configuration bare-metal for the CK803S (the DM32's CPU) and report sizes.
# Sizes and the static call-graph stack only: nothing here runs on, or is timed on, the radio.
# Needs the csky-elf toolchain: CSKY_GCC=/path/to/csky-elf-gcc (default: firmware/scripts/fetch_toolchain.sh's copy).
# Output: _work/csky/<cfg>-<opt>.elf, .map, per-object .o/.ci, and _work/csky/sizes.tsv
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
W=${C2R_WORK:-$HERE/_work}
GCC=${CSKY_GCC:-${M17LINK_FW_WORK:-$HERE/../../firmware/_work}/toolchain/opt/csky-elf/bin/csky-elf-gcc}
SIZE=${GCC%gcc}size
[ -x "$GCC" ] || { echo "csky-elf-gcc not found: set CSKY_GCC" >&2; exit 2; }
[ -d "$W/c2fx/src" ] && [ -d "$W/codec2-build/src" ] || { echo "run fetch.sh and build_host.sh first" >&2; exit 2; }
C=$W/c2fx
R=$W/codec2/src
OUT=$W/csky
mkdir -p "$OUT"
list() { (cd "$C" && make -s -f - print <<MK
include c2fx.mk
print:
	@echo \$($1)
MK
); }
FX_DEC="$(list C2FX_SRCS_DECODER) $(list C2FX_SRCS_DSP)"
FX_ENC="$(list C2FX_SRCS_ENCODER)"
REF="codec2.c lpc.c nlp.c postfilter.c sine.c codec2_fft.c kiss_fft.c kiss_fftr.c interp.c lsp.c mbest.c newamp1.c phase.c quantise.c pack.c"
REFCB=$(ls "$W"/codec2-build/src/codebook*.c)
ARCH="-mcpu=ck803s -mdsp"
INC="-I$C/include -I$C/src -I$C/src/dsp -I$C/src/tables -I$HERE/c2x1600 -I$R -I$W/codec2-build -I$W/codec2-build/codec2"
REFDEF="-DCODEC2_MODE_EN_DEFAULT=0 -DCODEC2_MODE_3200_EN=1 -DCODEC2_MODE_1600_EN=1 -D__EMBEDDED__ -DNDEBUG"

# build <name> <opt> <defines> <sources...>
build() {
	name=$1; opt=$2; defs=$3; shift 3
	d=$OUT/$name-$opt; rm -rf "$d"; mkdir -p "$d"
	objs=""
	for s in "$HERE/cross/codec_main.c" "$@"; do
		o=$d/$(basename "$s" .c).o
		# shellcheck disable=SC2086
		"$GCC" $ARCH -$opt -std=gnu99 -ffunction-sections -fdata-sections -fstack-usage -fcallgraph-info=su \
			$defs $INC -c "$s" -o "$o" 2> "$o.log" || { cat "$o.log" >&2; return 1; }
		objs="$objs $o"
	done
	# shellcheck disable=SC2086
	"$GCC" $ARCH -$opt --specs=nosys.specs -Wl,--gc-sections -Wl,-Map,"$d/$name.map" -o "$d/$name.elf" $objs -lm \
		2> "$d/link.log" || { cat "$d/link.log" >&2; return 1; }
	set -- $("$SIZE" -B "$d/$name.elf" | tail -1)
	printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$opt" "$1" "$2" "$3" >> "$OUT/sizes.tsv"
}

printf 'config\topt\ttext\tdata\tbss\n' > "$OUT/sizes.tsv"
for opt in O2 Os; do
	build none "$opt" "-DCFG_NONE"
	build fx3200-dec "$opt" "-DCFG_FX3200 -DC2FX_NO_ENCODER -DRUN_DEC3200" $(for s in $FX_DEC; do echo "$C/$s"; done)
	build fx3200-full "$opt" "-DCFG_FX3200 -DRUN_DEC3200 -DRUN_ENC3200" $(for s in $FX_DEC $FX_ENC; do echo "$C/$s"; done)
	build fx1600-dec "$opt" "-DCFG_FX1600 -DC2FX_NO_ENCODER -DRUN_DEC3200 -DRUN_DEC1600" \
		$(for s in $FX_DEC; do echo "$C/$s"; done) "$HERE/c2x1600/c2x1600.c" "$HERE/c2x1600/c2x1600_env.c"
	build fx1600-full "$opt" "-DCFG_FX1600 -DRUN_DEC3200 -DRUN_ENC3200 -DRUN_DEC1600 -DRUN_ENC1600" \
		$(for s in $FX_DEC $FX_ENC; do echo "$C/$s"; done) "$HERE/c2x1600/c2x1600.c" "$HERE/c2x1600/c2x1600_env.c"
	build ref-full "$opt" "-DCFG_REF $REFDEF -DRUN_DEC3200 -DRUN_ENC3200 -DRUN_DEC1600 -DRUN_ENC1600" \
		$(for s in $REF; do echo "$R/$s"; done) $REFCB
done
cat "$OUT/sizes.tsv"
