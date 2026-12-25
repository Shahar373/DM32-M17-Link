#!/bin/sh
# SPDX-License-Identifier: MIT
# Copy DM32-M17-Link's own firmware sources into a RadioFoundry tree (single source of truth in this repository):
#   host/kiss            -> core/m17link/kiss.[ch]           (KISS codec, M17Link control extension)
#   firmware/host_interface -> core/m17link/m17_tnc.[ch], m17link_port.[ch], m17link_role.[ch], m17link_autorole.[ch]   (TNC, port layer, device role, automatic role; host-tested here)
#   firmware/rf_tree     -> the tree as is                    (RadioFoundry bindings)
#   firmware/apps        -> m17link_apps/m17l_*.[ch]           (messenger, link tester, scope; built only with CONFIG_M17LINK_APPS)
#   tools/audio-lab/native/adiag -> m17link_apps/m17l_adiag.[ch] (Phase 22C engine; compiled only with CONFIG_M17LINK_AUDIO_TEST >= 2)
#   research/codec2/c2x1600 -> m17link_codec/c2x1600{,_env}.[ch] (Codec 2 1600 on c2fx; built only with CONFIG_M17LINK_C2_1600)
#   hddata/c             -> core/m17hd/hdmin/m17l_hdmin.[ch]  (HD DATA receiver; compiled only with CONFIG_M17LINK_HD_DATA)
#   firmware/scripts/sync_tree.sh [tree]
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
ROOT=$(cd "$HERE/.." && pwd)
DST=${1:-${M17LINK_FW_TREE:-$HERE/_work/pr}}
mkdir -p "$DST/core/m17link"
cp "$ROOT/host/kiss/src/kiss.c" "$DST/core/m17link/kiss.c"
cp "$ROOT/host/kiss/include/m17link/kiss.h" "$DST/core/m17link/kiss.h"
for f in m17_tnc.c m17_tnc.h m17link_port.c m17link_port.h m17link_role.c m17link_role.h m17link_autorole.c m17link_autorole.h; do cp "$HERE/host_interface/$f" "$DST/core/m17link/$f"; done
mkdir -p "$DST/m17link_codec"
for f in c2x1600.c c2x1600.h c2x1600_env.c c2x1600_env.h; do cp "$ROOT/research/codec2/c2x1600/$f" "$DST/m17link_codec/$f"; done
mkdir -p "$DST/m17link_apps"
for f in "$HERE"/apps/m17l_*.c "$HERE"/apps/m17l_*.h; do cp "$f" "$DST/m17link_apps/"; done
# Phase 22C: the audio diagnostic engine (canonical in the audio lab), used by the Audio Test (CONFIG_M17LINK_AUDIO_TEST)
for f in m17l_adiag.c m17l_adiag.h; do cp "$ROOT/tools/audio-lab/native/adiag/$f" "$DST/m17link_apps/$f"; done
(cd "$HERE/rf_tree" && find . -type f) | while read -r f; do mkdir -p "$DST/$(dirname "$f")"; cp "$HERE/rf_tree/$f" "$DST/$f"; done
# FP3 laboratory: the bounded HD DATA receiver of the host tests, included by core/m17hd/m17hd_data.c (a directory of its own: not compiled by itself)
mkdir -p "$DST/core/m17hd/hdmin"
for f in m17l_hdmin.c m17l_hdmin.h; do cp "$ROOT/hddata/c/$f" "$DST/core/m17hd/hdmin/$f"; done
echo "synced DM32-M17-Link sources into $DST"
