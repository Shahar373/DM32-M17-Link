#!/bin/sh
# SPDX-License-Identifier: MIT
# The owner's one command: build the private FP3 installation kit on this computer (Linux, or WSL 2 with Ubuntu 24.04), check it, run the
# whole simulated installation and rollback on it, and unpack it into the folder this was started from. Files only: nothing here opens a
# serial port, writes a radio or transmits. It approves nothing: the kit says what candidate.json says.
#   FP3_REF    branch or commit of the kit (default release/fp3-rc1-preparation)     FP3_WORK   work folder (default ~/m17link-fp3)
set -eu
die() { echo; echo "STOP: $*" >&2; exit 1; }
step() { echo; echo "==== $*"; }
REPO=${FP3_REPO:-https://github.com/Shahar373/DM32-M17-Link}
REF=${FP3_REF:-release/fp3-rc1-preparation}
R=${FP3_WORK:-$HOME/m17link-fp3}
KIND=bidirectional
HERE=$PWD

step "1/6 programs"
missing=
for t in git gcc make curl python3 cmake; do command -v "$t" >/dev/null 2>&1 || missing="$missing $t"; done
if [ -n "$missing" ]; then
	echo "installing:$missing (Linux asks for your password)"
	sudo apt-get update && sudo apt-get install -y build-essential git curl python3 cmake zlib1g-dev
fi
echo ok

step "2/6 source"
[ -d "$R/repo/.git" ] || { mkdir -p "$R"; git clone -q "$REPO" "$R/repo"; }
cd "$R/repo"
git fetch -q origin
git checkout -q --detach "origin/$REF" 2>/dev/null || git checkout -q --detach "$REF" || die "no branch or commit $REF"
echo "kit at $(git rev-parse HEAD)"
field() { python3 -c 'import json,sys; print(json.load(open("tools/fp3-kit/candidate.json"))[sys.argv[1]][sys.argv[2]] or "")' "$KIND" "$1"; }
case "$(field state)" in BUILT | APPROVED) ;; *) die "there is no pinned candidate yet (candidate.json says $(field state)). Nothing was built" ;; esac
[ -n "$(field image_sha256)" ] || die "candidate.json records no image hash yet. Nothing was built"
echo "candidate $(field source_commit), image $(field image_sha256), $(field state)"

step "3/6 compiler and RadioFoundry (pinned; downloaded once)"
firmware/scripts/fetch_toolchain.sh
firmware/scripts/fetch_radiofoundry.sh

step "4/6 two builds, preflight, stack gate, kit (several minutes)"
OUT=$R/out-$(date +%Y%m%d-%H%M%S)
tools/fp3-kit/build_candidate.sh "$KIND" "$OUT"
ZIP=$OUT/M17Link-FP3-$KIND-Kit.zip
[ -f "$ZIP" ] || die "no kit was made"

step "5/6 simulated installation and rollback of both radios"
python3 tools/fp3-kit/simulate.py "$ZIP" "$OUT/sim" --rf-repo "$OUT/fw/1/pr" > "$OUT/simulation.txt" 2>&1 ||
	{ grep -A20 '^\[FAIL\]' "$OUT/simulation.txt" | head -60; die "the simulation failed: $OUT/simulation.txt. Do not use this kit"; }
tail -n 1 "$OUT/simulation.txt"

step "6/6 your copy"
DEST=$HERE/FP3-KIT-$(date +%Y%m%d-%H%M%S)
python3 -m zipfile -e "$ZIP" "$DEST"
echo "SHA-256 of the kit: $(sha256sum "$ZIP" | cut -d' ' -f1)"
echo
echo "DONE. The kit is private; do not share it. It is in:"
for d in "$DEST"/*/; do command -v wslpath >/dev/null 2>&1 && wslpath -w "$d" || echo "$d"; done
echo "Open INSTALL_HE.md there."
