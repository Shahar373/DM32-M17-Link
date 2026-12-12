#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the DM32 firmware profiles from the pinned PR 1593 tree and print FLASH/RAM use.
# This only BUILDS images. It never flashes; flashing is a separate operator-approved step
# (docs/development/BUILD_GUIDE.md, section "Hardware gate").
#   firmware/scripts/build_profiles.sh [profile ...]
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
W=${M17LINK_FW_WORK:-$HERE/_work}
TC=$W/toolchain/opt/csky-elf/bin/
SRC=${M17LINK_FW_TREE:-$W/pr}
[ -x "${TC}csky-elf-gcc" ] || { echo "run firmware/scripts/fetch_toolchain.sh first" >&2; exit 1; }
[ -d "$SRC" ] || { echo "run firmware/scripts/fetch_radiofoundry.sh first" >&2; exit 1; }

DAILY="CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n CONFIG_P25=n \
CONFIG_P25_TRUNK=n CONFIG_NXDN=n CONFIG_APRS=n CONFIG_SFR=n CONFIG_HOTSPOT=n CONFIG_SATELLITE_TLE=n CONFIG_ZONE_SHARE=n \
CONFIG_LANG_ES=n"
# profile -> make variables (see firmware/profiles.md)
vars() {
	case "$1" in
	baseline)      echo "CONFIG_M17=n" ;;                                    # PR tree, M17 compiled out
	lab-rx-only)   echo "CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=n CONFIG_DMR_TRUNK=n CONFIG_M17LINK_RX_ONLY=y" ;;
	m17-voice)     echo "CONFIG_M17=y CONFIG_M17_PACKET=n CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n" ;;
	m17-voice-packet) echo "CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n" ;;
	m17-full-exp)  echo "CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=y" ;;
	# Daily: every network service kept (DMR IP gateway, PPP, TCP/IP, HTTP, web control, SNMP, TFTP, mDNS, rig control,
	# CPS, debug link); the operator-approved removals off (firmware/profiles.md); M17 KISS host data path on
	daily)         echo "$DAILY CONFIG_M17LINK_KISS=y" ;;
	daily-rx-only) echo "$DAILY CONFIG_M17LINK_KISS=y CONFIG_M17LINK_RX_ONLY=y" ;;
	daily-no-kiss) echo "$DAILY" ;;                                      # the Daily set alone: the KISS path's cost
	# Daily with APRS kept: keeps KISS over TCP (port 8001) and the APRS-IS gateway, which need the APRS engine
	daily-aprs)    echo "$(echo "$DAILY" | sed 's/CONFIG_APRS=n/CONFIG_APRS=y/') CONFIG_M17LINK_KISS=y" ;;
	*) echo "unknown profile $1" >&2; exit 2 ;;
	esac
}
[ $# -gt 0 ] || set -- baseline lab-rx-only m17-voice m17-voice-packet m17-full-exp daily-no-kiss daily daily-rx-only daily-aprs
# DM32-M17-Link's own sources (TNC, port layer, KISS codec, RadioFoundry bindings) into core/m17link
"$HERE/scripts/sync_tree.sh" "$SRC"
cd "$SRC"
# overlays (firmware/overlays/*.patch) are applied once, idempotently
for o in "$HERE"/overlays/*.patch; do
	if git apply --check "$o" 2>/dev/null; then git apply "$o" && echo "applied $(basename "$o")";
	elif git apply --reverse --check "$o" 2>/dev/null; then :;
	else echo "overlay $(basename "$o") does not apply to $(git rev-parse --short HEAD)" >&2; exit 1; fi
done
for p in "$@"; do
	v=$(vars "$p")
	elf="build/m17link-$p/rfoundry_dm32.elf"
	echo "=== $p: make BOARD=dm32 $v"
	# shellcheck disable=SC2086
	make -s BOARD=dm32 BUILD="build/m17link-$p" CSKY_GCC_DIR="$TC" $v -j"$(nproc)" 2>&1 | grep -E "FLASH:|RAM:|^image |error|warning" || true
	[ -f "$elf" ] || { echo "$p: no image" >&2; exit 1; }
	case "$v" in *CONFIG_M17LINK_RX_ONLY=y*)
		# prove the RX-only build cannot key: the board's tx() must be 'return false' (2 instructions)
		sz=$("${TC}csky-elf-nm" -S "$elf" | awk '$3 == "t" && $4 == "tx" { print $2 }')
		if [ "$sz" = "00000004" ]; then echo "$p: board tx() is a 4-byte stub (movi r0,0; rts): OK"
		else echo "$p: board tx() is not the stub (size '$sz'): DO NOT USE THIS IMAGE" >&2; exit 1; fi
		if "${TC}csky-elf-nm" "$elf" | grep -q " radio_req_m17_packet_send$"; then
			echo "$p: host packet TX path present in an RX-only image: DO NOT USE THIS IMAGE" >&2; exit 1; fi ;;
	esac
	case "$v" in *CONFIG_M17LINK_KISS=y*)
		# the M17 KISS TNC must be linked into the image, not just compiled
		for s in m17link_host_start m17_tnc_host_bytes m17l_port_output m17link_tap_packet m17link_tap_stream; do
			"${TC}csky-elf-nm" "$elf" | grep -q " $s$" || { echo "$p: $s not linked" >&2; exit 1; }
		done
		echo "$p: M17 KISS TNC linked into the image: OK" ;;
	esac
	sha256sum "build/m17link-$p/rfoundry_dm32.bin" | sed "s|build/m17link-$p/||;s|^|$p: sha256 |"
done
