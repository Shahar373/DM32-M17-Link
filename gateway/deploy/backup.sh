#!/bin/sh
# SPDX-License-Identifier: MIT
# An online, consistent backup (SQLite backup API + integrity check); keeps the newest 14. Safe while running.
#   deploy/backup.sh [DEST_DIR]      e.g. from a daily systemd timer or cron
set -eu
DEST=${1:-/var/lib/m17link-gateway/backups}
mkdir -p "$DEST"
F="$DEST/gateway-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
/opt/m17link-gateway/venv/bin/m17link-gateway --config /etc/m17link-gateway/gateway.toml backup "$F"
ls -1t "$DEST"/gateway-*.sqlite3 2>/dev/null | tail -n +15 | xargs -r rm -f
