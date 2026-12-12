#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 5A research: fetch the two codecs being compared, at pinned commits, into research/codec2/_work (git-ignored).
# Nothing fetched here is committed or shipped. c2fx is MIT (its 3200 grid values come from Codec 2, see
# docs/development/CODEC2_NATIVE_RESEARCH.md); Codec 2 is LGPL-2.1 and is used here as the reference only.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
W=${C2R_WORK:-$HERE/_work}
C2FX_URL=https://github.com/pskillen/c2fx.git
C2FX_SHA=d0b42dc98ce030b88d37a3b0f25862b6daa6e848      # 1.0.0, the commit RadioFoundry 56417e3e pins
CODEC2_URL=https://github.com/drowe67/codec2
CODEC2_SHA=c7d739e5d3b1f3dd90a5324c20e016715c204865    # the reference M17Link's host tools load
mkdir -p "$W"
get() { # url sha dir
	if [ ! -d "$W/$3/.git" ]; then git init -q "$W/$3"; git -C "$W/$3" remote add origin "$1"; fi
	git -C "$W/$3" cat-file -e "$2^{commit}" 2>/dev/null || git -C "$W/$3" fetch -q --depth 1 origin "$2"
	git -C "$W/$3" checkout -q --detach "$2"
	echo "$3: $(git -C "$W/$3" log -1 --format='%h %cs %s')"
}
get "$C2FX_URL" "$C2FX_SHA" c2fx
get "$CODEC2_URL" "$CODEC2_SHA" codec2
