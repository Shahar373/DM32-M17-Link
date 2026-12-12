#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 5A research: build the host bench (reference Codec 2 static, c2fx, the c2x1600 prototype) in _work.
# Local research tool only: the binary links LGPL-2.1 Codec 2 statically and is never distributed.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
W=${C2R_WORK:-$HERE/_work}
[ -d "$W/c2fx/src" ] && [ -d "$W/codec2/src" ] || "$HERE/fetch.sh"
J=$(nproc 2>/dev/null || echo 4)
cmake -S "$W/codec2" -B "$W/codec2-build" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DUNITTEST=OFF \
	-DCMAKE_INSTALL_PREFIX="$W/codec2-inst" > /dev/null
cmake --build "$W/codec2-build" --target codec2 -j"$J" > /dev/null
cmake --install "$W/codec2-build" > /dev/null 2>&1 || true
LIB=$(find "$W/codec2-build" -name libcodec2.a | head -1)
mkdir -p "$W/codec2-inst/include/codec2"
cp "$W/codec2/src/codec2.h" "$W/codec2-inst/include/codec2/"
[ -f "$W/codec2-build/codec2/version.h" ] && cp "$W/codec2-build/codec2/version.h" "$W/codec2-inst/include/codec2/" || true
C=$W/c2fx
SRCS=$(cd "$C" && make -s -f - print <<'MK'
include c2fx.mk
print:
	@echo $(C2FX_SRCS_DECODER) $(C2FX_SRCS_ENCODER) $(C2FX_SRCS_DSP)
MK
)
mkdir -p "$W/host"
CFL="-O2 -std=c99 -D_POSIX_C_SOURCE=199309L -Wall -Wextra -I$C/include -I$C/src -I$C/src/dsp -I$C/src/tables -I$HERE/c2x1600"
# shellcheck disable=SC2086
cc $CFL -o "$W/host/c2bench" "$HERE/bench/c2bench.c" "$HERE/c2x1600/c2x1600.c" "$HERE/c2x1600/c2x1600_env.c" \
	$(for s in $SRCS; do echo "$C/$s"; done) -I"$W/codec2-inst/include" "$LIB" -lm
# shellcheck disable=SC2086
cc $CFL -o "$W/host/test_c2x1600" "$HERE/bench/test_c2x1600.c" "$HERE/c2x1600/c2x1600.c" "$HERE/c2x1600/c2x1600_env.c" \
	$(for s in $SRCS; do echo "$C/$s"; done) -lm
if [ "${SANITIZE:-0}" = 1 ]; then
	# shellcheck disable=SC2086
	cc $CFL -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all -o "$W/host/test_c2x1600_san" \
		"$HERE/bench/test_c2x1600.c" "$HERE/c2x1600/c2x1600.c" "$HERE/c2x1600/c2x1600_env.c" $(for s in $SRCS; do echo "$C/$s"; done) -lm
fi
echo "built $W/host/c2bench and $W/host/test_c2x1600 (run: test_c2x1600 $W/codec2)"
