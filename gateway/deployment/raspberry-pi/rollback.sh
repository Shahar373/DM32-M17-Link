#!/bin/sh
# SPDX-License-Identifier: MIT
# Switch back to the previous release (or a named one) and restart the service. The database is left as it is;
# with --restore-db BACKUP_DIR the database from that backup is put back (the current one is kept beside it).
#   sudo ./deployment/raspberry-pi/rollback.sh [--to RELEASE] [--restore-db DIR]
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
TO=""; RESTORE=""
while [ $# -gt 0 ]; do
  case "$1" in --to) TO=$2; shift 2 ;; --restore-db) RESTORE=$2; shift 2 ;; --yes|-y) ASSUME_YES=1; shift ;;
    *) die "unknown option $1" ;; esac
done
need_root
[ -n "$TO" ] || TO=$(cat "$OPT/previous" 2>/dev/null || true)
[ -n "$TO" ] || { info "releases:"; ls -1 "$RELEASES"; die "no previous release recorded: use --to RELEASE"; }
[ -x "$RELEASES/$TO/venv/bin/python" ] || die "release $TO is not installed in $RELEASES"
NOW=$(current_release)
[ "$NOW" = "$TO" ] && die "$TO is already the current release"
if have_systemd; then systemctl stop "$UNIT" || true; fi
if [ -n "$RESTORE" ]; then
  [ -f "$RESTORE/gateway.sqlite3" ] || die "$RESTORE/gateway.sqlite3 not found"
  confirm "replace the database with $RESTORE/gateway.sqlite3 (the current one is kept as .before-rollback)?" || die "cancelled"
  STAMP=$(date -u +%Y%m%dT%H%M%SZ)
  for f in gateway.sqlite3 gateway.sqlite3-wal gateway.sqlite3-shm; do
    [ -f "$DATA/$f" ] && mv "$DATA/$f" "$DATA/$f.before-rollback-$STAMP"
  done
  install -m 0640 "$RESTORE/gateway.sqlite3" "$DATA/gateway.sqlite3"
  [ -z "$ROOT" ] && chown "$APP_USER:$APP_USER" "$DATA/gateway.sqlite3"
fi
ln -sfn "releases/$TO" "$OPT/current.new" && mv -Tf "$OPT/current.new" "$CURRENT"
[ -n "$NOW" ] && echo "$NOW" > "$OPT/previous"
ok "current -> releases/$TO"
if have_systemd && systemctl is-enabled --quiet "$UNIT"; then
  systemctl start "$UNIT"
  wait_healthy 60 && ok "$UNIT healthy on $TO" || die "not healthy: journalctl -u $UNIT -n 100 --no-pager"
fi
info "note: a database migrated by a newer release can be refused by an older one (schema too new): restore a backup with --restore-db"
