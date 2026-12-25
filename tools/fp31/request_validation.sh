#!/bin/sh
# SPDX-License-Identifier: MIT
# Make the temporary branch that starts .github/workflows/fp31-validation.yml. The branch is the current HEAD (the workflow and the
# harness) plus one commit that holds the request. The working tree, the index and the current branch are not touched.
#   tools/fp31/request_validation.sh CANDIDATE_SHA SUITES [MINUTES] [PROFILES] [PROFILE=SHA256 ...]
#   e.g. request_validation.sh 60333a17b346... gateway,lease,apps,storage,sdr 30
# It prints the push command and does not push: the runs cost runner time (validate.py estimate).
set -eu
cd "$(git rev-parse --show-toplevel)"
[ $# -ge 2 ] || { sed -n 3,8p "$0" >&2; exit 2; }
sha=$(git rev-parse --verify "$1^{commit}"); suites=$2; min=${3:-30}; prof=${4:-auto}
[ "$sha" = "$1" ] || { echo "give the full SHA: $sha" >&2; exit 2; }
if [ $# -ge 4 ]; then shift 4; else shift $#; fi
[ -z "$(git status --porcelain -- .github tools/fp31)" ] || { echo "commit the harness first" >&2; exit 1; }
f=$(mktemp); ix=$(mktemp -u); trap 'rm -f "$f" "$ix"' EXIT
python3 - "$sha" "$suites" "$min" "$prof" "$@" > "$f" <<'PY'
import json, sys
sha, suites, minutes, prof, *exp = sys.argv[1:]
print(json.dumps({"schema": "fp31.validation", "version": 1, "candidate": sha, "suites": suites.split(","), "minutes": int(minutes),
                  "profiles": prof.split(","), "expect": dict(e.split("=", 1) for e in exp)}, indent=1))
PY
python3 tools/fp31/validate.py plan "$f" >&2
blob=$(git hash-object -w "$f")
GIT_INDEX_FILE=$ix git read-tree HEAD
GIT_INDEX_FILE=$ix git update-index --add --cacheinfo "100644,$blob,.fp31-validation.json"
c=$(git commit-tree "$(GIT_INDEX_FILE=$ix git write-tree)" -p HEAD -m "Validation request: $suites of $(echo "$sha" | cut -c1-8) (temporary, never merged)")
b=validation/fp31-$(echo "$sha" | cut -c1-8)-$(date -u +%m%d%H%M%S)
echo "git push origin $c:refs/heads/$b"
