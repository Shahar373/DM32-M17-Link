#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 22A: build the OPTIONAL native backend of the audio lab (radio fixed-point codecs c2fx 3200 + c2x1600, and the
# pinned reference Codec 2) into tools/audio-lab/build/. Developer step: the lab works without it (pycodec2 backend).
# Fetches the pinned sources with the existing research/codec2/fetch.sh. Never flashes, never touches a device.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
W=${C2R_WORK:-$ROOT/research/codec2/_work}
B=$HERE/build
[ -d "$W/c2fx/src" ] && [ -d "$W/codec2/src" ] || C2R_WORK="$W" "$ROOT/research/codec2/fetch.sh"
mkdir -p "$B"
J=$(nproc 2>/dev/null || echo 4)
if [ "${AL_NO_REF:-0}" != 1 ]; then
	cmake -S "$W/codec2" -B "$B/codec2" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DUNITTEST=OFF \
		-DCMAKE_POSITION_INDEPENDENT_CODE=ON > "$B/codec2-cmake.log" 2>&1
	cmake --build "$B/codec2" --target codec2 -j"$J" > "$B/codec2-build.log" 2>&1
	LIB=$(find "$B/codec2" -name libcodec2.a | head -1)
	mkdir -p "$B/ref-inc/codec2"
	cp "$W/codec2/src/codec2.h" "$B/ref-inc/codec2/"
	[ -f "$B/codec2/codec2/version.h" ] && cp "$B/codec2/codec2/version.h" "$B/ref-inc/codec2/" || true
	REF="-DAL_REF_LIB=$LIB -DAL_REF_INC=$B/ref-inc"
else
	REF=""
fi
# shellcheck disable=SC2086
RF=""
# Phase 22B: a RadioFoundry tree (firmware/_work/pr, or AUDIOLAB_RF_TREE) adds the upstream mic DSP reference library
RFT=${AUDIOLAB_RF_TREE:-$ROOT/firmware/_work/pr}
[ -f "$RFT/core/dsp/miclimit.h" ] || RFT=$HERE/build/rf
[ -f "$RFT/core/dsp/miclimit.h" ] && RF="-DAL_RF_TREE=$RFT"
cmake -S "$HERE/native" -B "$B/native" -DCMAKE_BUILD_TYPE=Release -DAL_SRC="$W" $REF $RF > "$B/native-cmake.log" 2>&1
cmake --build "$B/native" -j"$J" > "$B/native-build.log" 2>&1
echo "built: $(ls "$B"/native/lib*.so "$B"/native/lib*.dll "$B"/native/al_bench 2>/dev/null | tr '\n' ' ')"
echo "codec2 ref: $(git -C "$W/codec2" log -1 --format=%h 2>/dev/null)  c2fx: $(git -C "$W/c2fx" log -1 --format=%h 2>/dev/null)"
