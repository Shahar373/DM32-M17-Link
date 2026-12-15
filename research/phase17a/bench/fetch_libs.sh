#!/bin/sh
# Fetch the pinned library sources into bench/_work/src (ignored by git). Research only.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
W=${BENCH_WORK:-$HERE/_work}; mkdir -p "$W/src"
grep -v '^#' "$HERE/libs.lock" | while read -r name url sha rest; do
  [ -n "$name" ] || continue
  d="$W/src/$name"
  if [ ! -d "$d/.git" ]; then git clone -q "$url" "$d"; fi
  (cd "$d" && git fetch -q origin "$sha" 2>/dev/null || true; git checkout -q "$sha")
  echo "$name $(cd "$d" && git rev-parse HEAD)"
done
