#!/bin/sh
# SPDX-License-Identifier: MIT
# HOST builds into $ALINK_OUT (default _work/, ignored). Nothing here is flashed.
#   liblr.so      the long-range frame and the controller in portable C (cc only)
#   lr_san        the same with ASan and UBSan: self-test and fuzz
#   libprobe.so   the FP3 image's own soft modem and framer around a format prober; needs the prepared firmware tree
#                 (firmware/scripts/fetch_radiofoundry.sh, build_profiles.sh --prepare): $M17LINK_FW_TREE
#   lr_csky.txt   sizes for the radio's processor, if the toolchain is there: $CSKY_BIN
set -eu
N=$(cd "$(dirname "$0")" && pwd); R=$(cd "$N/../../.." && pwd); O=${ALINK_OUT:-$N/../_work}; mkdir -p "$O"
T=${M17LINK_FW_TREE:-$R/firmware/_work/pr}; CSKY=${CSKY_BIN:-$R/firmware/_work/toolchain/opt/csky-elf/bin}
W="-std=gnu11 -Wall -Wextra -Werror"
cc -O2 $W -shared -fPIC -o "$O/liblr.so" "$N/lr.c"
cc -O1 -g $W -fsanitize=address,undefined -fno-sanitize-recover=all -o "$O/lr_san" "$N/lr_test.c" "$N/lr.c"
if [ -f "$T/core/m17hd/m17hd_air.c" ]; then
	C=$T/core; HN=$R/research/m17link-hd-voice-data/native
	cc -O2 -std=gnu11 -w -shared -fPIC -Wl,-z,defs -DM17HD_HOST_PIPE=1 -DCONFIG_M17=1 -DCONFIG_M17_PACKET=1 -DCONFIG_M17_VOICE=1 -DCONFIG_AIR=1 \
		-DCONFIG_IMBE=1 -DCONFIG_MBE=1 -DCONFIG_DMR=1 -DCONFIG_M17LINK_HD_RX=1 -DCONFIG_M17LINK_HD_BENCH=1 -DCONFIG_P25=0 -DCONFIG_NXDN=0 \
		-I"$HN" -I"$C" -I"$C/m17hd" -I"$C/m17" -I"$T/hal" -I"$T/third_party/c2fx/include" -o "$O/libprobe.so" "$N/probe.c" "$N/probe_fakes.c" \
		"$C"/m17hd/m17hd_code.c "$C"/m17hd/m17hd_rx.c "$C"/m17hd/m17hd_air.c "$C"/m17hd/m17hd_voice.c "$C"/m17/m17_air.c "$C"/m17/m17_bert.c \
		"$C"/m17/m17_engine.c "$C"/m17/m17_frame.c "$C"/m17/m17_packet.c "$C"/m17/m17_rx.c "$C"/air/air_framer.c "$C"/air/air_softmodem.c \
		"$C"/fec/*.c "$C"/mbe/imbe_*.c "$C"/mbe/mbe_*.c -lm
	echo "built $O/libprobe.so"
else
	echo "no prepared firmware tree: libprobe.so not built (its tests are skipped)"
fi
if [ -x "$CSKY/csky-elf-gcc" ]; then
	"$CSKY/csky-elf-gcc" -mcpu=ck803s -mdsp -Os -std=gnu11 -Wall -ffunction-sections -fstack-usage -c -o "$O/lr_csky.o" "$N/lr.c"
	{ "$CSKY/csky-elf-size" -A "$O/lr_csky.o" | grep -E "text\.|rodata|bss|data" ; cat "$O/lr_csky.su"; } | sed "s#$N/##" > "$O/lr_csky.txt"
	echo "built $O/lr_csky.txt"
fi
