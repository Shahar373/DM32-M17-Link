#!/bin/sh
# SPDX-License-Identifier: MIT
# Back up the vehicle gateway: a consistent SQLite copy (online, through the gateway's own backup command), the
# configuration file (no secrets: the Telegram token file is NOT copied) and the release name.
# Keeps the newest 14 backups in /var/lib/m17link-gateway/vehicle-backups; older ones are removed.
#   sudo ./deployment/raspberry-pi/backup.sh [--quiet] [--keep N]
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
Q=0; KEEP=14
while [ $# -gt 0 ]; do
  case "$1" in --quiet) Q=1; shift ;; --keep) KEEP=$2; shift 2 ;; *) die "unknown option $1" ;; esac
done
[ -L "$CURRENT" ] || die "not installed"
mkdir -p "$BACKUPS"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
D=$BACKUPS/$STAMP
mkdir -p "$D"
# the whole database, positions included: this copy stays here, and a rollback needs it
WHOLE=$(vgw_whole_backup_flag)
"$CURRENT/venv/bin/python" -m m17link_vgw backup $WHOLE --config "$CONFIG" --out "$D/gateway.sqlite3" >/dev/null
cp "$CONFIG" "$D/vehicle-gateway.toml"
current_release > "$D/release"
chmod -R go-rwx "$D"
[ -z "$ROOT" ] && [ "$(id -u)" = 0 ] && chown -R "$APP_USER:$APP_USER" "$D"
# rotation: keep the newest $KEEP backup directories (names sort by time)
find "$BACKUPS" -mindepth 1 -maxdepth 1 -type d -name "20*" | sort | head -n "-$KEEP" | while read -r old; do rm -rf "$old"; done
[ $Q = 1 ] || ok "backup $D"
