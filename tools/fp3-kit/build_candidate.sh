#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the FP3 candidate that candidate.json names, twice from fresh trees, and pack it when its hash is recorded. On the owner's
# own Linux computer or WSL. Files only: nothing here connects to a radio. The result is private (docs/fp3-kit/PACKAGING.md).
#   tools/fp3-kit/build_candidate.sh rx-only|bidirectional OUTPUT_DIR     needs fetch_radiofoundry.sh and fetch_toolchain.sh first; OUTPUT_DIR must not exist
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
K=$ROOT/tools/fp3-kit
W=${M17LINK_FW_WORK:-$ROOT/firmware/_work}
[ $# -eq 2 ] || { echo "usage: $0 rx-only|bidirectional OUTPUT_DIR" >&2; exit 2; }
KIND=$1; shift
field() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]][sys.argv[3]] or "")' "$K/candidate.json" "$KIND" "$1"; }
SRC=$(field source_commit); P=$(field profile)
[ -n "$SRC" ] && [ -n "$P" ] || { echo "candidate.json names no commit and profile: there is no $KIND candidate yet" >&2; exit 1; }
[ ! -e "$1" ] || { echo "$1 exists: give a new folder" >&2; exit 1; }
[ -z "$(git -C "$ROOT" status --porcelain)" ] || { echo "the repository has local changes" >&2; exit 1; }
git -C "$ROOT" cat-file -e "$SRC^{commit}" || { echo "commit $SRC is not in this clone: fetch it" >&2; exit 1; }
mkdir -p "$1"; OUT=$(cd "$1" && pwd)
git -C "$ROOT" worktree add -q --detach "$OUT/source" "$SRC"
trap 'git -C "$ROOT" worktree remove "$OUT/source"' EXIT
M17LINK_FW_WORK=$W "$OUT/source/tools/fp3/clean_build.sh" "$OUT/fw" "$P"         # knows the locked transmitter of rx-only
B=pr/build/m17link
IMG=$OUT/fw/1/$B-$P/rfoundry_dm32.bin
if [ -z "$(field image_sha256)" ]; then
	echo "Enter in candidate.json, set BUILT and commit: image_sha256 $(sha256sum "$IMG" | cut -d' ' -f1), image_bytes $(wc -c < "$IMG")"
	exit 0
fi
# The packer also reads the files of the install tool's RadioFoundry revision. The build trees are cloned from a partial clone, which holds
# that commit without them: fetched into the partial clone here, and the first build tree is told to look there
STUB=$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import make_fp3_kit as m; print(m.gen.RELEASES["fp21"]["runner"]["install_tools"]["stubtool_commit"])' "$K")
git -C "$W/rf" archive "$STUB" stub tools/rfoundry/rfoundry boards/dm32 > /dev/null
echo "$W/rf/.git/objects" >> "$OUT/fw/1/pr/.git/objects/info/alternates"
grep -E '^ *RAM:' "$OUT/fw/build1.log" | tail -1 > "$OUT/fw/ram.txt"         # the last profile built is the candidate's
python3 "$K/make_fp3_kit.py" "$KIND" --source "$OUT/source" --build1 "$OUT/fw/1/$B-$P" --build2 "$OUT/fw/2/$B-$P" \
	--lean-dir "$OUT/fw/1/$B-m17link-lean" --stack1 "$OUT/fw/stack.txt" --build-log "$OUT/fw/ram.txt" --rf-repo "$OUT/fw/1/pr" \
	--toolchain "$("$W/toolchain/opt/csky-elf/bin/csky-elf-gcc" --version | head -1)" --out "$OUT/M17Link-FP3-$KIND-Kit.zip"
