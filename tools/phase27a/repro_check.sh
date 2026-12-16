#!/bin/sh
# Phase 27A (a copy of tools/phase25b/repro_check.sh that measures with tools/phase27a/rc1_matrix.py): build one
# evaluation configuration twice from two independent clean worktrees and compare the images.
#
#   tools/phase27a/repro_check.sh <commit> <config> <scratch-dir> [out.json]
#
# Needs M17LINK_FW_WORK with the toolchain and the RadioFoundry clone (firmware/scripts/fetch_radiofoundry.sh).
# For each of two runs: a fresh `git worktree` of <commit> from this repository, a fresh `git worktree` of the pinned
# RadioFoundry PR commit (firmware/upstream.lock), `build_profiles.sh --prepare` into it, then
# `tools/phase27a/rc1_matrix.py --only <config>` (D = m17link-preview as shipped, RC1). Nothing is shared between the runs except the toolchain and the
# git object stores; the RadioFoundry submodules are checked out fresh in each tree. Prints PASS when the two image
# SHA-256 values are equal (BUILD; nothing is flashed).
set -eu
COMMIT=$1; CONFIG=$2; SCRATCH=$3; OUT=${4:-$SCRATCH/repro.json}
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
: "${M17LINK_FW_WORK:?set M17LINK_FW_WORK}"
RF_PR_SHA=$(sed -n 's/^RF_PR_SHA=\([0-9a-f]*\).*/\1/p' "$ROOT/firmware/upstream.lock")
RFGIT=$M17LINK_FW_WORK/rf
mkdir -p "$SCRATCH"
for n in 1 2; do
  src=$SCRATCH/src$n; tree=$SCRATCH/rf$n
  [ -e "$src" ] && { echo "$src exists; use an empty scratch dir" >&2; exit 2; }
  git -C "$ROOT" worktree add -q --detach "$src" "$COMMIT"
  git -C "$RFGIT" worktree add -q --detach "$tree" "$RF_PR_SHA"
  git -C "$tree" submodule update --init -q   # the pinned submodule commits, checked out fresh for each run
  start=$(date +%s)
  M17LINK_FW_TREE=$tree "$src/firmware/scripts/build_profiles.sh" --prepare > "$SCRATCH/prepare$n.log" 2>&1
  M17LINK_FW_TREE=$tree python3 "$src/tools/phase27a/rc1_matrix.py" --only "$CONFIG" --out "$SCRATCH/eval$n.json" \
    > "$SCRATCH/eval$n.log" 2>&1
  echo $(( $(date +%s) - start )) > "$SCRATCH/seconds$n"
done
python3 - "$SCRATCH" "$CONFIG" "$COMMIT" "$OUT" <<'EOF'
import json, sys, pathlib
s, cfg, commit, out = sys.argv[1:]
p = pathlib.Path(s)
r = [json.loads((p / f"eval{n}.json").read_text())["configs"][0] for n in (1, 2)]
secs = [int((p / f"seconds{n}").read_text()) for n in (1, 2)]
keys = ("image_sha256", "flash_used", "ram_used", "data", "bss", "toolchain", "make_vars", "stack_gate", "warnings")
res = {"evidence": "BUILD", "commit": commit, "config": cfg, "runs": [{k: x.get(k) for k in keys} | {"seconds": t}
       for x, t in zip(r, secs)], "identical": r[0]["image_sha256"] == r[1]["image_sha256"] and r[0]["image_sha256"] is not None}
pathlib.Path(out).write_text(json.dumps(res, indent=1) + "\n")
print(("PASS" if res["identical"] else "FAIL") + f": {cfg} {r[0]['image_sha256']} / {r[1]['image_sha256']}")
sys.exit(0 if res["identical"] else 1)
EOF
