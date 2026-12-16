#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
# Phase 25A: isolated evaluation builds of home design E.3 (CONFIG_M17LINK_HOME=6) beside designs D and E.
#
# It BUILDS images only. It never flashes, never writes a radio's flash and never transmits. No profile in
# firmware/scripts/build_profiles.sh changes: each variant here is an existing profile's make variables
# (build_profiles.sh --vars, read-only) with only CONFIG_M17LINK_HOME replaced, built into its own directory
# build/home-e3-<variant> of the pinned tree. The images are not uploaded and not committed.
#
#   tools/home-e3/build_eval.sh [variant ...]     default: every variant below
#   variants: lean-d lean-e lean-e3 exp-e exp-e3 int-d int-e3
#   output:   docs/phase25a/data/build_eval.tsv (variant, profile, home, flash, ram, ui stack free, image sha256)
#             and build/home-e3-<variant>/stack.txt in the tree
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
W=${M17LINK_FW_WORK:-$ROOT/firmware/_work}
TC=$W/toolchain/opt/csky-elf/bin/
SRC=${M17LINK_FW_TREE:-$W/pr}
OUT=${E3_EVAL_OUT:-$ROOT/docs/phase25a/data/build_eval.tsv}
[ -x "${TC}csky-elf-gcc" ] || { echo "run firmware/scripts/fetch_toolchain.sh first" >&2; exit 1; }
[ -d "$SRC" ] || { echo "run firmware/scripts/fetch_radiofoundry.sh first" >&2; exit 1; }
# The tree with our sources and every overlay (1100 included); build_profiles.sh refuses a tree with another set
"$ROOT/firmware/scripts/build_profiles.sh" --prepare >/dev/null

# variant -> profile and home design
profile_of() {
	case "$1" in
	lean-*) echo m17link-lean ;;
	exp-*) echo m17link-experimental ;;
	int-*) echo m17link-integration ;;
	*) echo "unknown variant $1" >&2; exit 2 ;;
	esac
}
home_of() {
	case "$1" in
	*-d) echo 4 ;;
	*-e) echo 5 ;;
	*-e3) echo 6 ;;
	*) echo "unknown variant $1" >&2; exit 2 ;;
	esac
}

[ $# -gt 0 ] || set -- lean-d lean-e lean-e3 exp-e exp-e3 int-d int-e3
mkdir -p "$(dirname "$OUT")"
[ -f "$OUT" ] || printf 'variant\tprofile\thome\tflash\tram\tui_free\timage_sha256\n' > "$OUT"
cd "$SRC"
for v in "$@"; do
	p=$(profile_of "$v")
	h=$(home_of "$v")
	# the profile's own variables (identity stamp included), the home design swapped; nothing else differs
	vars=$("$ROOT/firmware/scripts/build_profiles.sh" --vars "$p" | sed "s/CONFIG_M17LINK_HOME=[0-9]*/CONFIG_M17LINK_HOME=$h/")
	echo "$vars" | grep -q "CONFIG_M17LINK_HOME=$h" || { echo "$v: $p has no home design to swap" >&2; exit 1; }
	b="build/home-e3-$v"
	elf="$b/rfoundry_dm32.elf"
	rm -f "$elf" "$b/rfoundry_dm32.bin"
	echo "=== $v: $p with CONFIG_M17LINK_HOME=$h"
	# shellcheck disable=SC2086
	log=$(make -s BOARD=dm32 BUILD="$b" CSKY_GCC_DIR="$TC" $vars -j"$(nproc)" 2>&1) || { echo "$log" | tail -20; exit 1; }
	echo "$log" | grep -E "FLASH:|RAM:|warning|error" || true
	if echo "$log" | grep -qi "warning"; then echo "$v: the build has warnings" >&2; exit 1; fi
	[ -f "$elf" ] || { echo "$v: no image" >&2; exit 1; }
	# the RX+TX proofs build_profiles.sh makes: the TX guard linked, no RAM-stub entry
	for s in m17link_remote_tx_use m17link_remote_tx_grant m17link_tx_menu_hold m17link_inhibit_clear_allowed; do
		"${TC}csky-elf-nm" "$elf" | grep -q " $s$" || { echo "$v: TX guard $s not linked" >&2; exit 1; }
	done
	if "${TC}csky-elf-nm" "$elf" | grep -q " stub_entry_request$"; then echo "$v: RAM-stub entry linked" >&2; exit 1; fi
	# E.3 is in the image exactly when it was asked for
	has=$("${TC}csky-elf-nm" "$elf" | grep -c " m17l_home_e3_rx$" || true)
	if [ "$h" = 6 ] && [ "$has" = 0 ]; then echo "$v: E.3 not linked" >&2; exit 1; fi
	if [ "$h" != 6 ] && [ "$has" != 0 ]; then echo "$v: E.3 linked into a non-E.3 image" >&2; exit 1; fi
	# shellcheck disable=SC2086
	make -s BOARD=dm32 BUILD="$b" CSKY_GCC_DIR="$TC" $vars stack-check > "$b/stack.txt" 2>&1 || true
	grep -q "every task fits" "$b/stack.txt" || { cat "$b/stack.txt"; echo "$v: stack check failed" >&2; exit 1; }
	ui=$(awk '$1 == "ui" {print $8}' "$b/stack.txt")
	sz=$("${TC}csky-elf-size" -A "$elf")
	flash=$(echo "$log" | sed -n 's/.*FLASH: *\([0-9]*\) B.*/\1/p' | tail -1)
	ram=$(echo "$log" | sed -n 's/.*RAM: *\([0-9]*\) B.*/\1/p' | tail -1)
	sha=$(sha256sum "$b/rfoundry_dm32.bin" | cut -d' ' -f1)
	printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$v" "$p" "$h" "${flash:-?}" "${ram:-?}" "${ui:-?}" "$sha" >> "$OUT"
	echo "$v: flash ${flash:-?} B, RAM ${ram:-?} B, ui stack free ${ui:-?} B"
	: "$sz"
done
echo "results: $OUT"
