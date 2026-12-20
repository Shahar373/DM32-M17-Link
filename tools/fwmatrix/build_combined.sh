#!/bin/sh
# SPDX-License-Identifier: MIT
# Reproducible build of the integration-candidate profile m17link-preview-combined (docs/post-rc1/COMBINED_BUILD_RECIPE.md).
# BUILD ONLY: never flashes, never talks to a radio.
#   tools/fwmatrix/build_combined.sh TREE_A [TREE_B]
# TREE_A / TREE_B: two separate RadioFoundry trees at the pin (firmware/upstream.lock), prepared by
# firmware/scripts/fetch_radiofoundry.sh (each with its own M17LINK_FW_TREE). With two trees the two image hashes are compared.
set -eu
REPO=$(cd "$(dirname "$0")/../.." && pwd)
W=${M17LINK_FW_WORK:-$REPO/firmware/_work}; export M17LINK_FW_WORK=$W
TC=$W/toolchain/opt/csky-elf/bin/
P=m17link-preview-combined
OUT=${OUT:-$REPO/build/combined}; mkdir -p "$OUT"
sums=""
for T in "$@"; do
	[ -d "$T" ] || { echo "no such tree: $T" >&2; exit 1; }
	T=$(cd "$T" && pwd); export M17LINK_FW_TREE=$T
	tag=$(basename "$T")
	"$REPO/firmware/scripts/build_profiles.sh" "$P" > "$OUT/build-$tag.txt" 2>&1 || { tail -20 "$OUT/build-$tag.txt"; exit 1; }
	if grep -E "warning|error" "$OUT/build-$tag.txt"; then echo "$P: warnings or errors in $tag" >&2; exit 1; fi
	(cd "$T" && make -s BOARD=dm32 BUILD=build/m17link-$P CSKY_GCC_DIR=$TC $("$REPO/firmware/scripts/build_profiles.sh" --vars $P) stack-check) > "$OUT/stack-$tag.txt" 2>&1 \
		|| { tail -5 "$OUT/stack-$tag.txt"; exit 1; }
	python3 "$REPO/tools/fwmatrix/stack_gate.py" --floors "$REPO/firmware/stack_floors.json" "$P=$OUT/stack-$tag.txt"
	grep -E "FLASH:|RAM:" "$OUT/build-$tag.txt"
	h=$(awk '/sha256/{print $(NF-1)}' "$OUT/build-$tag.txt" | tail -1)
	echo "$tag sha256 $h"; sums="$sums $h"
done
if [ "$#" -ge 2 ]; then
	[ "$(echo $sums | tr ' ' '\n' | sort -u | wc -l)" = 1 ] && echo "IDENTICAL across $# trees" || { echo "DIFFERENT image hashes" >&2; exit 1; }
fi
