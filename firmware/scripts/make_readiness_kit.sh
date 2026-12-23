#!/bin/sh
# SPDX-License-Identifier: MIT
# Collect the hardware readiness kit from images built by build_profiles.sh. It only COPIES files: nothing is flashed,
# no radio is opened, nothing is sent anywhere. docs/hardware/READINESS_KIT.md says how the kit is used.
#   firmware/scripts/make_readiness_kit.sh [profile ...]     (default: every profile that was built)
# Output: build/readiness-kit/ and build/readiness-kit.zip:
#   images/<profile>/rfoundry_dm32.bin (+ .map, print-config.txt)    application images, codec NOT merged
#   SHA256SUMS.txt                                                    of every file in the kit
#   REVISIONS.txt                                                     what the images were built from
#   docs/                                                             the checklists and install guides
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
ROOT=$(cd "$HERE/.." && pwd)
W=${M17LINK_FW_WORK:-$HERE/_work}
SRC=${M17LINK_FW_TREE:-$W/pr}
TC=$W/toolchain/opt/csky-elf/bin/
OUT=${OUT_DIR:-$ROOT/build/readiness-kit}
. "$HERE/upstream.lock"

asked=$#
want="$(echo "$RF_PR_SHA" | cut -c1-8)-dirty $(git -C "$ROOT" log -1 --format=%ct HEAD) fork Shahar373/DM32-M17-Link"
profiles=${*:-"baseline lab-rx-only m17-voice m17-voice-packet m17-full-exp daily-no-kiss daily daily-rx-only daily-aprs daily-rx-only-novoice"}
rm -rf "$OUT"
mkdir -p "$OUT/images" "$OUT/docs"
for p in $profiles; do
	b="$SRC/build/m17link-$p"
	if [ ! -f "$b/rfoundry_dm32.bin" ]; then
		[ "$asked" -eq 0 ] || { echo "error: $p was asked for and is not built (run build_profiles.sh $p)" >&2; exit 1; }
		echo "skip $p: not built (run build_profiles.sh $p)" >&2
		continue
	fi
	# REVISIONS.txt below names HEAD, so the image must be HEAD's: RadioFoundry's pin, this commit's time and this repository are in the
	# build's identity, and the pin and the repository in the image itself
	is=$(tr -s ' ' < "$b/version" 2>/dev/null | head -1 | cut -d' ' -f1-4 || true)
	if [ "$is" != "$want" ] || ! grep -aq "${want%% *}" "$b/rfoundry_dm32.bin" || ! grep -aq "${want##* }" "$b/rfoundry_dm32.bin"; then
		echo "error: the image of $p was not built from this commit (its identity: ${is:-none}; wanted: $want)" >&2
		exit 1
	fi
	mkdir -p "$OUT/images/$p"
	cp "$b/rfoundry_dm32.bin" "$OUT/images/$p/"
	[ -f "$b/rfoundry_dm32.map" ] && cp "$b/rfoundry_dm32.map" "$OUT/images/$p/"
done
# print-config per profile: BUILD_LOG=<build_profiles.sh output> reuses the exact make variables of each build
if [ -n "${BUILD_LOG:-}" ] && [ -f "$BUILD_LOG" ]; then
	for p in $profiles; do
		[ -d "$OUT/images/$p" ] || continue
		vars=$(sed -n "s/^=== $p: make BOARD=dm32 //p" "$BUILD_LOG")
		(cd "$SRC" && make -s BOARD=dm32 CSKY_GCC_DIR="$TC" $vars print-config) > "$OUT/images/$p/print-config.txt" 2>/dev/null || true
	done
fi
for f in docs/hardware/READINESS_KIT.md docs/hardware/HARDWARE_PROFILE.md docs/development/REGRESSION.md \
	docs/install/WINDOWS.md docs/install/ONAIR.md firmware/profiles.md firmware/RESOURCE_REPORT.md \
	docs/ui-ux/FIRMWARE_UI.md captures/synthetic/MANIFEST.md; do
	[ -f "$ROOT/$f" ] && cp "$ROOT/$f" "$OUT/docs/"
done
{
	echo "DM32-M17-Link readiness kit. Built images only: never flashed by this kit or by CI."
	echo "dm32-m17-link commit: $(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo unknown)$(git -C "$ROOT" diff --quiet 2>/dev/null || echo ' (uncommitted changes)')"
	echo "RadioFoundry PR $RF_PR head: $RF_PR_SHA ($RF_PR_URL $RF_PR_BRANCH)"
	echo "RadioFoundry main reference: $RF_MAIN_SHA"
	for o in "$HERE"/overlays/*.patch; do echo "overlay $(basename "$o"): sha256 $(sha256sum "$o" | cut -d' ' -f1)"; done
	echo "toolchain: $CSKY_IMAGE (layer sha256 $CSKY_LAYER_SHA256), csky-elf-gcc $CSKY_GCC_VERSION"
	echo "the DMR codec slot is NOT in these images: hrc7000_codec.py / dm32_migrate.py merge it from the operator's own stock DM32 firmware file (--codec-from)"
} > "$OUT/REVISIONS.txt"
(cd "$OUT" && find . -type f ! -name SHA256SUMS.txt | sed 's|^\./||' | LC_ALL=C sort | while read -r f; do sha256sum "$f"; done \
	> SHA256SUMS.txt)
rm -f "$OUT.zip"
(cd "$(dirname "$OUT")" && python3 -c "
import os, sys, zipfile
z = zipfile.ZipFile(sys.argv[1] + '.zip', 'w', zipfile.ZIP_DEFLATED)
for d, _, fs in sorted(os.walk(sys.argv[1])):
    for f in sorted(fs):
        z.write(os.path.join(d, f))
" "$(basename "$OUT")")
echo "$OUT.zip"
grep 'rfoundry_dm32.bin' "$OUT/SHA256SUMS.txt"
