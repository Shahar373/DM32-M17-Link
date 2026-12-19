#!/bin/sh
# Build the isolated composite integration worktree: develop + the open component PR heads, merged --no-ff, never
# pushed. Prints the exact SHAs (also written to <dir>/COMPOSITE_SHAS.json). Nothing here touches the PR branches.
#   usage: tools/system_integration/build_composite.sh [dir]   (default /tmp/m17link-composite)
# Branch list (reliable messaging, PR #40, is merged into develop; PR #45 = firmware gateway-interop). Override: SI_BRANCHES="...".
set -eu
DIR=${1:-/tmp/m17link-composite}
BRANCHES=${SI_BRANCHES:-"feature/gateway feature/sdr-offline-integration feature/rc2-gateway-interop"}
git fetch -q origin develop $BRANCHES
[ -e "$DIR" ] && git worktree remove --force "$DIR" 2>/dev/null || true
git worktree add -q --detach "$DIR" origin/develop
cd "$DIR"
git config user.email composite@example.invalid; git config user.name composite
BASE=$(git rev-parse HEAD)
J="{\"develop\":\"$BASE\""
for b in $BRANCHES; do
  sha=$(git rev-parse "origin/$b")
  if git merge -q --no-ff -m "composite: $b" "origin/$b"; then st=merged; else git merge --abort; st=CONFLICT; fi
  echo "$b $sha $st"
  J="$J,\"$b\":{\"sha\":\"$sha\",\"merge\":\"$st\"}"
done
echo "$J,\"composite\":\"$(git rev-parse HEAD)\"}" > COMPOSITE_SHAS.json
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release >/dev/null && cmake --build build --target m17link_core >/dev/null
echo "develop $BASE"; echo "composite $(git rev-parse HEAD)"; echo "export SI_TREE=$DIR"
