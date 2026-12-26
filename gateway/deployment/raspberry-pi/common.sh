# SPDX-License-Identifier: MIT
# shellcheck shell=sh disable=SC2034
# Shared settings and helpers for the M17Link vehicle gateway deployment scripts. Sourced, never run.
# Every path can be moved under a test root with M17VGW_ROOT=/some/dir (used by the CI dry-run test).
set -eu

ROOT=${M17VGW_ROOT:-}
APP_USER=${M17VGW_USER:-m17gw}
UNIT=m17link-vgw.service
BACKUP_UNIT=m17link-vgw-backup.timer
PHASE10_UNIT=m17link-gateway.service
OPT=$ROOT/opt/m17link-gateway
RELEASES=$OPT/releases
CURRENT=$OPT/current
ETC=$ROOT/etc/m17link-gateway
CONFIG=$ETC/vehicle-gateway.toml
DATA=$ROOT/var/lib/m17link-gateway/vehicle
BACKUPS=$ROOT/var/lib/m17link-gateway/vehicle-backups
LOGS=$ROOT/var/log/m17link-gateway
SYSTEMD_DIR=$ROOT/etc/systemd/system
TMPFILES_DIR=$ROOT/etc/tmpfiles.d
PORT=${M17VGW_PORT:-8480}
PY=${PYTHON:-python3}
HERE=$(cd "$(dirname "$0")" && pwd)

if [ -t 1 ]; then B=$(printf '\033[1m'); R=$(printf '\033[31m'); G=$(printf '\033[32m'); Y=$(printf '\033[33m'); N=$(printf '\033[0m')
else B=""; R=""; G=""; Y=""; N=""; fi
info() { printf '%s\n' "$*"; }
ok()   { printf '%s[ok]%s %s\n' "$G" "$N" "$*"; }
warn() { printf '%s[warn]%s %s\n' "$Y" "$N" "$*" >&2; }
die()  { printf '%s[error]%s %s\n' "$R" "$N" "$*" >&2; exit 1; }
title(){ printf '\n%s== %s ==%s\n' "$B" "$*" "$N"; }

# systemd is used only on a real install (no test root) and only where it is running
have_systemd() { [ -z "$ROOT" ] && command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; }
need_root() {
  [ -n "$ROOT" ] && return 0
  [ "$(id -u)" = 0 ] || die "run this with sudo (it changes /opt, /etc and systemd)"
}
# confirm "question" -> 0 when the answer is yes; --yes on the command line answers yes
ASSUME_YES=${ASSUME_YES:-0}
confirm() {
  [ "$ASSUME_YES" = 1 ] && return 0
  [ -t 0 ] || return 1
  printf '%s [y/N] ' "$1"; read -r a; case "$a" in y|Y|yes|YES) return 0 ;; *) return 1 ;; esac
}
current_release() { [ -L "$CURRENT" ] && basename "$(readlink "$CURRENT")" || true; }
port_owner() {  # prints the process listening on TCP port $1, if any
  if command -v ss >/dev/null 2>&1; then ss -Hltnp "sport = :$1" 2>/dev/null | sed -n 's/.*users:((\("[^"]*"\).*/\1/p' | head -n 1
  fi
}
port_in_use() { command -v ss >/dev/null 2>&1 && [ -n "$(ss -Hltn "sport = :$1" 2>/dev/null)" ]; }
unit_active() { have_systemd && systemctl is-active --quiet "$1"; }
unit_exists() { have_systemd && systemctl cat "$1" >/dev/null 2>&1; }
health() {  # health URL check against the local port; returns 0 when /api/v1/health answers ok
  "${PY}" - "$CONFIG" "$PORT" <<'PYEOF'
import json, sys, tomllib, urllib.request
host, port = "127.0.0.1", int(sys.argv[2])
try:
    with open(sys.argv[1], "rb") as f:
        srv = tomllib.load(f).get("server", {})
    host, port = srv.get("host", host), int(srv.get("port", port))
except Exception:
    pass
if host in ("0.0.0.0", "::", ""):
    host = "127.0.0.1"
try:
    with urllib.request.urlopen(f"http://{host}:{port}/api/v1/health", timeout=5) as r:
        sys.exit(0 if json.load(r).get("ok") is True else 1)
except Exception:
    sys.exit(1)
PYEOF
}
wait_healthy() {  # wait_healthy SECONDS
  i=0; while [ "$i" -lt "$1" ]; do health && return 0; sleep 2; i=$((i + 2)); done; return 1
}

# --whole-local where the installed gateway knows it; an earlier one always copies everything.
vgw_whole_backup_flag() {
  "$CURRENT/venv/bin/python" -m m17link_vgw backup --help 2>/dev/null | grep -q -- --whole-local && echo --whole-local
  return 0
}

# A backup without coordinates says so; restoring it brings no stored positions back.
vgw_say_backup_without_positions() {
  "$CURRENT/venv/bin/python" - "$1" <<'PY' || true
import json, sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
r = db.execute("SELECT value FROM kv WHERE key='backup.location'").fetchone()
if r and not json.loads(r[0]).get("contains_coordinates", True):
    print("WARNING: this backup holds no coordinates: the positions stored until now will not be in the restored database.")
PY
}
