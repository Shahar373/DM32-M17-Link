#!/bin/sh
# SPDX-License-Identifier: MIT
# Builds tools/rc23/pkt_rx_sweep.c against a prepared RadioFoundry tree and runs it (HOST, no radio).
#   M17LINK_FW_TREE=<tree> [M17_AIR=<another m17_air.c>] [CFLAGS=...] tools/rc23/pkt_rx_sweep.sh [packets] [seed] [-v]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
tree=${M17LINK_FW_TREE:-$here/../../firmware/_work/pr}
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
c=$tree/core
# shellcheck disable=SC2086
${CC:-cc} -std=gnu11 -Wall -Wextra ${CFLAGS:--O2} -DCONFIG_M17=1 -DCONFIG_M17_PACKET=1 -I"$c" -I"$c/m17" -I"$tree/hal" -I"$tree/drivers" \
	-o "$out/sweep" "$here/pkt_rx_sweep.c" "${M17_AIR:-$c/m17/m17_air.c}" "$c/m17/m17_rx.c" "$c/m17/m17_engine.c" "$c/m17/m17_bert.c" \
	"$c/m17/m17_packet.c" "$c/m17/m17_frame.c" "$c/air/air_framer.c" "$c/fec/conv.c" "$c/fec/golay.c"
"$out/sweep" "$@"
