#!/bin/sh
# SPDX-License-Identifier: MIT
# Build one firmware profile twice from two fresh pinned trees, compare the images, and run the offline preflight and the
# stack gate. Builds only: nothing here connects to a radio. docs/field-preview-2.1/BUILD_PREFLIGHT.md
#   tools/fp21/clean_build.sh OUTPUT_DIR [PROFILE]     needs fetch_radiofoundry.sh and fetch_toolchain.sh first
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
W=${M17LINK_FW_WORK:-$ROOT/firmware/_work}
[ $# -ge 1 ] || { echo "usage: $0 OUTPUT_DIR [PROFILE]" >&2; exit 2; }
P=${2:-m17link-preview-rc2-fp21}
[ -z "$(git -C "$ROOT" status --porcelain)" ] || { echo "commit first: the image is stamped with the commit's time" >&2; exit 1; }
[ ! -e "$1" ] || { echo "$1 exists: give a new folder" >&2; exit 1; }
mkdir -p "$1"; OUT=$(cd "$1" && pwd)
. "$ROOT/firmware/upstream.lock"
for t in 1 2; do
	mkdir "$OUT/$t"; ln -s "$W/toolchain" "$OUT/$t/toolchain"
	git clone -q --no-checkout "$W/rf" "$OUT/$t/pr"
	(cd "$OUT/$t/pr" && git fetch -q "$W/pr" HEAD && git checkout -q --detach "$RF_PR_SHA" && git submodule update -q --init --depth 1)
	# lean is the preflight's reference for the services a Lean-based image leaves out
	M17LINK_FW_WORK=$OUT/$t "$ROOT/firmware/scripts/build_profiles.sh" m17link-lean "$P" > "$OUT/build$t.log" || { tail -5 "$OUT/build$t.log" >&2; exit 1; }
done
img=pr/build/m17link-$P/rfoundry_dm32.bin
cmp "$OUT/1/$img" "$OUT/2/$img" || { echo "the two images differ: not reproducible" >&2; exit 1; }
for p in m17link-lean "$P"; do
	# exits 1 for a Lean-based image by design; the comparison below is the verdict
	python3 "$ROOT/tools/preflight/m17link_preflight.py" --rxtx --release-only --firmware "$OUT/1/pr/build/m17link-$p" --json "$OUT/pf-$p.json" > "$OUT/pf-$p.txt" 2>&1 || true
done
python3 "$ROOT/tools/phase27a/check_preview_preflight.py" "$OUT/pf-m17link-lean.json" "$OUT/pf-$P.json"
# shellcheck disable=SC2046
(cd "$OUT/1/pr" && make -s BOARD=dm32 BUILD="build/m17link-$P" CSKY_GCC_DIR="$W/toolchain/opt/csky-elf/bin/" \
	$("$ROOT/firmware/scripts/build_profiles.sh" --vars "$P") stack-check) > "$OUT/stack.txt"
python3 "$ROOT/tools/fwmatrix/stack_gate.py" --floors "$ROOT/firmware/stack_floors.json" "$P=$OUT/stack.txt"
grep -E "FLASH:|RAM:" "$OUT/build1.log" | tail -2
echo "$P at $(git -C "$ROOT" rev-parse --short HEAD): two fresh trees, one image"
sha256sum "$OUT/1/$img"
