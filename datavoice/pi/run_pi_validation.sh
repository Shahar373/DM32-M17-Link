#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# M17Link voice + DATA ONLY software validation for a Raspberry Pi. Never touches a radio, an SDR or Telegram.
# Usage: bash datavoice/pi/run_pi_validation.sh [--quick] [--long]
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
cd "$ROOT" || exit 2
echo "== Step 1: dependencies =="
missing=()
command -v python3 >/dev/null || missing+=(python3)
command -v ffmpeg  >/dev/null || missing+=(ffmpeg)
command -v gcc     >/dev/null || missing+=(build-essential)
command -v cmake   >/dev/null || missing+=(cmake)
python3 -c "import numpy" 2>/dev/null || missing+=(python3-numpy)
ldconfig -p | grep -q libcodec2 || missing+=(libcodec2-1.2)
if [ ${#missing[@]} -gt 0 ]; then
  echo "Missing packages: ${missing[*]}"
  echo "Install with:  sudo apt update && sudo apt install -y ${missing[*]} libopus0"
  exit 2
fi
echo "== Step 2: native core library =="
if [ ! -f build/core/libm17link.so ]; then
  cmake -S . -B build -DCMAKE_BUILD_TYPE=Release >/dev/null && cmake --build build -j"$(nproc)" --target m17link_core 2>&1 | tail -2
fi
[ -f build/core/libm17link.so ] || { echo "core library build failed"; exit 2; }
echo "== Step 3: checks (offline, nothing is transmitted) =="
OUT="dv_pi_report_$(hostname)_$(date +%Y%m%d_%H%M%S)"
python3 datavoice/pi/pi_check.py --out "$OUT" "$@"
rc=$?
echo "Exit code: $rc   (0 = all passed, 1 = a check failed, 2 = missing dependency)"
echo "Send back the file: $OUT.zip"
exit $rc
