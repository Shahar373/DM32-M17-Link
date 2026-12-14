#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Upgrade an installed M17Link Home Station, with a backup first and an automatic rollback when the new release
# does not come up healthy.
#
#   sudo /opt/m17link-home/bin/upgrade.sh --source /path/to/checkout
#   sudo /opt/m17link-home/bin/upgrade.sh --tarball m17link-home-0.2.0.tar.gz --sha256 HEX --version 0.2.0
#   tools/home_station/upgrade.sh --root /tmp/stage --no-venv           (staging test)
#   ... --dry-run                                                        print every step, change nothing
#
# Steps: 1 backup of the database (refuses to continue if it fails, unless --skip-backup); 2 stage and switch to the
# new release with install.sh (configuration files are never overwritten); 3 check the existing configuration with
# the NEW code; 4 restart exactly the services that were running; 5 health check (systemd state and the dashboard's
# /api/v1/livez). If 3 or 5 fails: switch back to the previous release and restart it (rollback.sh). Transmit
# authorization is never touched: the home station holds none, and the gateway resets it on every restart.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
PASS=() SKIP_BACKUP=0 TIMEOUT=60 FAIL_HEALTH=${M17HOME_TEST_FAIL_HEALTH:-0}
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=$(cd "$2" && pwd); PASS+=(--root "$ROOT"); shift 2 ;;
    --dry-run) DRY=1; PASS+=(--dry-run); shift ;;
    --skip-backup) SKIP_BACKUP=1; shift ;;
    --health-timeout) TIMEOUT=$2; shift 2 ;;
    --no-systemd) SYSTEMD=0; PASS+=(--no-systemd); shift ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) PASS+=("$1"); shift ;;
  esac
done
paths
need_root_user
OLD=$(current_release)
[ -n "$OLD" ] || die "no installed release under $OPT (use install.sh for a first install)"
PROFILE=$(state_get profile); PROFILE=${PROFILE:-receive-only}
say "upgrading from $OLD"

# 1. backup
BK=""
if [ "$SKIP_BACKUP" = 0 ] && [ -f "$VAR/home.sqlite3" ]; then
  if [ "$DRY" = 1 ]; then
    hs backup --tag pre-upgrade
  else
    OUT=$(hs backup --tag pre-upgrade) || die "the pre-upgrade backup failed: nothing was changed"
    BK=$(printf '%s\n' "$OUT" | sed -n 's/.*"file": "\([^"]*\)".*/\1/p' | head -n 1)
    say "pre-upgrade backup: ${BK:-done}"
  fi
fi

# 2. stage and switch
UNITS_UP=$(active_units)
"$HERE/install.sh" --profile "$PROFILE" "${PASS[@]}"
[ "$DRY" = 1 ] && { say "[dry-run] then: check-config with the new release, restart ${UNITS_UP:-nothing}, health check"; exit 0; }
NEW=$(current_release)
write_state action=upgrade previous="$OLD" release="$NEW" pre_upgrade_backup="$BK"

rollback() {
  warn "$1: rolling back to $OLD"
  "$HERE/rollback.sh" ${ROOT:+--root "$ROOT"} --to "$OLD" $([ "$SYSTEMD" = 0 ] && echo --no-systemd)
  die "upgrade failed ($1); $OLD is running again. The pre-upgrade backup is ${BK:-not needed (no database)}"
}

# 3. the existing configuration with the new code
hs check-config || rollback "the new release rejects the existing configuration"

# 4. restart what was running
if use_systemd && [ -n "$UNITS_UP" ]; then
  run systemctl restart $UNITS_UP
fi

# 5. health
healthy() {
  [ "$FAIL_HEALTH" = 1 ] && return 1          # tests: simulate a release that does not come up
  if use_systemd && [ -n "$UNITS_UP" ]; then
    local u
    for u in $UNITS_UP; do systemctl is-active --quiet "$u" || return 1; done
    case "$UNITS_UP" in
      *m17link-home.service*)
        python3 -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:$(config_port)/api/v1/livez', timeout=3)" \
          2>/dev/null || return 1 ;;
    esac
  else
    hs integrity >/dev/null 2>&1 || [ ! -f "$VAR/home.sqlite3" ] || return 1
  fi
  return 0
}
end=$(( $(date +%s) + TIMEOUT ))
until healthy; do
  [ "$(date +%s)" -lt "$end" ] || rollback "the new release did not become healthy in ${TIMEOUT} s"
  sleep 2
done
say "upgrade complete: $NEW is running${UNITS_UP:+ ($(echo $UNITS_UP))}"
