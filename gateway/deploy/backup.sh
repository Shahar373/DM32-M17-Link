#!/bin/sh
# SPDX-License-Identifier: MIT
# An online, consistent backup (SQLite backup API + integrity check); keeps the newest 14. Safe while running.
#   deploy/backup.sh [DEST_DIR]      e.g. from a daily systemd timer or cron
set -eu
DEST=${1:-/var/lib/m17link-gateway/backups}
mkdir -p "$DEST"
F="$DEST/gateway-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
# the whole database: this copy stays on this computer, and a rollback needs it (an earlier program has no such flag)
WHOLE=
/opt/m17link-gateway/venv/bin/m17link-gateway backup --help 2>/dev/null | grep -q -- --whole-local && WHOLE=--whole-local
/opt/m17link-gateway/venv/bin/m17link-gateway --config /etc/m17link-gateway/gateway.toml backup $WHOLE "$F"
ls -1t "$DEST"/gateway-*.sqlite3 2>/dev/null | tail -n +15 | xargs -r rm -f
