#!/bin/sh
# SPDX-License-Identifier: MIT
# Upgrade in place: back up the database, install the new code, restart. The schema migrates on start.
set -eu
SRC=$(cd "$(dirname "$0")/../.." && pwd)
CONF=/etc/m17link-gateway/gateway.toml
BIN=/opt/m17link-gateway/venv/bin/m17link-gateway
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p /var/lib/m17link-gateway/backups
"$BIN" --config "$CONF" backup "/var/lib/m17link-gateway/backups/pre-upgrade-$STAMP.sqlite3"
systemctl stop m17link-gateway
/opt/m17link-gateway/venv/bin/pip install --quiet --upgrade "$SRC/host/sdk/python" "$SRC/gateway"
sh "$SRC/gateway/deploy/build-native.sh" /opt/m17link-gateway/venv
install -m 0755 "$SRC/gateway/deploy/backup.sh" /opt/m17link-gateway/bin/backup.sh
install -m 0644 "$SRC/gateway/deploy/m17link-gateway.service" /etc/systemd/system/m17link-gateway.service
systemctl daemon-reload
systemctl start m17link-gateway
echo "upgraded; backup: /var/lib/m17link-gateway/backups/pre-upgrade-$STAMP.sqlite3"
