#!/bin/sh
# SPDX-License-Identifier: MIT
# Remove the vehicle gateway service and program files. Your data, configuration, backups and logs are KEPT unless
# you ask for --purge and confirm it (a final backup is made first and left in /root). The system user is kept
# (the Phase 10 gateway may use it too).
#   sudo ./deployment/raspberry-pi/uninstall.sh [--purge] [--yes]
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
PURGE=0
for a in "$@"; do case "$a" in --purge) PURGE=1 ;; --yes|-y) ASSUME_YES=1 ;; *) die "unknown option $a" ;; esac; done
need_root
confirm "remove the M17Link vehicle gateway service and program files from $OPT/releases?" || die "cancelled"
if have_systemd; then
  systemctl disable --now "$UNIT" "$BACKUP_UNIT" 2>/dev/null || true
fi
FINAL=""
if [ "$PURGE" = 1 ] && [ -L "$CURRENT" ] && [ -f "$DATA/gateway.sqlite3" ]; then
  FINAL=${ROOT:-}/root/m17link-vgw-final-backup-$(date -u +%Y%m%dT%H%M%SZ)
  mkdir -p "$FINAL"
  # the whole database, positions included: this copy stays here, and a rollback needs it
  WHOLE=$(vgw_whole_backup_flag)
  "$CURRENT/venv/bin/python" -m m17link_vgw backup $WHOLE --config "$CONFIG" --out "$FINAL/gateway.sqlite3" >/dev/null || \
    die "final backup failed: nothing was removed"
  cp "$CONFIG" "$FINAL/" 2>/dev/null || true
  chmod -R go-rwx "$FINAL"
fi
rm -f "$SYSTEMD_DIR/m17link-vgw.service" "$SYSTEMD_DIR/m17link-vgw-backup.service" "$SYSTEMD_DIR/m17link-vgw-backup.timer" \
      "$TMPFILES_DIR/m17link-vgw.conf"
have_systemd && systemctl daemon-reload
# only our releases: the Phase 10 gateway's $OPT/venv and anything else under $OPT stay
rm -rf "$RELEASES" "$CURRENT" "$OPT/previous" "$OPT/current.new"
rmdir "$OPT" 2>/dev/null || true
ok "service and program files removed"
if [ "$PURGE" = 1 ]; then
  info "purge would delete: $DATA $BACKUPS $CONFIG $ETC/vehicle-telegram.token (logs in $LOGS are shared and kept)"
  if confirm "permanently delete the gateway data, backups and configuration?"; then
    rm -rf "$DATA" "$BACKUPS"; rm -f "$CONFIG" "$CONFIG".bak-* "$ETC/vehicle-telegram.token"
    rmdir "$ETC" 2>/dev/null || true
    ok "data removed${FINAL:+; a final backup is in $FINAL}"
  else
    info "data kept"
  fi
else
  info "kept: $DATA, $BACKUPS, $CONFIG (use --purge to delete them)"
fi
