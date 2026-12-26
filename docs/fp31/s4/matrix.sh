#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Builds temporary checkouts of this HEAD with none, one or all of the S1, S2 and S6 files and tests each. No branch is
# merged or changed. usage (repository root, gateway environment active, npm ci done in gateway/frontend):
#   docs/fp31/s4/matrix.sh S1_SHA S2_SHA S6_SHA
set -uo pipefail
S1=$1; S2=$2; S6=$3
REPO=$(git rev-parse --show-toplevel)
TMP=$(mktemp -d); trap 'for d in "$TMP"/*; do git -C "$REPO" worktree remove --force "$d" 2>/dev/null; done; rm -rf "$TMP"' EXIT
rc=0
for combo in none S1 S2 S6 all; do
  d=$TMP/$combo
  git -C "$REPO" worktree add -q --detach "$d" HEAD || exit 1
  case $combo in none) set=;; all) set="$S1 $S2 $S6";; *) set=${!combo};; esac
  for sha in $set; do git -C "$REPO" diff --binary "$(git -C "$REPO" merge-base HEAD "$sha")" "$sha" | git -C "$d" apply --3way --whitespace=nowarn || exit 1; done
  cp -r "$REPO/gateway/frontend/node_modules" "$d/gateway/frontend/"
  [ -d "$REPO/build" ] && cp -r "$REPO/build" "$d/"
  export PYTHONPATH=$d/host/sdk/python:$d/updater:$d/gateway/vgw:$d/station_map:$d/sdr
  echo "== $combo: web"
  (cd "$d/gateway/frontend" && npm run typecheck >/dev/null && npm run build >"$TMP/$combo.web" 2>&1) || { echo "FAIL web"; rc=1; }
  grep -oE "(UpdatePage|GatewayCpsPage|index)-[A-Za-z0-9_-]+\.js" "$TMP/$combo.web" | sed 's/-[^-]*\.js$//' | sort | uniq -c | tr '\n' ' '; echo
  echo "== $combo: gateway feature, lease and contention tests"
  (cd "$d/gateway" && python -m pytest -q -p no:cacheprovider tests/integration/test_fp31_s4_*.py 2>&1 | tail -1) || rc=1
  if [ "$combo" = all ]; then
    echo "== all: whole gateway suite"
    (cd "$d/gateway" && python -m pytest -q -p no:cacheprovider tests -n 4 -m "not endurance" 2>&1 | grep -E "^FAILED|passed" | tail -8)
    echo "== all: tests/sdk tests/fp31_studio tests/station_map tests/sdr"
    for t in sdk fp31_studio station_map sdr fp31; do (cd "$d" && echo "$t: $(python -m pytest -q -p no:cacheprovider tests/$t 2>&1 | tail -1)"); done
  fi
done
exit $rc
