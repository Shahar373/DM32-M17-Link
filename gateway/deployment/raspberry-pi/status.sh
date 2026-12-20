#!/bin/sh
# SPDX-License-Identifier: MIT
# Show the state of the vehicle gateway: release, service, health, disk use and recent log lines. Read only.
#   ./deployment/raspberry-pi/status.sh
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
title "Release"
info "current: $(current_release || true)"
[ -f "$OPT/previous" ] && info "previous: $(cat "$OPT/previous")"
[ -f "$CURRENT/RELEASE" ] && sed 's/^/  /' "$CURRENT/RELEASE"
title "Service"
if have_systemd; then
  systemctl --no-pager --lines=0 status "$UNIT" 2>/dev/null | sed -n '1,6p' || true
  systemctl list-timers --no-pager "$BACKUP_UNIT" 2>/dev/null | sed -n '1,2p' || true
fi
if health; then ok "health check: ok"; else warn "health check: no answer"; fi
title "Disk"
du -sh "$DATA" "$BACKUPS" "$LOGS" 2>/dev/null || true
df -h "$(dirname "$DATA")" 2>/dev/null | tail -n 1
if have_systemd; then title "Last log lines"; journalctl -u "$UNIT" -n 15 --no-pager 2>/dev/null || true; fi
