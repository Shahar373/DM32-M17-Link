#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 22C: build the audio lab's radio fixed-point backend (tools/audio-lab/native, unchanged) into
# research/audio-lab/phase22c/build/native, from the pinned RadioFoundry tree's c2fx (firmware/_work/pr/third_party/c2fx,
# c2fx 1.0.0 d0b42dc) or research/codec2/_work/c2fx. HOST only. Use with AUDIOLAB_NATIVE=<this>/build/native/libaudiolab_native.so
set -eu
D=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$D/../../.." && pwd)
C=${1:-$ROOT/firmware/_work/pr/third_party/c2fx}
[ -f "$C/include/c2fx.h" ] || C=$ROOT/research/codec2/_work/c2fx
[ -f "$C/include/c2fx.h" ] || { echo "c2fx sources not found; run research/codec2/fetch.sh" >&2; exit 1; }
mkdir -p "$D/build/src"
ln -sfn "$C" "$D/build/src/c2fx"
RF=""; [ -f "$ROOT/firmware/_work/pr/core/dsp/miclimit.h" ] && RF="-DAL_RF_TREE=$ROOT/firmware/_work/pr"
# shellcheck disable=SC2086
cmake -S "$ROOT/tools/audio-lab/native" -B "$D/build/native" -DCMAKE_BUILD_TYPE=Release -DAL_SRC="$D/build/src" $RF \
	> "$D/build/native-cmake.log" 2>&1
cmake --build "$D/build/native" -j"$(nproc 2>/dev/null || echo 4)" > "$D/build/native-build.log" 2>&1
echo "built $D/build/native/libaudiolab_native.so"
