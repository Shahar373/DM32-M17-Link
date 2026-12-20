#!/bin/sh
# SPDX-License-Identifier: MIT
# Enable and start the vehicle gateway service, then wait for its health check.
#   sudo ./deployment/raspberry-pi/start.sh
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
need_root
have_systemd || die "systemd is not running here"
[ -L "$CURRENT" ] || die "not installed (run install.sh)"
"$CURRENT/venv/bin/python" -m m17link_vgw check-config --config "$CONFIG" || die "fix $CONFIG first"
if ! unit_active "$UNIT" && port_in_use "$PORT"; then die "port $PORT is in use by $(port_owner "$PORT" || echo 'another program')"; fi
systemctl enable "$UNIT" "$BACKUP_UNIT" >/dev/null
systemctl start "$UNIT"
if wait_healthy 60; then ok "$UNIT is running (release $(current_release))"
else die "not healthy after 60 s: journalctl -u $UNIT -n 100 --no-pager"; fi
