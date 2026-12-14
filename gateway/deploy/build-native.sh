#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the M17Link core library (libm17link.so, C, MIT) for this machine and place it beside the SDK in VENV,
# where m17link.core looks first. Codec 2 is not built: voice messages use the distribution's libcodec2.
#   build-native.sh VENV
set -eu
VENV=$1
SRC=$(cd "$(dirname "$0")/../.." && pwd)
command -v cmake >/dev/null || { echo "cmake is needed (apt install cmake build-essential)" >&2; exit 1; }
B=$(mktemp -d)
trap 'rm -rf "$B"' EXIT
cmake -S "$SRC" -B "$B" -DCMAKE_BUILD_TYPE=Release -DM17LINK_TESTS=OFF -DM17LINK_WITH_CODEC2=OFF >/dev/null
cmake --build "$B" --target m17link_core -j "$(nproc 2>/dev/null || echo 2)" >/dev/null
LIB=$(find "$B" -name 'libm17link.so' | head -n 1)
[ -n "$LIB" ] || { echo "libm17link.so was not built" >&2; exit 1; }
DEST=$("$VENV/bin/python" -c 'import os, m17link; print(os.path.dirname(m17link.__file__))' 2>/dev/null) || \\
  DEST=$(echo "$VENV"/lib/python3*/site-packages/m17link)
install -m 0644 "$LIB" "$DEST/libm17link.so"
echo "libm17link.so -> $DEST"
"$VENV/bin/python" -c 'import ctypes.util; print("libcodec2:", ctypes.util.find_library("codec2") or "not found (voice messages off; apt install libcodec2-1.0)")'
