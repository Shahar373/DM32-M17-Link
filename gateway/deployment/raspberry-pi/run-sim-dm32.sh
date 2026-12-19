#!/bin/sh
# SPDX-License-Identifier: MIT
# Run the gateway against a SIMULATED DM32 (the real DM32 adapter over the Phase 10 virtual radio) from the INSTALLED release,
# in the foreground, on its own port and data directory. It is NOT the service: nothing here touches /etc, systemd, a serial
# port or a radio; no RF, no real Telegram. Every screen and API reply says SIMULATED.
#   sh run-sim-dm32.sh [--port 8481] [--data DIR]       Ctrl+C stops it
# Then open http://127.0.0.1:8481/radio (section "DM32 radio management"); tunnel the port with ssh -L if you are remote.
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
PORT=8481
DATA=${TMPDIR:-/tmp}/m17link-sim-dm32
while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT=$2; shift 2 ;;
    --data) DATA=$2; shift 2 ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) die "unknown option $1" ;;
  esac
done
[ -d "$CURRENT/venv" ] || die "not installed (run install.sh first)"
port_in_use "$PORT" && die "port $PORT is in use"
mkdir -p "$DATA"
export M17LINK_VGW_VENDOR="$CURRENT/vendor" M17LINK_LIB="$CURRENT/lib/libm17link.so"
exec "$CURRENT/venv/bin/python" -m m17link_vgw sim --dm32 --dm32-fw roles --port "$PORT" --data "$DATA" --static "$CURRENT/web"
