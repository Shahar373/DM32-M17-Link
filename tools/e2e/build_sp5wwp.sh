#!/bin/sh
# SPDX-License-Identifier: MIT
# Needs git, gcc, make and libsndfile (libsndfile1-dev). Fetch and build SP5WWP's M17 tools (GPL-2.0) at pinned commits, OUTSIDE this repository, for the independent
# end-to-end test (tests/e2e) and the cross-check (tools/crosscheck). Nothing of them is copied into M17Link.
#   build_sp5wwp.sh DIR      -> DIR/M17_Implementations/SP5WWP with m17-decoder-sym, m17-coder-sym, m17-packet-*
set -eu
D=${1:?usage: build_sp5wwp.sh DIR}
LIBM17=c749bb409c624baf3c189156c1c930630e981db1
IMPL=92630c350573ee80d4c47888b0e15b53e9e41110
mkdir -p "$D"; cd "$D"; D=$(pwd)
[ -d libm17 ] || git clone -q https://github.com/M17-Project/libm17.git
git -C libm17 checkout -q "$LIBM17"
[ -d M17_Implementations ] || git clone -q https://github.com/M17-Project/M17_Implementations.git
git -C M17_Implementations checkout -q "$IMPL"
git -C M17_Implementations submodule update -q --init --recursive
make -s -C libm17 libm17.so >/dev/null 2>&1 || make -s -C libm17 >/dev/null
L="-I$D/libm17 -L$D/libm17 -Wl,-rpath,$D/libm17"
cd M17_Implementations/SP5WWP
for t in m17-decoder/m17-decoder-sym m17-coder/m17-coder-sym; do
	s=$(basename "$t")
	(cd "$(dirname "$t")" && gcc -O2 -w "$s.c" ../../micro-ecc/uECC.c ../../tinier-aes/aes.c ../../m17sig/m17sig.c \
		../../sha-2/sha-256.c -I../../sha-2 $L -o "$s" -lm -lm17)
done
for s in m17-packet-encode m17-packet-decode; do
	(cd m17-packet && gcc -O2 -w "$s.c" $L -o "$s" -lm -lm17 -lsndfile)
done
echo "SP5WWP tools built in $D/M17_Implementations/SP5WWP (libm17 $LIBM17, M17_Implementations $IMPL)"
