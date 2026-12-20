#!/bin/sh
# SPDX-License-Identifier: MIT
# Check the system packages the vehicle gateway needs. Read only: it prints the apt command, it does not run it.
#
#   ./deployment/raspberry-pi/check-deps.sh [--quiet]
#
# Required: python3 (3.11+) with venv, cmake, a C compiler.  Optional: ffmpeg with libopus (voice messages),
# libcodec2 (voice messages), libiio + pyadi-iio (ADALM-PLUTO backends), sqlite3 (manual inspection).
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
Q=0; [ "${1:-}" = "--quiet" ] && Q=1
MISSING=""; OPTIONAL=""
req() { if eval "$2" >/dev/null 2>&1; then [ $Q = 1 ] || ok "$1"; else warn "missing: $1"; MISSING="$MISSING $3"; fi; }
opt() { if eval "$2" >/dev/null 2>&1; then [ $Q = 1 ] || ok "$1"; else [ $Q = 1 ] || warn "optional, missing: $1 ($4)"; OPTIONAL="$OPTIONAL $3"; fi; }
req "python3 >= 3.11" "$PY -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'" python3
req "python3 venv" "$PY -c 'import ensurepip, venv'" python3-venv
req "cmake" "command -v cmake" cmake
req "C compiler" "command -v cc" build-essential
opt "ffmpeg with libopus" "ffmpeg -hide_banner -encoders 2>/dev/null | grep -q libopus" ffmpeg "voice messages to/from Telegram"
opt "libcodec2" "$PY -c 'import ctypes.util,sys; sys.exit(0 if ctypes.util.find_library(\"codec2\") else 1)'" libcodec2-1.0 "voice messages"
opt "libiio" "$PY -c 'import ctypes.util,sys; sys.exit(0 if ctypes.util.find_library(\"iio\") else 1)'" "libiio0 libiio-utils" "Pluto backends only"
opt "sqlite3 CLI" "command -v sqlite3" sqlite3 "manual database inspection"
if [ -n "$MISSING" ]; then
  info "install the required packages with:  sudo apt install$MISSING"; exit 1
fi
[ $Q = 1 ] || { [ -n "$OPTIONAL" ] && info "optional packages:  sudo apt install$OPTIONAL   (Pluto also needs: venv/bin/pip install pyadi-iio)"; }
[ $Q = 1 ] || ok "all required dependencies are present"
