#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build Codec 2 (LGPL-2.1) from a pinned upstream commit as a shared library.
# M17Link loads it at run time (dlopen/LoadLibrary); it is never linked
# statically into MIT code. Output: build/codec2/install/lib/libcodec2.so*
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SHA="${CODEC2_SHA:-c7d739e5d3b1f3dd90a5324c20e016715c204865}"
SRC="$ROOT/build/codec2/src"; BLD="$ROOT/build/codec2/build"; INST="$ROOT/build/codec2/install"
mkdir -p "$ROOT/build/codec2"
if [ ! -d "$SRC/.git" ]; then
  git init -q "$SRC"
  git -C "$SRC" remote add origin https://github.com/drowe67/codec2
fi
git -C "$SRC" fetch -q --depth 1 origin "$SHA"
git -C "$SRC" checkout -q FETCH_HEAD
cmake -S "$SRC" -B "$BLD" -DCMAKE_BUILD_TYPE=Release -DUNITTEST=OFF -DCMAKE_INSTALL_PREFIX="$INST" >/dev/null
cmake --build "$BLD" --target codec2 -j"$(nproc 2>/dev/null || echo 4)" >/dev/null
cmake --install "$BLD" >/dev/null 2>&1 || true
ls "$INST"/lib*/libcodec2* 2>/dev/null || find "$BLD" -name 'libcodec2*' | head
echo "codec2 $SHA built"
