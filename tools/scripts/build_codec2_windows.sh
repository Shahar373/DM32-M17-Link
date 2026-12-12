#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Cross-build Codec 2 (LGPL-2.1) for Windows x64 with MinGW-w64, from the same pinned commit as build_codec2.sh.
# Output: build/codec2/win/libcodec2.dll (imports only KERNEL32 and msvcrt: libgcc is linked statically),
#         build/codec2/win/codec2-<sha>-source.tar.gz (the exact source, which LGPL-2.1 section 6 requires to travel
#         with the binary) and COPYING.
# M17Link loads the DLL at run time (LoadLibrary): it is never linked into M17Link's MIT code, and a user may replace it.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SHA="${CODEC2_SHA:-c7d739e5d3b1f3dd90a5324c20e016715c204865}"
SRC="$ROOT/build/codec2/src"; BLD="$ROOT/build/codec2/build-win"; OUT="$ROOT/build/codec2/win"
mkdir -p "$ROOT/build/codec2" "$OUT"
if [ ! -d "$SRC/.git" ]; then
  git init -q "$SRC"
  git -C "$SRC" remote add origin https://github.com/drowe67/codec2
fi
git -C "$SRC" fetch -q --depth 1 origin "$SHA"
git -C "$SRC" checkout -q FETCH_HEAD
tc=$(mktemp)
cat > "$tc" <<'TC'
set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_C_COMPILER x86_64-w64-mingw32-gcc)
set(CMAKE_CXX_COMPILER x86_64-w64-mingw32-g++)
set(CMAKE_RC_COMPILER x86_64-w64-mingw32-windres)
set(CMAKE_FIND_ROOT_PATH /usr/x86_64-w64-mingw32)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
TC
cmake -S "$SRC" -B "$BLD" -DCMAKE_TOOLCHAIN_FILE="$tc" -DCMAKE_BUILD_TYPE=Release -DUNITTEST=OFF \
  -DCMAKE_SHARED_LINKER_FLAGS="-static-libgcc -s" > /dev/null
cmake --build "$BLD" --target codec2 -j"$(nproc 2>/dev/null || echo 4)" > /dev/null
rm -f "$tc"
cp "$BLD/src/libcodec2.dll" "$OUT/"
bad=$(x86_64-w64-mingw32-objdump -p "$OUT/libcodec2.dll" | sed -n 's/.*DLL Name: //p' | grep -viE '^(kernel32|msvcrt)\.dll$' || true)
[ -z "$bad" ] || { echo "libcodec2.dll imports $bad" >&2; exit 1; }
exports=$(x86_64-w64-mingw32-objdump -p "$OUT/libcodec2.dll")
for s in codec2_create codec2_destroy codec2_encode codec2_decode codec2_samples_per_frame codec2_bytes_per_frame; do
  printf '%s\n' "$exports" | grep -w "$s" > /dev/null || { echo "libcodec2.dll lacks $s" >&2; exit 1; }
done
git -C "$SRC" archive --format=tar --prefix="codec2-$SHA/" HEAD | gzip -n -9 > "$OUT/codec2-$SHA-source.tar.gz"
cp "$SRC/COPYING" "$OUT/COPYING"
echo "codec2 $SHA for Windows: $OUT/libcodec2.dll"
