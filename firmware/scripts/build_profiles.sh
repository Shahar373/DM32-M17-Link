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

# profile -> make variables (see firmware/profiles.md)
vars() {
	case "$1" in
	baseline)      echo "CONFIG_M17=n" ;;                                    # PR tree, M17 compiled out
	lab-rx-only)   echo "CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=n CONFIG_DMR_TRUNK=n CONFIG_M17LINK_RX_ONLY=y" ;;
	m17-voice)     echo "CONFIG_M17=y CONFIG_M17_PACKET=n CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n" ;;
	m17-voice-packet) echo "CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=n" ;;
	m17-full-exp)  echo "CONFIG_M17=y CONFIG_M17_PACKET=y CONFIG_M17_VOICE=y CONFIG_M17_STATIC_CODEC=y CONFIG_DMR_TRUNK=y" ;;
	*) echo "unknown profile $1" >&2; exit 2 ;;
	esac
}
[ $# -gt 0 ] || set -- baseline lab-rx-only m17-voice m17-voice-packet m17-full-exp
cd "$SRC"
# overlays (firmware/overlays/*.patch) are applied once, idempotently
for o in "$HERE"/overlays/*.patch; do
	if git apply --check "$o" 2>/dev/null; then git apply "$o" && echo "applied $(basename "$o")";
	elif git apply --reverse --check "$o" 2>/dev/null; then :;
	else echo "overlay $(basename "$o") does not apply to $(git rev-parse --short HEAD)" >&2; exit 1; fi
done
for p in "$@"; do
	v=$(vars "$p")
	echo "=== $p: make BOARD=dm32 $v"
	if [ "$p" = lab-rx-only ]; then
		# prove the RX-only build cannot key: the board's tx() must be 'return false' (2 instructions)
		elf="build/m17link-$p/rfoundry_dm32.elf"
	fi
	# shellcheck disable=SC2086
	make -s BOARD=dm32 BUILD="build/m17link-$p" CSKY_GCC_DIR="$TC" $v -j"$(nproc)" 2>&1 | grep -E "FLASH:|RAM:|^image |error" || true
	if [ "$p" = lab-rx-only ]; then
		sz=$("${TC}csky-elf-nm" -S "$elf" | awk '$3 == "t" && $4 == "tx" { print $2 }')
		if [ "$sz" = "00000004" ]; then echo "lab-rx-only: board tx() is a 4-byte stub (movi r0,0; rts): OK"
		else echo "lab-rx-only: board tx() is not the stub (size '$sz'): DO NOT USE THIS IMAGE" >&2; exit 1; fi
	fi
done
