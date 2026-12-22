#!/bin/sh
# SPDX-License-Identifier: MIT
# FP2.1 audio research: build the codecs the comparison needs, on this computer only.
#   - Codec 2 (float reference) + c2fx/c2x1600 (the radio's fixed point): the audio lab's existing build_native.sh
#   - the fixed-point MBE codecs of RadioFoundry, at the commit firmware/upstream.lock pins (fetched, not committed)
# Needs git, cmake, a C compiler and network access for the first fetch.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
LAB=$(cd "$HERE/.." && pwd)
ROOT=$(cd "$LAB/../.." && pwd)
. "$ROOT/firmware/upstream.lock"
B=$LAB/build/fp21
mkdir -p "$B"
[ -f "$LAB/build/native/libaudiolab_native.so" ] || "$LAB/build_native.sh"
if [ ! -d "$B/radiofoundry/.git" ]; then git init -q "$B/radiofoundry"; git -C "$B/radiofoundry" remote add origin "$RF_PR_URL"; fi
git -C "$B/radiofoundry" cat-file -e "$RF_PR_SHA^{commit}" 2>/dev/null ||
	git -C "$B/radiofoundry" fetch -q --depth 1 origin "$RF_PR_SHA"
git -C "$B/radiofoundry" -c advice.detachedHead=false checkout -q "$RF_PR_SHA"
C=$B/radiofoundry/core
cc -O2 -std=gnu99 -w -shared -fPIC -DCONFIG_MBE2400=1 -DCONFIG_IMBE=1 -I"$C" -I"$B/radiofoundry/hal" \
	-o "$B/libfp21mbe.so" "$HERE/mbe_shim.c" "$C"/mbe/*.c "$C/fec/golay.c" -lm
echo "built $B/libfp21mbe.so (RadioFoundry $RF_PR_SHA)"
