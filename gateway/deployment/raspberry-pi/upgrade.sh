#!/bin/sh
# SPDX-License-Identifier: MIT
# Upgrade to the release this script belongs to: back up, install, restart, check health, and roll back
# automatically if the new release does not become healthy.
#   sudo ./m17link-vgw-<new>/deployment/raspberry-pi/upgrade.sh [--yes]
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
for a in "$@"; do case "$a" in --yes|-y) ASSUME_YES=1 ;; *) die "unknown option $a" ;; esac; done
need_root
[ -L "$CURRENT" ] || die "nothing installed yet: use install.sh"
OLD=$(current_release)
title "Backup before the upgrade"
sh "$CURRENT/deployment/raspberry-pi/backup.sh" || die "backup failed: not upgrading"
WAS_ACTIVE=0; unit_active "$UNIT" && WAS_ACTIVE=1
title "Install"
ARGS=""; [ "$WAS_ACTIVE" = 1 ] && ARGS="--start"
# shellcheck disable=SC2086
if sh "$HERE/install.sh" $ARGS; then RC=0; else RC=$?; fi
if [ "$RC" != 0 ]; then
  warn "the new release did not start cleanly: rolling back to $OLD"
  sh "$RELEASES/$OLD/deployment/raspberry-pi/rollback.sh" --to "$OLD" || true
  die "upgrade failed; $OLD restored. The backup is the newest directory in $BACKUPS"
fi
ok "upgraded $OLD -> $(current_release)"
