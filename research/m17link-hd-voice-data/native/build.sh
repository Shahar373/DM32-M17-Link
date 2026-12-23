#!/bin/sh
# SPDX-License-Identifier: MIT
# Host builds of the C port (nothing here is flashed or committed): _work/native/, or $HD_NATIVE_OUT
#   libhd.so       the portable HD receiver (firmware/rf_tree/core/m17hd) + the host-only burst builder. Needs only cc
#   hd_san         the same under ASan and UBSan with a fuzz loop
#   libhdpipe.so   the radio's own receive chain around it: RadioFoundry's soft modem and framer, M17's receiver, the
#                  HD glue, the IMBE codec. Needs the prepared tree (firmware/scripts/build_profiles.sh --prepare)
set -eu
N=$(cd "$(dirname "$0")" && pwd); H=$(cd "$N/.." && pwd); ROOT=$(cd "$H/../.." && pwd)
HD=$ROOT/firmware/rf_tree/core/m17hd; T=${M17LINK_FW_TREE:-$ROOT/firmware/_work/pr}; O=${HD_NATIVE_OUT:-$H/_work/native}; mkdir -p "$O"
W="-std=gnu11 -Wall -Wextra -Werror"
cc -O2 $W -shared -fPIC -I"$N/portable" -I"$HD" -o "$O/libhd.so" "$HD/m17hd_code.c" "$HD/m17hd_rx.c" "$N/hd_tx.c" "$N/hd_host.c"
cc -O1 -g $W -fsanitize=address,undefined -fno-sanitize-recover=all -I"$N/portable" -I"$HD" -o "$O/hd_san" \
	"$HD/m17hd_code.c" "$HD/m17hd_rx.c" "$N/hd_tx.c" "$N/hd_fuzz.c"
echo "built $O/libhd.so $O/hd_san"
if [ -f "$T/.m17link-overlays" ] && [ -f "$T/core/m17hd/m17hd_air.c" ]; then
	C=$T/core
	pipe() {	# output, further flags and sources
	o=$1; shift
	cc -O2 -std=gnu11 -Wall -Werror -shared -fPIC -Wl,-z,defs -DM17HD_HOST_PIPE=1 -DCONFIG_M17=1 -DCONFIG_M17_PACKET=1 -DCONFIG_M17_VOICE=1 \
		-DCONFIG_AIR=1 -DCONFIG_IMBE=1 -DCONFIG_MBE=1 -DCONFIG_DMR=1 -DCONFIG_M17LINK_HD_RX=1 -DCONFIG_M17LINK_HD_BENCH=1 -DCONFIG_P25=0 -DCONFIG_NXDN=0 \
		-I"$N" -I"$C" -I"$C/m17hd" -I"$C/m17" -I"$T/hal" -I"$T/third_party/c2fx/include" -o "$O/$o" "$N/hd_pipe.c" "$N/hd_tx.c" \
		"$C"/m17hd/m17hd_code.c "$C"/m17hd/m17hd_rx.c "$C"/m17hd/m17hd_air.c \
		"$C"/m17hd/m17hd_voice.c "$C"/m17hd/m17hd_bench.c "$C"/m17/m17_air.c "$C"/m17/m17_bert.c "$C"/m17/m17_engine.c \
		"$C"/m17/m17_frame.c "$C"/m17/m17_packet.c "$C"/m17/m17_rx.c \
		"$C"/air/air_framer.c "$C"/air/air_softmodem.c "$C"/fec/*.c "$C"/mbe/imbe_*.c "$C"/mbe/mbe_*.c "$@" -lm
	echo "built $O/$o"
	}
	pipe libhdpipe.so
	# FP3 laboratory: the same with HD DATA, the raw interface and the self-test (tests/fp3)
	if [ -f "$C/m17hd/m17hd_data.c" ]; then
		pipe libhdlab.so -include config.h -DCONFIG_M17LINK_HD_DATA=1 -DCONFIG_M17LINK_HD_SELF=1 -DM17L_MSGR_TEXT=160u "$C"/m17hd/m17hd_data.c \
			"$C"/m17hd/m17hd_raw.c "$C"/m17hd/m17hd_frame.c "$C"/m17hd/m17hd_self.c "$C"/m17link/kiss.c
	fi
else
	echo "no prepared RadioFoundry tree with the HD sources: libhdpipe.so and libhdlab.so not built (its tests are skipped)"
fi
