#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
# Session 3 screenshot gallery: renders the DM32 radio UI in the host simulator, before and after the Session 3
# overlays (0200 Hebrew, 0201 home layouts, 0202 menus), and writes docs/development/ui-previews/session3/.
# Every picture comes from the radio's own UI code built for the host with the DM32 daily feature set; none is drawn
# by hand. Needs a RadioFoundry tree with the overlays applied (firmware/scripts/build_profiles.sh does that).
#   tools/radio_ui/session3_gallery.sh [RF_TREE]     default firmware/_work/pr
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
RF=${1:-$ROOT/firmware/_work/pr}
OUT=$ROOT/docs/development/ui-previews/session3
H=$RF/tests/host
mkdir -p "$OUT" "$H/out/s3"
build() {	# name, make variables
	n=$1; shift
	make -s -C "$H" -B uiSimDM32 "$@" >/dev/null
	mv "$H/uiSimDM32" "$H/out/s3/$n"
}
build before M17L_MENU=0 M17L_HOME=0 M17L_HEBREW=0 M17L_SPLASH=0
build after
build homeA M17L_HOME=1
build homeB M17L_HOME=2
build homeRF M17L_HOME=0
shot() {	# binary, png name, script
	"$H/out/s3/$1" --geom 240x320 --map K --scale 1 --script "$3" --out "$OUT/$2.png" >/dev/null
}
M17="m17 dlmode:m17 m17tx:3,M17-M17_A"
FM="down"
MSGS="m17apps:msg,4X1ABC,הגעתי_לנקודה,_ממתין_ליד_השער m17apps:sms,4Z5XYZ,Meeting_at_08:30_(גבעה_3) m17apps:msg,4X1ABC,סוללה_85%_ומיקום_נשלח"
# before / after pairs
shot before before_hub "ok";                 shot after after_hub "ok"
shot before before_tools "ok 6";             shot after after_tools "ok 6"
shot before before_m17 "ok 6 0";             shot after after_m17 "ok 6 0"
shot before before_msgs "ok 6 0 ok";         shot after after_msgs "ok 8"
shot before before_write "ok 6 0 ok ok";     shot after after_write "ok 8 ok"
shot before before_quick "ok 6 0 ok down ok"; shot after after_quick "ok 8 down ok"
shot before before_inbox "$MSGS ok 6 0 ok";  shot after after_inbox "$MSGS ok 8"
shot before before_read "$MSGS ok 6 0 ok down down down down down ok"; shot after after_read "$MSGS ok 8 down down down down down ok"
shot before before_home_m17 "$M17";         shot after after_home_m17 "$M17"
shot before before_home_fm "$FM";           shot after after_home_fm "$FM"
# the three home designs and RadioFoundry's own
for d in homeA homeB after homeRF; do shot $d "home_${d}_m17" "$M17"; shot $d "home_${d}_fm" "$FM"; done
# the start-up screen (overlay 0203)
shot before before_splash "splash";          shot after after_splash "splash"
python3 "$ROOT/tools/radio_ui/session3_gallery_html.py" "$OUT"
echo "gallery in $OUT"
