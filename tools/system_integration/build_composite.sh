#!/bin/sh
# Build the isolated composite integration worktree: develop + the open component PR heads, merged --no-ff, never
# pushed. Prints the exact SHAs (also written to <dir>/COMPOSITE_SHAS.json). Nothing here touches the PR branches.
#   usage: tools/system_integration/build_composite.sh [dir]   (default /tmp/m17link-composite)
# Default branch list (round 3): PR #23 Gateway, PR #46 experimental DATA ONLY receiver, PR #42 boot experience.
# PR #39/#40/#43/#45/#48 are merged into develop already. Override: SI_BRANCHES="...".
# A branch that conflicts is NOT dropped silently: if tools/system_integration/resolutions/<branch with / as _>.sh exists it is run
# in the composite worktree (it must leave a resolved tree), the result is committed and recorded as "merged-with-resolution"
# (the resolution file is the documentation of the unresolved upstream conflict); otherwise the merge is aborted and recorded
# as "CONFLICT".
set -eu
DIR=${1:-/tmp/m17link-composite}
HERE=$(cd "$(dirname "$0")" && pwd)
BRANCHES=${SI_BRANCHES:-"feature/gateway feature/rc2-aplmin feature/rc2-boot"}
git fetch -q origin develop $BRANCHES
[ -e "$DIR" ] && git worktree remove --force "$DIR" 2>/dev/null || true
git worktree add -q --detach "$DIR" origin/develop
cd "$DIR"
git config user.email composite@example.invalid; git config user.name composite
BASE=$(git rev-parse HEAD)
J="{\"develop\":\"$BASE\""
for b in $BRANCHES; do
  sha=$(git rev-parse "origin/$b")
  if git merge -q --no-ff -m "composite: $b" "origin/$b" >/dev/null 2>&1; then st=merged
  else
    res="$HERE/resolutions/$(echo "$b" | tr / _).sh"
    if [ -f "$res" ] && sh "$res" "$DIR"; then
      git add -A && git commit -q -m "composite: $b (with documented resolution)" && st=merged-with-resolution
    else git merge --abort; st=CONFLICT; fi
  fi
  echo "$b $sha $st"
  J="$J,\"$b\":{\"sha\":\"$sha\",\"merge\":\"$st\"}"
done
echo "$J,\"composite\":\"$(git rev-parse HEAD)\"}" > COMPOSITE_SHAS.json
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release >/dev/null && cmake --build build --target m17link_core >/dev/null
echo "develop $BASE"; echo "composite $(git rev-parse HEAD)"; echo "export SI_TREE=$DIR"
