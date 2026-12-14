#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the lean profiles (Phase 15A) with the real candidate identity: the commit time of this repository's HEAD.
# It only BUILDS. It never flashes, opens a serial port or transmits.
#   firmware/lean/build_lean.sh [m17link-lean] [m17link-lean-net] [m17link-integration]
#   firmware/lean/build_lean.sh --twice ...   build each profile, wipe its build tree, build again, compare SHA256
# With no profile: m17link-lean and m17link-lean-net. Writes firmware/_work/memory/candidates/<profile>.txt (identity,
# command, sizes, SHA256). Measurement builds (tools/memory/build_matrix.sh) use a fixed identity instead.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
W=${M17LINK_FW_WORK:-$ROOT/firmware/_work}
SRC=${M17LINK_FW_TREE:-$W/pr}
TC=$W/toolchain/opt/csky-elf/bin/
OUT=$W/memory/candidates
twice=0
if [ "${1-}" = "--twice" ]; then twice=1; shift; fi
[ $# -gt 0 ] || set -- m17link-lean m17link-lean-net
mkdir -p "$OUT"
commit=$(git -C "$ROOT" rev-parse HEAD)
ctime=$(git -C "$ROOT" log -1 --format=%ct)
dirty=$(git -C "$ROOT" status --porcelain --untracked-files=no | wc -l)
rf=$(git -C "$SRC" rev-parse HEAD 2>/dev/null || echo unknown)
cc=$("${TC}csky-elf-gcc" --version | head -1)
[ "$dirty" -eq 0 ] || echo "WARNING: $dirty tracked file(s) modified: this is not a candidate identity" >&2
for p in "$@"; do
	b="$SRC/build/m17link-$p"
	rm -rf "$b"
	"$ROOT/firmware/scripts/build_profiles.sh" "$p" | tee "$OUT/$p.log"
	s1=$(sha256sum "$b/rfoundry_dm32.bin" | cut -d' ' -f1)
	s2=
	if [ $twice -eq 1 ]; then
		rm -rf "$b"
		"$ROOT/firmware/scripts/build_profiles.sh" "$p" > "$OUT/$p.second.log"
		s2=$(sha256sum "$b/rfoundry_dm32.bin" | cut -d' ' -f1)
	fi
	{
		echo "profile: $p"
		echo "repository commit: $commit"
		echo "repository commit time: $ctime ($(date -u -d "@$ctime" '+%Y-%m-%d %H:%M:%S UTC'))"
		echo "modified tracked files: $dirty"
		echo "RadioFoundry tree: $rf"
		echo "compiler: $cc"
		echo "build directory: $b"
		echo "command: firmware/scripts/build_profiles.sh $p"
		echo "make variables: $("$ROOT/firmware/scripts/build_profiles.sh" --vars "$p")"
		grep -E "FLASH:|RAM:" "$OUT/$p.log" | sed 's/^ *//'
		echo "sha256: $s1"
		if [ $twice -eq 1 ]; then
			echo "sha256 (clean second build): $s2"
			[ "$s1" = "$s2" ] && echo "reproducible: yes" || echo "reproducible: NO"
		fi
	} > "$OUT/$p.txt"
	cat "$OUT/$p.txt"
	if [ $twice -eq 1 ] && [ "$s1" != "$s2" ]; then echo "$p: second build differs" >&2; exit 1; fi
done
