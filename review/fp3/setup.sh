#!/bin/sh
# SPDX-License-Identifier: MIT
# Worktrees of the reviewed commits (REVISIONS) for the review tests. Nothing is flashed, transmitted or sent.
#   review/fp3/setup.sh              worktrees only: most tests
#   review/fp3/setup.sh --firmware   also RadioFoundry at the pin with each branch's overlays, and the host libraries (network, about 2 GB)
#   review/fp3/setup.sh --build      also the firmware images that tests/integration/test_images.py reads (several minutes each)
#   review/fp3/setup.sh --clean      removes the worktrees
set -eu
H=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$H/../.." && pwd); WT=${FP3_WT:-$H/_wt}
rows() { grep -v '^#' "$H/REVISIONS"; }
if [ "${1-}" = "--clean" ]; then
	rows | while read -r n _; do [ ! -e "$WT/$n" ] || git -C "$ROOT" worktree remove --force "$WT/$n"; done
	exit 0
fi
mkdir -p "$WT"
rows | while read -r n ref sha; do
	git -C "$ROOT" cat-file -e "$sha^{commit}" 2>/dev/null || git -C "$ROOT" fetch -q origin "$ref"
	[ -e "$WT/$n" ] || git -C "$ROOT" worktree add -q --detach "$WT/$n" "$sha"
	echo "$n $sha"
done
for n in base data hdlab gw; do cmake -S "$WT/$n" -B "$WT/$n/build" > /dev/null && cmake --build "$WT/$n/build" --target m17link_core > /dev/null; done
case "${1-}" in --firmware|--build) ;; *) exit 0 ;; esac
for n in base modem res live hdlab fulldx; do
	sh "$WT/$n/firmware/scripts/fetch_radiofoundry.sh"
	sh "$WT/$n/firmware/scripts/build_profiles.sh" --prepare
done
make -C "$WT/base/firmware/_work/pr/tests/host" uiSimFp21He > /dev/null
sh "$WT/hdlab/research/m17link-hd-voice-data/native/build.sh"
sh "$WT/fulldx/tests/fp3/build_radio.sh"
[ "$1" = "--build" ] || exit 0
for n in base hdlab fulldx; do sh "$WT/$n/firmware/scripts/fetch_toolchain.sh"; done
"$WT/base/firmware/scripts/build_profiles.sh" m17link-preview-rc2-fp21
"$WT/hdlab/firmware/scripts/build_profiles.sh" m17link-fp3-base m17link-fp3-hd-lab
"$WT/fulldx/firmware/scripts/build_profiles.sh" m17link-fp3-hd-lab
"$WT/fulldx/firmware/scripts/build_profiles.sh" m17link-fp3-full || echo "the project's own check refused this image (FW-08 in RELEASE_READINESS.md); it was linked"
