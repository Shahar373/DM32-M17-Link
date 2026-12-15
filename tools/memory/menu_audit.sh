#!/bin/sh
# SPDX-License-Identifier: MIT
# Walk the radio's menus in RadioFoundry's UI simulator (tests/host/m17lMenuAudit, Session 3) for the integration,
# lean, lean-net and experimental feature sets, and run its navigation checks (--check: Back one level up, no dead-end
# Tools row, Hub 8 opens M17 messages, nothing reached through # asks for a transmission, a send or a codeplug write).
# The walk follows OK and # (Phase 16.4, IR-19A-6): with Messenger V2 (experimental only, as in the firmware
# profiles) it reaches the Chats. The simulator is built with the same top-level switches as each firmware profile
# (config.h derives the rest, as config/features.mk does). Writes OUT/menu-<profile>.txt and OUT/menu-<profile>-check.txt
# and prints the screen counts. Host only: no radio, no RF.
#   tools/memory/menu_audit.sh [OUT]          (default firmware/_work/memory/menus)
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
T=${M17LINK_FW_TREE:-$ROOT/firmware/_work/pr}/tests/host
OUT=${1:-$ROOT/firmware/_work/memory/menus}
mkdir -p "$OUT"
DM32="-UCONFIG_SATELLITE_TLE -DCONFIG_SATELLITE_TLE=0 -DCONFIG_APRS=0 -DCONFIG_SFR=0 -DCONFIG_HOTSPOT=0 -DCONFIG_ZONE_SHARE=0 \
-DCONFIG_USB=0 -DCONFIG_USB_NETWORK=0 -DCONFIG_HOSTLINK=1 -DCONFIG_LANG_ES=0 -DCONFIG_DMR_TRUNK=0 -DCONFIG_P25=0 -DCONFIG_P25_TRUNK=0 \
-DCONFIG_NXDN=0 -DCONFIG_VIBRATE=0 -DCONFIG_LANG_HE=1"
NET="-DCONFIG_NET_PPP=1 -DCONFIG_DMR_IP_GATEWAY=1"
DMRX="-DCONFIG_DMR_SMS=0 -DCONFIG_DMR_GPS=0 -DCONFIG_DMR_LRRP=0 -DCONFIG_DMR_ARS=0 -DCONFIG_DMR_SIGNALING=0 -DCONFIG_DMR_ROAMING=0 \
-DCONFIG_DMR_PRIVACY=0 -DCONFIG_DMR_AES=0 -DCONFIG_DMR_TALKER_ALIAS=0 -DCONFIG_IDDB_COMPACT=0"
# the M17Link UI switches the Makefile turns on are switched off by a later -U/-D (gcc applies them in order)
NOSCOPE="-UCONFIG_M17LINK_SCOPE -DCONFIG_M17LINK_SCOPE=0 -UM17L_APPS_SCOPE -DM17L_APPS_SCOPE=0"
NOALL="-UCONFIG_M17LINK_INBOX_ALL -DCONFIG_M17LINK_INBOX_ALL=0"
LEAN="$DM32 -DCONFIG_NET_PPP=0 -DCONFIG_DMR_IP_GATEWAY=0 -DCONFIG_DMR_UDP_COMPRESS=0 $DMRX $NOSCOPE $NOALL"
LEANNET="$DM32 $NET -DCONFIG_NET_WEBCTL=0 -DCONFIG_NET_RIGCTL=0 -DCONFIG_SNMP=0 -DCONFIG_TFTP=0 -DCONFIG_MDNS=0 \
-DCONFIG_DMR_CONTROL_STATION=0 -DCONFIG_DMR_UDP_COMPRESS=0 $DMRX $NOSCOPE $NOALL"
for p in integration lean lean-net experimental; do
	# Messenger V2 (CONFIG_M17LINK_MSG_V2) is on in m17link-experimental only (build_profiles.sh); the simulator's
	# Makefile defaults it on, so the other three set it off. A tree prepared before overlay 0900 ignores the variable.
	v2=0
	case $p in integration) f="$DM32 $NET" ;; lean) f=$LEAN ;; lean-net) f=$LEANNET ;; experimental) f="$DM32 $NET"; v2=1 ;; esac
	# m17link-integration: home design D, minimal start-up screen, every Messages addition (M17L_EXTRAS)
	make -s -C "$T" -B m17lMenuAudit M17L_HOME=4 M17L_SPLASH_MIN=1 M17L_EXTRAS=1 M17L_MSG_V2=$v2 M17L_DM32="$f" >/dev/null
	cp "$T/m17lMenuAudit" "$OUT/m17lMenuAudit-$p"
	"$OUT/m17lMenuAudit-$p" 6 > "$OUT/menu-$p.txt"
	rc=0; "$OUT/m17lMenuAudit-$p" --check > "$OUT/menu-$p-check.txt" || rc=$?
	echo "$p: $(tail -1 "$OUT/menu-$p.txt" | sed 's/# //'); check: $(tail -1 "$OUT/menu-$p-check.txt" | sed 's/# //') (exit $rc)"
done
rm -f "$T/m17lMenuAudit"
# the numbers the reports read (tools/memory/make_reports.py)
python3 - "$OUT" <<'PY'
import json, re, sys
out = sys.argv[1]
res = {}
for p in ("integration", "lean", "lean-net", "experimental"):
	walk = open(f"{out}/menu-{p}.txt", errors="replace").read().splitlines()
	check = open(f"{out}/menu-{p}-check.txt", errors="replace").read().splitlines()
	ctx = re.search(r"\((\d+) reached through #, (\d+) external", walk[-1])
	res[p] = {"screens": int(re.search(r"(\d+) screens", walk[-1]).group(1)),
	          "hash_screens": int(ctx.group(1)) if ctx else None,
	          "external_refused": int(ctx.group(2)) if ctx else None,
	          "chats": any("[m17a-chats]" in l for l in walk),
	          "na_rows": sum("not in this build" in l.lower() for l in walk),
	          "check": check[-1].lstrip("# ")}
json.dump(res, open(f"{out}/summary.json", "w"), indent=1)
PY
