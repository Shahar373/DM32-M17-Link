#!/bin/sh
# SPDX-License-Identifier: MIT
# Fetch RadioFoundry main and PR 1593 at the pinned SHAs into firmware/_work (git-ignored).
# Nothing is copied into this repository; the trees stay upstream's (MIT).
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
. "$HERE/upstream.lock"
W=${M17LINK_FW_WORK:-$HERE/_work}
mkdir -p "$W"
if [ ! -d "$W/rf/.git" ]; then
	git clone --filter=blob:none "$RF_URL" "$W/rf"
fi
cd "$W/rf"
git fetch -q origin "$RF_MAIN_SHA" 2>/dev/null || git fetch -q origin main
# full SHAs are fetched directly (GitHub serves reachable commits by full SHA); the branch and the PR ref are fallbacks
git fetch -q "$RF_PR_URL" "$RF_PR_SHA" 2>/dev/null || git fetch -q "$RF_PR_URL" "$RF_PR_BRANCH" || true
git cat-file -e "$RF_PR_SHA^{commit}" 2>/dev/null || git fetch -q origin "refs/pull/$RF_PR/head" || true
git cat-file -e "$RF_MAIN_SHA^{commit}" || { echo "main $RF_MAIN_SHA not found" >&2; exit 1; }
git cat-file -e "$RF_PR_SHA^{commit}" || { echo "PR head $RF_PR_SHA not found (branch moved and SHA unreachable?)" >&2; exit 1; }
[ "$(git merge-base "$RF_MAIN_SHA" "$RF_PR_SHA")" = "$RF_PR_MERGE_BASE" ] || echo "warning: merge base differs from the lock" >&2
for name in main:$RF_MAIN_SHA pr:$RF_PR_SHA; do
	d=${name%%:*}; sha=${name#*:}
	if [ ! -d "$W/$d" ]; then
		git worktree add -q --detach "$W/$d" "$sha"
	fi
	(cd "$W/$d" && git checkout -q --detach "$sha" && git submodule update -q --init --depth 1)
	echo "$d: $(cd "$W/$d" && git log -1 --format='%h %s')"
done
