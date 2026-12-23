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
	{ rows; echo cand; } | while read -r n _; do [ ! -e "$WT/$n" ] || git -C "$ROOT" worktree remove --force "$WT/$n"; done
	exit 0
fi
mkdir -p "$WT"
rows | while read -r n ref sha; do
	git -C "$ROOT" cat-file -e "$sha^{commit}" 2>/dev/null || git -C "$ROOT" fetch -q origin "$ref"
	[ -e "$WT/$n" ] || git -C "$ROOT" worktree add -q --detach "$WT/$n" "$sha"
	echo "$n $sha"
done
# cand: firmware and Gateway together. While no integration candidate exists, a merge that stays in this worktree (no branch, never pushed)
if [ ! -e "$WT/cand" ]; then
	git -C "$ROOT" worktree add -q --detach "$WT/cand" "$(rows | awk '$1 == "fulldx" { print $3 }')"
	git -C "$WT/cand" -c user.name=review -c user.email=review@invalid merge -q --no-edit "$(rows | awk '$1 == "gw" { print $3 }')" || {
		# Settled with the firmware's text: documents, and the shared HD DATA library where the Gateway holds an unchanged copy of an
		# earlier commit of its owner, the firmware branch (gateway/HDDATA_PIN). Any other conflict in code stops here
		bad=$(git -C "$WT/cand" diff --name-only --diff-filter=U)
		echo "cand: the branches conflict in: $bad"
		[ -n "$bad" ] && [ -z "$(echo "$bad" | grep -v '^docs/' | grep -v '^hddata/m17link_hd/')" ] || { echo "cand: settle it by hand" >&2; exit 1; }
		pin=$(awk '$1 == "commit" { print $2 }' "$WT/gw/gateway/HDDATA_PIN")
		git -C "$WT/gw" diff --quiet "$pin" HEAD -- hddata/m17link_hd || { echo "cand: the Gateway's HD DATA library is not its owner's: settle it by hand" >&2; exit 1; }
		for f in $bad; do git -C "$WT/cand" checkout -q --ours -- "$f" && git -C "$WT/cand" add "$f"; done
		git -C "$WT/cand" -c user.name=review -c user.email=review@invalid commit -q --no-verify -m "scratch merge, never pushed"
	}
fi
for n in base data hdlab gw cand; do cmake -S "$WT/$n" -B "$WT/$n/build" > /dev/null && cmake --build "$WT/$n/build" --target m17link_core > /dev/null; done
case "${1-}" in --firmware|--build) ;; *) exit 0 ;; esac
for n in base modem res live hdlab fulldx; do
	sh "$WT/$n/firmware/scripts/fetch_radiofoundry.sh"
	sh "$WT/$n/firmware/scripts/build_profiles.sh" --prepare
done
make -C "$WT/base/firmware/_work/pr/tests/host" uiSimFp21He > /dev/null
sh "$WT/hdlab/research/m17link-hd-voice-data/native/build.sh"
sh "$WT/fulldx/tests/fp3/build_radio.sh"
mkdir -p "$WT/cand/research/m17link-hd-voice-data/_work" && cp -r "$WT/fulldx/research/m17link-hd-voice-data/_work/native" "$WT/cand/research/m17link-hd-voice-data/_work/"
ln -sfn "$WT/fulldx/firmware/_work" "$WT/cand/firmware/_work"
"$WT/cand/tools/audio-lab/fp21/build.sh" > /dev/null
[ "$1" = "--build" ] || exit 0
for n in base hdlab fulldx; do sh "$WT/$n/firmware/scripts/fetch_toolchain.sh"; done
"$WT/base/firmware/scripts/build_profiles.sh" m17link-preview-rc2-fp21
"$WT/hdlab/firmware/scripts/build_profiles.sh" m17link-fp3-base m17link-fp3-hd-lab
"$WT/fulldx/firmware/scripts/build_profiles.sh" m17link-fp3-hd-lab
"$WT/fulldx/firmware/scripts/build_profiles.sh" m17link-fp3-full
