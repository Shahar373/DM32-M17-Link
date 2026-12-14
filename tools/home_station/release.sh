#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Make a release tarball of the home station (and the parts of the repository it builds on) from a git commit,
# with its SHA-256 beside it:  tools/home_station/release.sh [COMMIT] [--out DIR]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
REPO=$(cd "$HERE/../.." && pwd)
REF=HEAD OUTDIR=$PWD
while [ $# -gt 0 ]; do
  case "$1" in
    --out) OUTDIR=$2; shift 2 ;;
    -h|--help) sed -n '2,4p' "$0"; exit 0 ;;
    *) REF=$1; shift ;;
  esac
done
V=$(git -C "$REPO" show "$REF:home_station/m17link_home/__init__.py" | sed -n 's/^__version__ = "\(.*\)"/\1/p')
NAME=m17link-home-$V
T=$OUTDIR/$NAME.tar.gz
trap '[ -s "$T" ] || rm -f "$T"' EXIT
PARTS=()
for p in CMakeLists.txt LICENSE THIRD_PARTY_NOTICES.md core host plugins/onair tools/cli tools/home_station \
         firmware/apps/m17l_vd.c firmware/apps/m17l_vd.h \
         tools/gateway_stress.py gateway sdr/m17link_sdr sdr/requirements.txt home_station docs/home-station; do
  git -C "$REPO" cat-file -e "$REF:$p" 2>/dev/null && PARTS+=("$p")
done
git -C "$REPO" archive --format=tar.gz --prefix="$NAME/" -o "$T" "$REF" -- "${PARTS[@]}"
(cd "$OUTDIR" && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")
echo "$T"
cat "$T.sha256"
