#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 22B: fetch, read-only, the parts of the pinned RadioFoundry tree the lab uses for reference: the UI fonts
# (core/ui/fonts, for the 240x320 Audio Test screens) and the mic DSP headers (core/dsp/hpf1.h, miclimit.h, to check the
# lab's Python ports). Sparse, blob-filtered, at the SHA in firmware/upstream.lock, into tools/audio-lab/build/rf
# (git-ignored). Nothing is copied into the repository, built for a radio or flashed.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
. "$ROOT/firmware/upstream.lock"
D=${AUDIOLAB_RF_TREE:-$HERE/build/rf}
if [ -f "$D/core/ui/fonts/jbmono_8x16.inc" ] && [ -f "$D/core/dsp/miclimit.h" ]; then echo "present: $D"; exit 0; fi
mkdir -p "$D"
[ -d "$D/.git" ] || { git init -q "$D"; git -C "$D" remote add origin "$RF_PR_URL"; }
git -C "$D" config core.sparseCheckout true
printf 'core/ui/fonts/\ncore/ui/font.h\ncore/dsp/\ncore/m17/m17Voice.h\ncore/radio/mic_gain.h\nLICENSE\n' > "$D/.git/info/sparse-checkout"
git -C "$D" fetch -q --depth 1 --filter=blob:none origin "$RF_PR_SHA"
git -C "$D" checkout -q --detach FETCH_HEAD
echo "RadioFoundry reference at $(git -C "$D" log -1 --format=%h) in $D"
