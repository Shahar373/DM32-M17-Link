#!/bin/sh
# SPDX-License-Identifier: MIT
# Prepare LGPL-2.1 section 6 relinking material for a built image (licence path C in
# docs/development/CODEC2_LICENCE_PATHS.md; how to use it: docs/development/LGPL_RELINK_KIT.md).
#
#   firmware/scripts/make_relink_kit.sh PROFILE OUTDIR
#
# Needs PROFILE already built by build_profiles.sh in the same tree (M17LINK_FW_TREE). The kit holds every object file
# the image was linked from, the linker scripts, the exact link and objcopy commands as relink.sh, the notices, a
# source-offer text and a SHA-256 manifest. It then relinks the kit in a scratch directory and requires the result to
# be byte-identical to the built image.
#
# This prepares material; it decides nothing. It does not publish anything, does not clear any licence question and
# does not make an image distributable or install-ready: that is the operator's decision (with legal advice).
set -eu
[ $# -eq 2 ] || { echo "usage: $0 PROFILE OUTDIR" >&2; exit 2; }
PROFILE=$1
OUT=$2
HERE=$(cd "$(dirname "$0")/.." && pwd)
ROOT=$(cd "$HERE/.." && pwd)
W=${M17LINK_FW_WORK:-$HERE/_work}
TC=$W/toolchain/opt/csky-elf/bin/
SRC=${M17LINK_FW_TREE:-$W/pr}
B=build/m17link-$PROFILE
[ -f "$SRC/$B/rfoundry_dm32.bin" ] || { echo "build $PROFILE first (firmware/scripts/build_profiles.sh $PROFILE)" >&2; exit 1; }
VARS=$("$HERE/scripts/build_profiles.sh" --vars "$PROFILE")
[ -n "$VARS" ] || { echo "unknown profile $PROFILE" >&2; exit 1; }

# The commands make would run for the image, captured without running them. RadioFoundry's Makefile deletes a build
# directory's objects at parse time when its flags differ (even under make -n), so ask about a throwaway copy
P=build/.relink-probe-$$
rm -rf "${SRC:?}/$P"
cp -r "$SRC/$B" "$SRC/$P"
CMDS=$(cd "$SRC" && make -n -B BOARD=dm32 BUILD="$P" CSKY_GCC_DIR="$TC" $VARS "$P/rfoundry_dm32.bin" 2>/dev/null | sed "s#$P#$B#g")
rm -rf "${SRC:?}/$P"
LINK=$(printf '%s\n' "$CMDS" | grep -E "csky-elf-gcc .* -o $B/rfoundry_dm32.elf " | tail -1)
COPY=$(printf '%s\n' "$CMDS" | grep -E "csky-elf-objcopy -O binary .* $B/rfoundry_dm32.bin$" | tail -1)
[ -n "$LINK" ] && [ -n "$COPY" ] || { echo "could not find the link and objcopy commands" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$OUT/objects"
# Objects and linker scripts, at their tree paths (relative paths keep the commands valid inside the kit)
OBJS=$(printf '%s\n' "$LINK" | tr ' ' '\n' | grep -E '\.o$')
for o in $OBJS; do mkdir -p "$OUT/objects/$(dirname "$o")"; cp "$SRC/$o" "$OUT/objects/$o"; done
(cd "$SRC" && find boards/dm32 platform/hrc7000 platform/cortexm -name '*.ld' 2>/dev/null) | while read -r l; do
	mkdir -p "$OUT/objects/$(dirname "$l")"; cp "$SRC/$l" "$OUT/objects/$l"; done
cp "$SRC/$B/rfoundry_dm32.bin" "$OUT/rfoundry_dm32.bin"
cp "$SRC/$B/rfoundry_dm32.map" "$OUT/rfoundry_dm32.map"

# relink.sh: the same two commands, toolchain prefix replaced by $CSKY_GCC_DIR, run from objects/
TCQ=$(printf '%s' "$TC" | sed 's/[.[\*^$/]/\\&/g')
{
	echo '#!/bin/sh'
	echo '# Relink the image from objects/ (LGPL-2.1 s.6). Replace any object (for example a modified codec) and run:'
	echo '#   CSKY_GCC_DIR=/path/to/csky-elf/bin/ ./relink.sh   -> objects/'"$B"'/rfoundry_dm32.bin'
	echo 'set -eu'
	echo 'cd "$(dirname "$0")/objects"'
	echo ': "${CSKY_GCC_DIR:?set CSKY_GCC_DIR to the csky-elf toolchain bin/ directory, with a trailing /}"'
	echo "mkdir -p $B"
	printf '%s\n' "$LINK" | sed "s/^[[:space:]]*//; s/$TCQ/\"\$CSKY_GCC_DIR\"/g"
	printf '%s\n' "$COPY" | sed "s/^[[:space:]]*//; s/$TCQ/\"\$CSKY_GCC_DIR\"/g"
	echo "sha256sum $B/rfoundry_dm32.bin"
} > "$OUT/relink.sh"
chmod +x "$OUT/relink.sh"

# Notices: ours, the tree's, the codec's, and the LGPL text when a Codec 2 checkout is at hand
mkdir -p "$OUT/notices"
cp "$ROOT/LICENSE" "$OUT/notices/DM32-M17-Link-LICENSE.txt"
cp "$ROOT/THIRD_PARTY_NOTICES.md" "$OUT/notices/"
cp "$ROOT/docs/development/CODEC2_LICENCE_PATHS.md" "$OUT/notices/"
[ -f "$SRC/LICENSE" ] && cp "$SRC/LICENSE" "$OUT/notices/RadioFoundry-LICENSE.txt"
for c in "$SRC"/third_party/c2fx/LICENSE* "${RFOUNDRY_THIRD_PARTY:-/nonexistent}"/c2fx/LICENSE*; do
	[ -f "$c" ] && { cp "$c" "$OUT/notices/c2fx-LICENSE.txt"; break; }; done
LGPL=""
for c in "${CODEC2_COPYING:-}" "$ROOT/research/codec2/_work/codec2/COPYING"; do
	[ -n "$c" ] && [ -f "$c" ] && { cp "$c" "$OUT/notices/LGPL-2.1.txt"; LGPL=1; break; }; done
[ -n "$LGPL" ] || echo "note: LGPL-2.1 text not found (set CODEC2_COPYING=.../codec2/COPYING); add it before handing the kit out" >&2

TOOLCHAIN=$("${TC}csky-elf-gcc" --version | head -1)
RF=$(git -C "$SRC" rev-parse HEAD 2>/dev/null || echo unknown)
M=$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo unknown)
cat > "$OUT/README.txt" <<EOF
LGPL-2.1 section 6 relinking material for the DM32 image "$PROFILE"

Prepared by firmware/scripts/make_relink_kit.sh. This is material for licence path C
(docs/development/CODEC2_LICENCE_PATHS.md). It is NOT a licence clearance and does not by itself make the image
distributable or install-ready; the operator decides, with legal advice where needed.

Built from:   DM32-M17-Link $M, RadioFoundry tree $RF (overlays firmware/overlays/*.patch)
Toolchain:    $TOOLCHAIN
Profile vars: $VARS

Contents
  objects/            every object file the image is linked from, and the linker scripts, at their build paths
  relink.sh           the exact link and objcopy commands; CSKY_GCC_DIR=<toolchain bin/> ./relink.sh
  rfoundry_dm32.bin   the image these objects produce; rfoundry_dm32.map its linker map
  notices/            licences and notices; LGPL-2.1.txt when present
  SHA256SUMS          checksums of everything above

To use a modified library: rebuild the object(s) you changed with the same toolchain and flags (the full source is
public: DM32-M17-Link at the commit above plus RadioFoundry at the tree commit; docs/development/WSL_BUILD.md gives
the exact steps), replace them under objects/, and run relink.sh. The codec objects are under
objects/$B/m17link_codec/ and the c2fx objects under objects/$B/ (see the map for the full list).

Source offer: the complete corresponding source of every component of this image is public in the repositories
above. On request, the distributor of this image provides the same source on a physical medium for no more than the
cost of the medium, for at least three years from distribution.

Flashing a relinked image is a separate, operator-approved step (docs/install). Nothing in this kit flashes,
transmits or changes a radio.
EOF
(cd "$OUT" && find . -type f ! -name SHA256SUMS | LC_ALL=C sort | xargs sha256sum > SHA256SUMS)

# Prove it: relink in a scratch copy and compare
T=$(mktemp -d)
cp -r "$OUT/." "$T/"
CSKY_GCC_DIR=$TC "$T/relink.sh" > "$T/relink.log" 2>&1 || { cat "$T/relink.log" >&2; rm -rf "$T"; echo "relink FAILED" >&2; exit 1; }
if cmp -s "$T/objects/$B/rfoundry_dm32.bin" "$OUT/rfoundry_dm32.bin"; then
	echo "relink kit $OUT: $(printf '%s\n' "$OBJS" | wc -l | tr -d ' ') objects; relinked image identical: OK"
	echo "sha256 $(sha256sum "$OUT/rfoundry_dm32.bin" | cut -d' ' -f1)"
else
	echo "relink kit $OUT: relinked image DIFFERS from the built one" >&2; rm -rf "$T"; exit 1
fi
rm -rf "$T"
