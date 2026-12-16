#!/bin/sh
# Phase 25.1: standalone C-SKY object sizes of modules that are NOT linked into any image (storage 18B, the 19B
# storage adapter, the 22B audio diagnostics). Compiles each file alone with the pinned toolchain and prints
# `size` output as JSON lines. These are object sizes, not linked costs: a linked cost also depends on what the
# linker keeps, the callers, and library code (BUILD, not linked).
#
#   tools/phase25_1/standalone_sizes.sh [toolchain-bin-dir]  (default: $M17LINK_FW_WORK/toolchain/opt/csky-elf/bin)
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TC=${1:-${M17LINK_FW_WORK:-$ROOT/firmware/_work}/toolchain/opt/csky-elf/bin}
CC=$TC/csky-elf-gcc
SIZE=$TC/csky-elf-size
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
BASE="-mcpu=ck803s -std=c11 -ffunction-sections -fdata-sections -DM17S_MAX_SECTORS=64"
INC="-I$ROOT/firmware/apps -I$ROOT/research/storage/lib -I$ROOT/research/storage/integration -I$ROOT/tools/messenger-simulator/storage_adapter -I$ROOT/tools/audio-lab/native/adiag -I$ROOT/research/codec2/_work/c2fx/include -I$ROOT/research/codec2/c2x1600"
one() { # name file opt extra
  "$CC" $BASE $3 $INC $4 -c "$2" -o "$T/o.o"
  "$SIZE" "$T/o.o" | awk -v n="$1" -v o="$3" 'NR==2{printf "{\"module\":\"%s\",\"opt\":\"%s\",\"text\":%d,\"data\":%d,\"bss\":%d}\n",n,o,$1,$2,$3}'
}
"$CC" --version | head -1 >&2
for o in -Os -O2; do
  one m17s.c "$ROOT/research/storage/lib/m17s.c" $o ""
  one m17s_model.c "$ROOT/research/storage/lib/m17s_model.c" $o ""
  one m17a.c "$ROOT/research/storage/integration/m17a.c" $o ""
  one m17l_m17m.c "$ROOT/tools/messenger-simulator/storage_adapter/m17l_m17m.c" $o ""
  # adiag includes c2fx.h, which tools/scripts/build_codec2.sh generates under research/codec2/_work
  [ -f "$ROOT/research/codec2/_work/c2fx/include/c2fx.h" ] || { echo "skip m17l_adiag.c: run tools/scripts/build_codec2.sh" >&2; continue; }
  one m17l_adiag.c "$ROOT/tools/audio-lab/native/adiag/m17l_adiag.c" $o "-DM17L_AUDIO_DIAG=1"
done
