#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Phase 19B.7: Lean evaluation of Messenger V2 (docs/phase19b/LEAN_EVALUATION.md). BUILD only: it never flashes, never
# changes a profile's default and never writes firmware/stack_floors.json.
#
#   tools/messenger-simulator/lean_eval.sh [--skip-build] [OUT_DIR]
#
# Builds, in the prepared tree (firmware/scripts/build_profiles.sh --prepare first), four images:
#   lean            m17link-lean as shipped (Messenger V2 off)
#   lean-v2         m17link-lean plus CONFIG_M17LINK_MSG_V2=y, in its own build directory (evaluation only)
#   experimental    m17link-experimental (V2 on, the only profile that carries it)
#   integration     m17link-integration (V2 off)
# then for each: flash and static RAM (linker), every task's static stack (make stack-check), the stack gate against
# the committed floors (lean-v2 is held to the lean floors), linked Chats symbols and their size, and the Chats menu
# rows. Writes OUT_DIR/lean_eval.json and prints a table.
set -euo pipefail
HERE=$(cd "$(dirname "$0")/../.." && pwd)
SKIP=0
[ "${1-}" = --skip-build ] && { SKIP=1; shift; }
OUT=${1:-$HERE/build/lean-eval}
mkdir -p "$OUT"
SRC=${M17LINK_FW_TREE:-$HERE/firmware/_work/pr}
TC=${M17LINK_FW_WORK:-$HERE/firmware/_work}/toolchain/opt/csky-elf/bin/
BP=$HERE/firmware/scripts/build_profiles.sh
[ -x "${TC}csky-elf-gcc" ] || { echo "run firmware/scripts/fetch_toolchain.sh first" >&2; exit 1; }
[ -f "$SRC/.m17link-overlays" ] || { echo "run $BP --prepare first" >&2; exit 1; }

declare -A VARS DIR GATE
VARS[lean]=$("$BP" --vars m17link-lean);                 DIR[lean]=build/m17link-m17link-lean;         GATE[lean]=m17link-lean
VARS[lean-v2]="${VARS[lean]} CONFIG_M17LINK_MSG_V2=y";   DIR[lean-v2]=build/m17link-eval-lean-v2;      GATE[lean-v2]=m17link-lean
VARS[experimental]=$("$BP" --vars m17link-experimental); DIR[experimental]=build/m17link-m17link-experimental; GATE[experimental]=m17link-experimental
VARS[integration]=$("$BP" --vars m17link-integration);   DIR[integration]=build/m17link-m17link-integration; GATE[integration]=m17link-integration
ORDER="lean lean-v2 experimental integration"

cd "$SRC"
for p in $ORDER; do
	elf=${DIR[$p]}/rfoundry_dm32.elf
	# an existing tree only relinks (the linker's region report is needed every time); --skip-build is kept for
	# compatibility and changes nothing
	echo "=== build $p"
	rm -f "$elf"
	# shellcheck disable=SC2086
	make -s BOARD=dm32 BUILD="${DIR[$p]}" CSKY_GCC_DIR="$TC" ${VARS[$p]} -j"$(nproc)" 2>&1 | tee "$OUT/link-$p.txt" \
		| grep -E "FLASH:|RAM:|error|warning|\*\*\*" || true
	[ -f "$elf" ] || { echo "$p: no image" >&2; exit 1; }
	grep -qE "warning|error" "$OUT/link-$p.txt" && { echo "$p: the build printed warnings or errors" >&2; exit 1; }
	# shellcheck disable=SC2086
	make -s BOARD=dm32 BUILD="${DIR[$p]}" CSKY_GCC_DIR="$TC" ${VARS[$p]} stack-check > "$OUT/stack-$p.txt" 2>&1 \
		|| { echo "$p: stack-check failed (every task must fit)" >&2; cat "$OUT/stack-$p.txt" >&2; exit 1; }
	cp "${DIR[$p]}/rfoundry_dm32.map" "$OUT/$p.map"
	"${TC}csky-elf-nm" -S "$elf" > "$OUT/$p.nm"
	"${TC}csky-elf-size" -A "$elf" > "$OUT/$p.size"
done

gate=()
for p in $ORDER; do gate+=("${GATE[$p]}=$OUT/stack-$p.txt"); done
echo "=== stack gate (firmware/stack_floors.json; lean-v2 held to the lean floors)"
gate_rc=0
for g in "${gate[@]}"; do
	python3 "$HERE/tools/fwmatrix/stack_gate.py" --floors "$HERE/firmware/stack_floors.json" "$g" > "$OUT/gate-$(basename "${g#*=}" .txt).txt" 2>&1 || gate_rc=1
done

python3 - "$OUT" "$ORDER" "$gate_rc" <<'EOF'
import json, re, sys, os
out, order, gate_rc = sys.argv[1], sys.argv[2].split(), int(sys.argv[3])
res = {}
for p in order:
    link = open(f"{out}/link-{p}.txt").read()
    flash_l = int(re.search(r"FLASH:\s+(\d+) B", link).group(1)); ram_l = int(re.search(r"RAM:\s+(\d+) B", link).group(1))
    size = open(f"{out}/{p}.size").read()
    sec = {m.group(1): int(m.group(2)) for m in re.finditer(r"^(\S+)\s+(\d+)\s+\d+", size, re.M)}
    st = open(f"{out}/stack-{p}.txt").read()
    tasks = {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s+(\S+)\s+ok\s+stack\s+\d+\s+deepest\s+\d+\s+free\s+(\d+)", st, re.M)}
    chats, chats_b = 0, 0
    for l in open(f"{out}/{p}.nm"):
        f = l.split()
        if len(f) == 4 and re.match(r"(m17a_|v2_|ch_|th2_|vc_|sr_|qp_|ma_|ca_|mi_)", f[3]):
            chats += 1; chats_b += int(f[1], 16)
    gate = open(f"{out}/gate-stack-{p}.txt").read().strip().splitlines()
    res[p] = {"flash": flash_l, "ram": ram_l, "sections": sec, "ui_free": tasks.get("ui"), "tasks_free": tasks, "chats_symbols": chats,
              "chats_symbol_bytes": chats_b, "gate": gate[-1] if gate else ""}
json.dump(res, open(f"{out}/lean_eval.json", "w"), indent=1)
print(f"{'image':14s} {'flash':>8s} {'RAM':>8s} {'ui free':>8s} {'min free':>9s} {'chats syms':>10s} {'bytes':>7s}")
for p in order:
    r = res[p]
    print(f"{p:14s} {r['flash']:8d} {r['ram']:8d} {r['ui_free'] or 0:8d} {min(r['tasks_free'].values()):9d} "
          f"{r['chats_symbols']:10d} {r['chats_symbol_bytes']:7d}")
print("stack gate:", "PASS" if gate_rc == 0 else "FAIL (see gate-*.txt)")
EOF
exit "$gate_rc"
