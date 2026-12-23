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
B=$(find "$BACKUPS" -mindepth 1 -maxdepth 1 -type d -name "20*" | sort | tail -n 1)
WAS_ACTIVE=0; unit_active "$UNIT" && WAS_ACTIVE=1
title "Install"
ARGS=""; [ "$WAS_ACTIVE" = 1 ] && ARGS="--start"
# shellcheck disable=SC2086
if sh "$HERE/install.sh" $ARGS; then RC=0; else RC=$?; fi
if [ "$RC" != 0 ]; then
  warn "the new release did not start cleanly: rolling back to $OLD"
  # this release's own script: an older one does not know how to put the database back when its schema was raised
  if sh "$HERE/rollback.sh" --to "$OLD" --restore-db "$B" --only-if-needed --restore-config --yes; then
    die "upgrade failed; $OLD restored. The backup is $B"
  fi
  die "upgrade failed, and $OLD did not come back by itself: see the messages above. The backup is $B"
fi
ok "upgraded $OLD -> $(current_release)"
