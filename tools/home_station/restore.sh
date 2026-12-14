#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Restore the home station's database from a backup: the backup is verified first (checksums, integrity, schema);
# the station is stopped while the file is replaced, and the database it replaces is kept as *.pre-restore-<time>.
# Configuration and secrets are NOT restored (backups hold only a redacted copy for reference).
#   sudo /opt/m17link-home/bin/restore.sh FILE --yes       [--root DIR] [--dry-run]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
FILE="" YES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=$(cd "$2" && pwd); shift 2 ;;
    --dry-run) DRY=1; shift ;;
    --yes) YES=1; shift ;;
    --no-systemd) SYSTEMD=0; shift ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) FILE=$1; shift ;;
  esac
done
paths
[ -n "$FILE" ] || die "which backup? restore.sh FILE --yes"
hs verify-backup "$FILE" || die "the backup did not verify: nothing was restored"
[ "$YES" = 1 ] || die "add --yes to replace the current database (it is kept as a .pre-restore copy)"
# only the station holds the database; the receiver keeps receiving into its session logs, ingested afterwards
UNITS_UP=$(active_units | grep -x m17link-home.service || true)
if use_systemd && [ -n "$UNITS_UP" ]; then run systemctl stop $UNITS_UP; fi
rc=0
hs restore --yes "$FILE" || rc=$?
if use_systemd && [ -n "$UNITS_UP" ]; then run systemctl start $UNITS_UP; fi
exit $rc
