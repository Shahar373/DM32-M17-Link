#!/usr/bin/env bash
# The FP3.1 Hebrew-only screens as PNG files (docs/fp31/s3/UX.md). SIMULATION, SYNTHETIC: every name, position and level is
# invented, nothing talks to a radio.
#   tools/radio_ui/fp31_gallery.sh TREE OUT_DIR     TREE: a prepared firmware tree (tests/host/uiSimFp31 is built in it)
set -euo pipefail
tree=${1:?tree} ; out=${2:?output folder}
make -s -C "$tree/tests/host" uiSimFp31 > /dev/null
mkdir -p "$out" ; out=$(cd "$out" && pwd)
base="m17 m17contacts gps:fix m17apps:gps,32.7940,34.9890 m17apps:gpsx,250,4,90,9,3 m17apps:pwr,2,3 m17apps:rgw,4X1ABC"
shot() { ( cd "$tree/tests/host" && ./${SIM:-uiSimFp31} --geom 240x320i10x5 --map D --scale "${SCALE:-1}" --out "$out/$1.png" --script "$base $2" > "$out/.log" ) || { cat "$out/.log"; exit 1; }; rm -f "$out/.log"; }
shot 01_home            "hdset:data dlmode:m17 wait:500 expect:screen=home expect:shows=GPS"
shot 02_menu            "ok expect:screen=hub expect:shows=קשר expect:shows=הודעות expect:shows=מיקום expect:shows=הגדרות"
shot 03_communication   "ok 1 expect:screen=m17n-comm"
shot 04_now             "hdset:data dlmode:m17 ok 1 1 expect:screen=m17n-now expect:shows=מותר"
shot 05_now_feedback    "m17lq:full m17apps:dt1,4X1ABC,85,7420,9,-98,3,own,h,3600 hdset:data dlmode:m17 ok 1 1 expect:screen=m17n-now expect:shows=dBm"
shot 06_messages        "m17apps:msg,4X1ABC,בסדר_73 ok 2 expect:screen=m17a-chats"
shot 07_message_mixed   "m17apps:msg,4X1ABC,נפגש_ב-18:30,_תדר_433.475_MHz ok 2 ok"
shot 08_location        "ok 3 expect:screen=m17t-location"
shot 09_settings        "ok 4 expect:screen=m17n-sys expect:shows=חסימת"
shot 10_tx_blocked      "dlmode:m17 ok 4 2 back back wait:4000 expect:screen=home expect:shows=חסום"
shot 11_menu_tx_blocked "ok 4 2 back wait:4000 expect:screen=hub expect:shows=חסום"
shot 12_diagnostics     "ok 4 5 expect:screen=m17x-diag"
shot 13_radio_settings  "ok 4 1 expect:screen=settings"
shot 14_health          "ok 4 5 4 down down down ok expect:screen=m17a-health"
shot 15_role            "ok 4 3 expect:screen=m17r-role expect:shows=אוטומטי expect:shows=עצמאי"
shot 16_role_gateway    "dlmode:m17 host:up host:attach gw expect:screen=m17r-status expect:shows=מצורף"
echo "fp31 gallery: 16 screens in $out"
# The write gate's prototype (docs/fp31/s3/WRITE_GATE.md), when the tree has it. In no production image
if grep -q "^uiSimFp31Gate" "$tree/tests/host/Makefile"; then
	make -s -C "$tree/tests/host" uiSimFp31Gate > /dev/null
	SIM=uiSimFp31Gate; allow="ok 4 6 down ok"
	shot gate_1_settings  "ok 4 expect:screen=m17n-sys expect:shows=חסומה"
	shot gate_2_closed    "ok 4 6 expect:screen=m17w-gate expect:shows=ביטול"
	shot gate_3_open      "$allow cps:begin cps:block wait:4000 expect:shows=כותב"
	shot gate_4_home      "$allow cps:begin cps:block back back back wait:4000 expect:screen=home expect:shows=כותב"
	shot gate_5_cut_off   "$allow cps:begin cps:block cps:cut wait:4000 expect:screen=m17w-gate"
	shot gate_6_refused   "cps:begin wait:200 expect:screen=home expect:shows=חסומה"
	echo "write gate (prototype): 6 screens"
fi
