#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Remove the M17Link Home Station's programs and services. Operator data is KEPT unless asked for explicitly.
#
#   sudo /opt/m17link-home/bin/uninstall.sh                     remove programs, units; keep configuration and data
#   sudo .../uninstall.sh --purge-data --yes-delete-my-data      also delete /var/lib/m17link-home (messages, backups)
#   sudo .../uninstall.sh --purge-config --yes-delete-my-data    also delete /etc/m17link-home (incl. token files)
#   --remove-user   also remove the m17link system user;  --root DIR, --dry-run as everywhere
# Backups in /var/lib/m17link-home/backups are data: copy them elsewhere before --purge-data.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
PDATA=0 PCONF=0 YES=0 RMUSER=0
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=$(cd "$2" && pwd); shift 2 ;;
    --dry-run) DRY=1; shift ;;
    --purge-data) PDATA=1; shift ;;
    --purge-config) PCONF=1; shift ;;
    --yes-delete-my-data) YES=1; shift ;;
    --remove-user) RMUSER=1; shift ;;
    --no-systemd) SYSTEMD=0; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) die "unknown option $1" ;;
  esac
done
paths
need_root_user
if { [ "$PDATA" = 1 ] || [ "$PCONF" = 1 ]; } && [ "$YES" != 1 ]; then
  die "--purge-data / --purge-config delete operator data: add --yes-delete-my-data to confirm. Nothing was removed."
fi
UNITS_ALL=(m17link-home-backup.timer m17link-home-backup.service m17link-home.service m17link-home-receiver.service)
if use_systemd; then
  run systemctl disable --now "${UNITS_ALL[@]}" 2>/dev/null || true
fi
for u in "${UNITS_ALL[@]}"; do run rm -f "$UNITS/$u"; done
run rm -f "$TMPF/m17link-home.conf"
use_systemd && run systemctl daemon-reload
run rm -rf "$OPT"
say "removed the programs and services"
if [ "$PDATA" = 1 ]; then run rm -rf "$VAR"; say "DELETED $VAR (messages, stations, backups)"; else say "kept $VAR (your messages, stations and backups)"; fi
if [ "$PCONF" = 1 ]; then run rm -rf "$ETC"; say "DELETED $ETC"; else say "kept $ETC (your configuration and token files)"; fi
if [ "$RMUSER" = 1 ] && use_systemd && id "$SVC_USER" >/dev/null 2>&1; then run userdel "$SVC_USER"; fi
exit 0
