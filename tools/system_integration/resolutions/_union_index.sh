#!/bin/sh
# Documented resolution helper: keep BOTH sides of every conflict hunk in docs/INDEX.md (a table of links; the
# upstream conflict is two adjacent new rows). Only docs/INDEX.md may be in conflict; anything else aborts (exit 1).
cd "$1" || exit 1
others=$(git diff --name-only --diff-filter=U | grep -v '^docs/INDEX.md$' || true)
[ -z "$others" ] || { echo "unresolvable conflicts: $others" >&2; exit 1; }
sed -i -e '/^<<<<<<< /d' -e '/^=======$/d' -e '/^>>>>>>> /d' docs/INDEX.md
