#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the Phase 15A memory matrix (firmware/memory/matrix.tsv) from the pinned RadioFoundry tree, run the static
# stack check on each image and analyze it (tools/memory/analyze_firmware.py). Measurement builds only: every image is
# stamped with one fixed commit time (MEASURE_TIME, default the physically installed image's, 8636788) so that B00
# reproduces the installed image's SHA-256 and builds differ only by their switches. These are NOT the candidate
# artifacts: firmware/lean/build_lean.sh builds those with the real commit identity. Nothing is flashed.
#   tools/memory/build_matrix.sh [ID ...]          (default: every line)
# Output: firmware/_work/memory/<ID>/ (analysis, stack report, build log), firmware/_work/memory/matrix.json
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
W=${M17LINK_FW_WORK:-$ROOT/firmware/_work}
SRC=${M17LINK_FW_TREE:-$W/pr}
TC=$W/toolchain/opt/csky-elf/bin/
OUT=${M17LINK_MEMORY_OUT:-$W/memory}
MEASURE_TIME=${MEASURE_TIME:-1797270058}
MATRIX=$ROOT/firmware/memory/matrix.tsv
mkdir -p "$OUT"
# the tree with every overlay (build_profiles.sh applies them once and checks the set); building the baseline profile
# also proves the tree is in order
[ -f "$SRC/.m17link-overlays" ] || "$ROOT/firmware/scripts/build_profiles.sh" m17link-integration >/dev/null
ids="$*"
[ -n "$ids" ] || ids=$(grep -v '^#' "$MATRIX" | cut -f1)
for id in $ids; do
	line=$(grep -P "^$id\t" "$MATRIX") || { echo "$id: not in the matrix" >&2; exit 2; }
	base=$(echo "$line" | cut -f2); extra=$(echo "$line" | cut -f3); kind=$(echo "$line" | cut -f4)
	desc=$(echo "$line" | cut -f5)
	d=$OUT/$id; rm -rf "$d"; mkdir -p "$d"
	vars=$("$ROOT/firmware/scripts/build_profiles.sh" --vars "$base" | sed "s/RFOUNDRY_GIT_TIME=[0-9]*/RFOUNDRY_GIT_TIME=$MEASURE_TIME/")
	cmd="make BOARD=dm32 BUILD=build/mx-$id CSKY_GCC_DIR=$TC $vars $extra"
	python3 - "$d/meta.json" "$id" "$base" "$extra" "$kind" "$desc" "$cmd" "$MEASURE_TIME" \
		"$(git -C "$ROOT" rev-parse HEAD)" "$(git -C "$ROOT" log -1 --format=%ct)" "$(git -C "$SRC" rev-parse HEAD)" \
		"$("${TC}csky-elf-gcc" --version | head -1)" <<'PY'
import json, sys
k = ["id", "base", "extra", "kind", "description", "command", "measure_time", "repo_commit", "repo_commit_time",
     "radiofoundry_commit", "compiler"]
json.dump(dict(zip(k, sys.argv[2:])), open(sys.argv[1], "w"), indent=1)
PY
	if [ "$kind" = none ]; then echo "$id: no build ($desc)"; continue; fi
	# the switches as make resolves them (features.mk derives the rest), for the matrix's flag columns
	# shellcheck disable=SC2086
	(cd "$SRC" && make -s BOARD=dm32 CSKY_GCC_DIR="$TC" $vars $extra print-config) > "$d/config.txt" 2>&1 || true
	rm -rf "$SRC/build/mx-$id"
	# shellcheck disable=SC2086
	if (cd "$SRC" && make -s BOARD=dm32 BUILD="build/mx-$id" CSKY_GCC_DIR="$TC" $vars $extra -j"$(nproc)") > "$d/build.log" 2>&1; then
		# shellcheck disable=SC2086
		(cd "$SRC" && make -s BOARD=dm32 BUILD="build/mx-$id" CSKY_GCC_DIR="$TC" $vars $extra stack-check) > "$d/stack.txt" 2>&1 || true
		python3 "$ROOT/tools/memory/analyze_firmware.py" --build "$SRC/build/mx-$id" --output "$d" --label "$id" \
			--stack-report "$d/stack.txt" --meta "$d/meta.json" --tools "${TC}csky-elf-" --quiet || true
		python3 - "$d" <<'PY'
import json, sys
a = json.load(open(sys.argv[1] + "/analysis.json")); s = a["summary"]
st = {t["task"]: t["free"] for t in a["stacks"]}
print(f"{a['label']}: FLASH {s['flash_used']:,} RAM {s['ram_used']:,} least stack free {min(st.values()) if st else '?'} "
      f"accounting {'OK' if a['accounting_ok'] else 'DISCREPANCIES'} sha256 {a['sha256'][:16]}")
PY
	else
		echo "$id: BUILD FAILED ($(grep -m1 -E 'error' "$d/build.log" || tail -1 "$d/build.log"))"
	fi
	grep -E "warning:" "$d/build.log" | head -3 || true
done
python3 "$ROOT/tools/memory/collect_matrix.py" --matrix "$MATRIX" --dir "$OUT" --output "$OUT/matrix.json"
