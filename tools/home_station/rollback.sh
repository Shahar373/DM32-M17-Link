#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Switch the M17Link Home Station back to an earlier installed release.
#
#   sudo /opt/m17link-home/bin/rollback.sh                    back to the release before the current one
#   sudo /opt/m17link-home/bin/rollback.sh --to releases/0.1.0-20261214120000
#   sudo /opt/m17link-home/bin/rollback.sh --restore-db FILE  also restore the database from a backup (needed when
#                                                             the newer release had already migrated the schema)
#   --list   show the installed releases; --root DIR, --dry-run as everywhere
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
TO="" DB="" LIST=0
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=$(cd "$2" && pwd); shift 2 ;;
    --dry-run) DRY=1; shift ;;
    --to) TO=$2; shift 2 ;;
    --restore-db) DB=$2; shift 2 ;;
    --no-systemd) SYSTEMD=0; shift ;;
    --list) LIST=1; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) die "unknown option $1" ;;
  esac
done
paths
CUR=$(current_release)
if [ "$LIST" = 1 ]; then
  ls -1t "$OPT/releases" | while read -r r; do
    printf '%s %s\n' "$([ "releases/$r" = "$CUR" ] && echo '*' || echo ' ')" "releases/$r"; done
  exit 0
fi
need_root_user
if [ -z "$TO" ]; then
  TO=$(state_get previous)
  [ -n "$TO" ] && [ "$TO" != "$CUR" ] || TO=$(ls -1t "$OPT/releases" | grep -v -x "$(basename "$CUR")" | head -n 1 | sed 's|^|releases/|')
fi
[ -n "$TO" ] && [ -d "$OPT/$TO" ] || die "no earlier release to roll back to (see --list)"
check_manifest "$OPT/$TO" || die "$TO does not match its SHA-256 manifest: not switching to it"
UNITS_UP=$(active_units)
if use_systemd && [ -n "$UNITS_UP" ]; then run systemctl stop $UNITS_UP; fi
switch_current "$TO"
if [ -n "$DB" ]; then
  hs restore --yes "$DB" || warn "the database was NOT restored from $DB (it is unchanged)"
fi
if use_systemd && [ -n "$UNITS_UP" ]; then run systemctl start $UNITS_UP; fi
write_state action=rollback release="$TO" previous="$CUR"
say "rolled back: current -> $TO (was $CUR)"
