#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the LRD laboratory image: receive only, FP3.1's own tree plus this folder, all of it outside the repository's
# working tree. It only BUILDS. It opens no port and flashes nothing; the image is not for release.
#   build_lab.sh DIR [check] [prod PROFILE...]
# DIR: an empty or earlier used folder for the trees. M17LINK_FW_WORK: the folder firmware/scripts/fetch_radiofoundry.sh
# and fetch_toolchain.sh filled (default: the repository's firmware/_work).
#   check         also the static stack check, and RadioFoundry's own HR_C7000 host tests in the patched tree
#   prod PROFILE  build FP3.1's own profiles too, twice: before this folder's files are in the tree and after. They must be equal
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(git -C "$HERE" rev-parse --show-toplevel)
FP31=8daa4ddb5f11aec2df8e5ce5aa0d7b622db7b9f8		# integration/field-preview-3.1 as studied
RF=56417e3ea1660122d5911e94bd4f761efbc46b74		# RadioFoundry, as firmware/upstream.lock at that commit
D=${1:?folder for the trees}; shift
mkdir -p "$D"; D=$(cd "$D" && pwd)
W=${M17LINK_FW_WORK:-$ROOT/firmware/_work}; export M17LINK_FW_WORK=$W
TC=$W/toolchain/opt/csky-elf/bin/
[ -x "${TC}csky-elf-gcc" ] && [ -d "$W/pr" ] || { echo "run firmware/scripts/fetch_radiofoundry.sh and fetch_toolchain.sh first" >&2; exit 1; }
check=0; prod=
while [ $# -gt 0 ]; do case $1 in check) check=1; shift ;; prod) shift; prod=$*; break ;; *) echo "unknown: $1" >&2; exit 2 ;; esac; done

[ -e "$D/fp31" ] || git -C "$ROOT" worktree add --detach "$D/fp31" "$FP31"
[ "$(git -C "$D/fp31" rev-parse HEAD)" = "$FP31" ] || { echo "$D/fp31 is another commit" >&2; exit 1; }
grep -q "$RF" "$D/fp31/firmware/upstream.lock" || { echo "the RadioFoundry pin moved" >&2; exit 1; }
if [ ! -e "$D/tree" ]; then
	git -C "$W/pr" worktree add --detach "$D/tree" "$RF"
	(cd "$W/pr" && tar cf - --exclude=.git third_party) | (cd "$D/tree" && tar xf -)
fi
export M17LINK_FW_TREE=$D/tree
TIME=$(git -C "$ROOT" show -s --format=%ct "$FP31")
lab_in() { [ -d "$D/tree/core/lab" ]; }
lab_out() { if lab_in; then git -C "$D/tree" apply -R "$D/applied.patch" && rm -r "$D/tree/core/lab"; fi; }
images() { M17LINK_FW_TIME=$TIME sh "$D/fp31/firmware/scripts/build_profiles.sh" $prod > "$D/$1.log" 2>&1 || { tail -5 "$D/$1.log" >&2; exit 1; }
	for p in $prod; do (cd "$D/tree/build/m17link-$p" && echo "$(sha256sum rfoundry_dm32.bin | cut -d' ' -f1) $p"); done; }
lab_out
sh "$D/fp31/firmware/scripts/build_profiles.sh" --prepare | tail -1
[ -z "$prod" ] || images before > "$D/before.sha"

git -C "$D/tree" apply "$HERE/hooks.patch"; cp "$HERE/hooks.patch" "$D/applied.patch"	# the one to take back next time
mkdir -p "$D/tree/core/lab"; cp "$HERE"/src/lab/*.[ch] "$D/tree/core/lab/"
if [ -n "$prod" ]; then
	images after > "$D/after.sha"
	cat "$D/after.sha"
	cmp "$D/before.sha" "$D/after.sha" && echo "FP3.1's images are the same bytes with the laboratory's files in the tree"
fi
V="RFOUNDRY_GIT_TIME=$TIME BUILD_SOURCE=fork BUILD_SOURCE_REPO=Shahar373/DM32-M17-Link $(grep -v '^#' "$HERE/PROFILE" | tr '\n' ' ')"
B=build/m17link-lrd-lab
cd "$D/tree"
# shellcheck disable=SC2086
make -s BOARD=dm32 BUILD=$B CSKY_GCC_DIR="$TC" $V -j"$(nproc)" > "$D/lab.log" 2>&1 || { tail -25 "$D/lab.log" >&2; exit 1; }
grep -E "FLASH:|RAM:|MODEM_BSS:|^image|warning" "$D/lab.log" || true
! grep -q "warning:" "$D/lab.log" || { echo "warnings in the build" >&2; exit 1; }
python3 "$HERE/audit_image.py" "$TC" "$B/rfoundry_dm32.elf" $(ls build/m17link-m17link-fp3-full/rfoundry_dm32.elf 2>/dev/null)
sha256sum "$B/rfoundry_dm32.bin"
if [ "$check" = 1 ]; then
	# shellcheck disable=SC2086
	make -s BOARD=dm32 BUILD=$B CSKY_GCC_DIR="$TC" $V stack-check > "$D/stack.log" 2>&1 || { tail -5 "$D/stack.log" >&2; exit 1; }
	grep -E "^  [a-zA-Z]|^stack" "$D/stack.log" | grep -E "free|fits" | cut -c1-90
	make -s -C tests/host hrc7000AirTest hrc7000DmrTest fd6818Test && (cd tests/host && ./hrc7000AirTest && ./hrc7000DmrTest && ./fd6818Test)
	cc -std=gnu11 -Wall -Wextra -Werror -Itests/host -Ihal -Icore -Idrivers -Idrivers/modem/hrc7000 -DCONFIG_M17LINK_LRD_LAB=1 -DCONFIG_M17LINK_RX_ONLY=1 -DCONFIG_M17LINK_NO_TX_PATH=1 \
		-DCONFIG_P25=1 -o "$D/air_tap_test" "$HERE/tests/air_tap_test.c" drivers/modem/hrc7000/hrc7000_air.c drivers/modem/hrc7000/hrc7000.c core/lab/lrdcap.c
	"$D/air_tap_test"
	cc -std=gnu11 -Wall -Wextra -Werror -Ihal -Icore -DCONFIG_M17LINK_LRD_LAB=1 -DGFX_INDEXED=1 -DGFX_FB_BYTES=38400u -DGFX_MAX_ROWS=320u \
		-o "$D/mark_test" "$HERE/tests/mark_test.c" core/lab/lrdmark.c core/ui/gfx.c core/ui/fonts.c
	"$D/mark_test" "$D/mark.ppm"
	# shellcheck disable=SC2086
	"${TC}csky-elf-gcc" -std=gnu11 -fsyntax-only -Ihal -Icore -Idrivers -Iplatform/hrc7000 -Iboards/dm32 -DCONFIG_M17LINK_LRD_LAB=1 -DCONFIG_M17LINK_RX_ONLY=1 \
		-DCONFIG_M17LINK_NO_TX_PATH=1 "$HERE/tests/proto_check.c" && echo "protocol numbers: as in the real headers"
fi
