#!/bin/sh
# Build the isolated composite integration worktree: develop + the open component PR heads, merged --no-ff, never
# pushed. Prints the exact SHAs (also written to <dir>/COMPOSITE_SHAS.json). Nothing here touches the PR branches.
#   usage: tools/system_integration/build_composite.sh [dir]   (default /tmp/m17link-composite)
# Round 6: firmware and SDK PRs (#42/#50/#51/#53/#55/#56/#58/#59) are merged into develop; open: Gateway #23, SDR #62, #63. Variants (round 4), SI_VARIANT=full (default) | stable:
#   stable = PR #23 Gateway, #42 boot, #55 messenger receipt race, #56 SDK host interfaces, #58 SDR round 7 (no draft firmware experiments)
#   full   = stable + #59 inbound position (draft) + draft PR #50 device roles + draft PR #51 GET_DEVICE + draft PR #53 identity record (#51 is STACKED on #50
#            and #53 on #51: each contains its base's commits, so merging in this order applies every change once)
# PR #39/#40/#43/#45/#46/#48/#49 are merged into develop already. Override the list: SI_BRANCHES="...".
# A branch that conflicts is NOT dropped silently: if tools/system_integration/resolutions/<branch with / as _>.sh exists it is run
# in the composite worktree (it must leave a resolved tree), the result is committed and recorded as "merged-with-resolution"
# (the resolution file is the documentation of the unresolved upstream conflict); otherwise the merge is aborted and recorded
# as "CONFLICT".
set -eu
DIR=${1:-/tmp/m17link-composite}
HERE=$(cd "$(dirname "$0")" && pwd)
case "${SI_VARIANT:-full}" in
  stable) DEFAULT="";;
  *) DEFAULT="";;
esac
BRANCHES=${SI_BRANCHES:-$DEFAULT}
git fetch -q origin develop $BRANCHES
[ -e "$DIR" ] && git worktree remove --force "$DIR" 2>/dev/null || true
git worktree add -q --detach "$DIR" "${SI_BASE:-origin/develop}"        # SI_BASE: another commit to start from
cd "$DIR"
# for these merges only: git config would change the whole repository, because a worktree shares its configuration
export GIT_AUTHOR_NAME=composite GIT_AUTHOR_EMAIL=composite@example.invalid GIT_COMMITTER_NAME=composite GIT_COMMITTER_EMAIL=composite@example.invalid
BASE=$(git rev-parse HEAD)
NAME=$([ -n "${SI_BASE:-}" ] && echo base || echo develop)
J="{\"$NAME\":\"$BASE\""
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
echo "$NAME $BASE"; echo "composite $(git rev-parse HEAD)"; echo "export SI_TREE=$DIR"
