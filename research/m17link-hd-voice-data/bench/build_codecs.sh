#!/bin/sh
# SPDX-License-Identifier: MIT
# Builds the extra comparison codecs on this computer only: opencore-amr (Apache-2.0), Speex and Opus (BSD). Fetched, never committed.
# Codec 2, c2fx and the MBE codecs come from the existing tools/audio-lab/fp21/build.sh.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd); W=$HERE/_work/codecs; mkdir -p "$W"; cd "$W"
get() { [ -f "$2" ] || curl -fsSL -o "$2" "$1"; echo "$3  $2" | sha256sum -c -; tar xzf "$2"; }
get https://downloads.xiph.org/releases/speex/speex-1.2.1.tar.gz speex.tgz 4b44d4f2b38a370a2d98a78329fefc56a0cf93d1c1be70029217baae6628feea
get https://downloads.xiph.org/releases/opus/opus-1.5.2.tar.gz opus.tgz 65c1d2f78b9f2fb20082c38cbe47c951ad5839345876e46941612ee87f9a7ce1
get https://deb.debian.org/debian/pool/main/o/opencore-amr/opencore-amr_0.1.6.orig.tar.gz amr.tgz 483eb4061088e2b34b358e47540b5d495a96cd468e361050fae615b1809dc4a1
(cd speex-1.2.1 && ./configure -q --disable-static --disable-float-api --enable-fixed-point --disable-vbr >/dev/null && make -s -j4 >/dev/null 2>&1; cp libspeex/.libs/libspeex.so "$W/")
(cd opus-1.5.2 && ./configure -q --disable-static --enable-fixed-point --disable-float-api --disable-doc --disable-extra-programs >/dev/null && make -s -j4 >/dev/null 2>&1; cp .libs/libopus.so "$W/")
(cd opencore-amr-0.1.6 && ./configure -q --disable-static >/dev/null && make -s -j4 >/dev/null 2>&1; cp amrnb/.libs/libopencore-amrnb.so "$W/")
ls -la "$W"/*.so
