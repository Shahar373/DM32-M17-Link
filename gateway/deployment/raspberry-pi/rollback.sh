#!/bin/sh
# SPDX-License-Identifier: MIT
# Switch back to the previous release (or a named one) and restart the service. The database is left as it is;
# with --restore-db BACKUP_DIR the database from that backup is put back (the current one is kept beside it).
# Without --to, --restore-db goes to the release that made the backup. --only-if-needed: restore the database only when its schema is not
# the backup's. --restore-config: the configuration of the backup too, when it differs. Everything is checked before the service is stopped.
#   sudo ./deployment/raspberry-pi/rollback.sh [--to RELEASE] [--restore-db DIR [--only-if-needed] [--restore-config]]
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
TO=""; RESTORE=""; NEEDED=0; CONF=0
while [ $# -gt 0 ]; do
  case "$1" in --to) TO=$2; shift 2 ;; --restore-db) RESTORE=$2; shift 2 ;; --yes|-y) ASSUME_YES=1; shift ;;
    --only-if-needed) NEEDED=1; shift ;; --restore-config) CONF=1; shift ;;
    *) die "unknown option $1" ;; esac
done
need_root
schema() { "$PY" -c 'import sqlite3, sys
print(sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True).execute("SELECT value FROM meta WHERE key=?", ("schema_version",)).fetchone()[0])' "$1" 2>/dev/null || echo unknown; }
if [ -n "$RESTORE" ]; then
  [ -f "$RESTORE/gateway.sqlite3" ] || die "$RESTORE/gateway.sqlite3 not found"
  [ -n "$TO" ] || TO=$(cat "$RESTORE/release" 2>/dev/null || true)
fi
[ -n "$TO" ] || TO=$(cat "$OPT/previous" 2>/dev/null || true)
[ -n "$TO" ] || { info "releases:"; ls -1 "$RELEASES"; die "no previous release recorded: use --to RELEASE"; }
[ -x "$RELEASES/$TO/venv/bin/python" ] || die "release $TO is not installed in $RELEASES"
NOW=$(current_release)
[ "$NOW" = "$TO" ] && [ -z "$RESTORE" ] && die "$TO is already the current release"
C=$CONFIG; [ "$CONF" = 1 ] && [ -f "$RESTORE/vehicle-gateway.toml" ] && C=$RESTORE/vehicle-gateway.toml
if [ -f "$C" ] && ! WHY=$("$RELEASES/$TO/venv/bin/python" -c 'import sys; from m17link_vgw.config import load; load(sys.argv[1])' "$C" 2>&1); then
  printf '%s\n' "$WHY" | tail -n 5 >&2
  die "$TO does not accept $C, so it would not start (a section that is newer than it?). Nothing was changed. With a backup of that release: --restore-db DIR --restore-config"
fi
[ -z "$RESTORE" ] || vgw_say_backup_without_positions "$RESTORE/gateway.sqlite3"
[ -z "$RESTORE" ] || confirm "put back the database of $RESTORE (the current one is kept as .before-rollback)?" || die "cancelled"
if have_systemd; then systemctl stop "$UNIT" || true; fi
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
if [ "$CONF" = 1 ] && [ -f "$RESTORE/vehicle-gateway.toml" ] && ! cmp -s "$RESTORE/vehicle-gateway.toml" "$CONFIG"; then
  cp -p "$CONFIG" "$CONFIG.before-rollback-$STAMP" && cat "$RESTORE/vehicle-gateway.toml" > "$CONFIG"
  ok "the configuration of the backup is back; the other one is $CONFIG.before-rollback-$STAMP"
fi
if [ -n "$RESTORE" ] && [ "$NEEDED" = 1 ] && [ "$(schema "$RESTORE/gateway.sqlite3")" = "$(schema "$DATA/gateway.sqlite3")" ]; then
  info "the database has the same schema: it stays, with everything received since"
elif [ -n "$RESTORE" ]; then
  for f in gateway.sqlite3 gateway.sqlite3-wal gateway.sqlite3-shm; do
    [ -f "$DATA/$f" ] && mv "$DATA/$f" "$DATA/$f.before-rollback-$STAMP"
  done
  install -m 0640 "$RESTORE/gateway.sqlite3" "$DATA/gateway.sqlite3"
  [ -z "$ROOT" ] && chown "$APP_USER:$APP_USER" "$DATA/gateway.sqlite3"
fi
ln -sfn "releases/$TO" "$OPT/current.new" && mv -Tf "$OPT/current.new" "$CURRENT"
[ -n "$NOW" ] && [ "$NOW" != "$TO" ] && echo "$NOW" > "$OPT/previous"
ok "current -> releases/$TO"
if have_systemd && systemctl is-enabled --quiet "$UNIT"; then
  systemctl start "$UNIT"
  wait_healthy 60 && ok "$UNIT healthy on $TO" || die "not healthy: journalctl -u $UNIT -n 100 --no-pager"
fi
info "note: a database migrated by a newer release can be refused by an older one (schema too new): restore a backup with --restore-db"
