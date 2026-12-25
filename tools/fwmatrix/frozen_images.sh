#!/bin/sh
# SPDX-License-Identifier: MIT
# FP3.1 S3: the images that FP3.1's work must not change, byte for byte (S7's finding B1: a hunk outside its switch moved 146 bytes in FP3 Full,
# and the size stayed the same). frozen_images.txt holds their SHA-256, built with one fixed time, so that only the source counts.
#   M17LINK_FW_TIME=$(tools/fwmatrix/frozen_images.sh --time) firmware/scripts/build_profiles.sh PROFILE...
#   tools/fwmatrix/frozen_images.sh TREE PROFILE...     compares the images in TREE/build; a profile that is not in the list is named and passed
set -eu
LIST=$(dirname "$0")/frozen_images.txt
if [ "${1-}" = --time ]; then sed -n 's/^# time //p' "$LIST"; exit 0; fi
tree=$1; shift; bad=0; n=0
[ $# -gt 0 ] || { echo "no profile named" >&2; exit 2; }
for p in "$@"; do
	want=$(awk -v p="$p" '$2 == p { print $1 }' "$LIST")
	[ -n "$want" ] || { echo "$p: not a frozen image"; continue; }
	got=$(sha256sum "$tree/build/m17link-$p/rfoundry_dm32.bin" | cut -d' ' -f1); n=$((n + 1))
	if [ "$got" = "$want" ]; then echo "$p: same bytes"; else echo "$p: CHANGED: $got, not $want" >&2; bad=1; fi
done
echo "$n frozen images compared"
exit $bad
