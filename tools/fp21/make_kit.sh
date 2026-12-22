#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the FP2.1 lab kit on the owner's own Linux computer or WSL: the approved commit from two fresh trees, the build checks,
# and the packaging. Files only: nothing here connects to a radio. The result is private (docs/field-preview-2.1/KNOWN_ISSUES.md).
#   tools/fp21/make_kit.sh OUTPUT_DIR        needs fetch_radiofoundry.sh and fetch_toolchain.sh first; OUTPUT_DIR must not exist
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
W=${M17LINK_FW_WORK:-$ROOT/firmware/_work}
P=m17link-preview-rc2-fp21
[ $# -eq 1 ] || { echo "usage: $0 OUTPUT_DIR" >&2; exit 2; }
[ ! -e "$1" ] || { echo "$1 exists: give a new folder" >&2; exit 1; }
[ -z "$(git -C "$ROOT" status --porcelain)" ] || { echo "the repository has local changes" >&2; exit 1; }
SRC=$(sed -n 's/.*"source_commit": "\([0-9a-f]\{40\}\)".*/\1/p' "$ROOT/tools/fp2/make_lab_kit.py")
git -C "$ROOT" cat-file -e "$SRC^{commit}" || { echo "commit $SRC is not in this clone: fetch integration/field-preview-2.1" >&2; exit 1; }
mkdir -p "$1"; OUT=$(cd "$1" && pwd)
git -C "$ROOT" worktree add -q --detach "$OUT/source" "$SRC"
trap 'git -C "$ROOT" worktree remove "$OUT/source"' EXIT
M17LINK_FW_WORK=$W "$OUT/source/tools/fp21/clean_build.sh" "$OUT/fw" "$P"
grep "RAM:" "$OUT/fw/build1.log" | tail -1 > "$OUT/fw/ram.txt"         # the last profile built is the release's
B=pr/build/m17link
python3 "$ROOT/tools/fp2/make_lab_kit.py" --release fp21 --source "$OUT/source" --build1 "$OUT/fw/1/$B-$P" --build2 "$OUT/fw/2/$B-$P" \
	--lean-dir "$OUT/fw/1/$B-m17link-lean" --stack1 "$OUT/fw/stack.txt" --build-log "$OUT/fw/ram.txt" --rf-repo "$OUT/fw/1/pr" \
	--toolchain "$("$W/toolchain/opt/csky-elf/bin/csky-elf-gcc" --version | head -1)" --out "$OUT/M17Link-FP2.1-Lab-Kit.zip"
