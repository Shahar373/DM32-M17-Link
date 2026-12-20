#!/bin/sh
# SPDX-License-Identifier: MIT
# Stop the vehicle gateway service (a clean stop: queued messages stay queued, nothing is sent at the next start
# until an operator releases it).  --disable also stops it starting at boot.
#   sudo ./deployment/raspberry-pi/stop.sh [--disable]
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
need_root
have_systemd || die "systemd is not running here"
systemctl stop "$UNIT"
[ "${1:-}" = "--disable" ] && systemctl disable "$UNIT" "$BACKUP_UNIT" >/dev/null && info "disabled at boot"
ok "$UNIT stopped"
