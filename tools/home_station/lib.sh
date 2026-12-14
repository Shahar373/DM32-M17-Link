# SPDX-License-Identifier: MIT
# Shared helpers for the M17Link Home Station scripts (sourced, not run).
#
# Every script takes --root DIR: everything is then done under DIR (a staging tree for tests and packaging) and
# nothing outside it is touched: no user is created, no systemctl is run. --dry-run prints each step and changes
# nothing at all.

ROOT=${ROOT:-}
DRY=${DRY:-0}
SYSTEMD=${SYSTEMD:-auto}
SVC_USER=m17link

say()  { printf '%s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# run a command, or only print it with --dry-run
run() {
  if [ "$DRY" = 1 ]; then
    printf '[dry-run]'; printf ' %q' "$@"; printf '\n'
  else
    "$@"
  fi
}

# paths, all under ROOT
paths() {
  OPT=$ROOT/opt/m17link-home
  ETC=$ROOT/etc/m17link-home
  VAR=$ROOT/var/lib/m17link-home
  UNITS=$ROOT/etc/systemd/system
  TMPF=$ROOT/etc/tmpfiles.d
  STATE=$VAR/install-state.json
}

# systemd and user management only for a real install (no --root), as root, with systemd present
use_systemd() {
  case "$SYSTEMD" in
    0) return 1 ;;
    1) return 0 ;;
  esac
  [ -z "$ROOT" ] && [ "$(id -u)" = 0 ] && command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]
}

real_install() { [ -z "$ROOT" ]; }

need_root_user() {
  if real_install && [ "$DRY" != 1 ] && [ "$(id -u)" != 0 ]; then
    die "run as root (sudo), or give --root DIR for a staging install, or --dry-run"
  fi
}

# the version of a source tree (home_station/m17link_home/__init__.py)
src_version() {
  sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1/home_station/m17link_home/__init__.py"
}

# SHA-256 manifest of a tree (relative paths, sorted), and its check
make_manifest() {
  (cd "$1" && find . -type f ! -name MANIFEST.sha256 ! -path './venv/*' -print0 | LC_ALL=C sort -z |
    xargs -0 sha256sum) > "$1/MANIFEST.sha256"
}
check_manifest() {
  [ -f "$1/MANIFEST.sha256" ] || { warn "no manifest in $1"; return 1; }
  (cd "$1" && sha256sum --quiet --strict -c MANIFEST.sha256)
}

current_release() {
  [ -L "$OPT/current" ] && readlink "$OPT/current" || true
}

# atomic switch of the "current" symlink
switch_current() {
  run ln -sfn "$1" "$OPT/current.new"
  run mv -T "$OPT/current.new" "$OPT/current"
}

write_state() {   # write_state KEY=VALUE ... as a small JSON object
  [ "$DRY" = 1 ] && { say "[dry-run] record install state: $*"; return; }
  python3 - "$STATE" "$@" <<'PY'
import json, sys, time, os
p = sys.argv[1]
try:
    s = json.load(open(p))
except (OSError, ValueError):
    s = {}
for kv in sys.argv[2:]:
    k, _, v = kv.partition("=")
    s[k] = v
s["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
h = s.setdefault("history", [])
h.append({"at": s["updated_at"], **{k: v for k, v in (x.partition("=")[::2] for x in sys.argv[2:])}})
del h[:-20]
tmp = p + ".tmp"
with open(tmp, "w") as f:
    json.dump(s, f, indent=1)
os.replace(tmp, p)
PY
}

# run the installed launcher against the installed configuration, as the service user on a real install
hs() {
  local cmd=("$OPT/bin/m17link-home" --config "$ETC/home.toml" "$@")
  if use_systemd && [ "$(id -u)" = 0 ] && id "$SVC_USER" >/dev/null 2>&1; then
    run runuser -u "$SVC_USER" -- "${cmd[@]}"
  else
    run "${cmd[@]}"
  fi
}

# the station units that are active now (so that exactly those are restarted later)
active_units() {
  use_systemd || return 0
  local u
  for u in m17link-home-receiver.service m17link-home.service; do
    systemctl is-active --quiet "$u" && printf '%s\n' "$u"
  done
  return 0
}

state_get() {   # state_get KEY
  python3 -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))
except Exception: print("")' "$STATE" "$1"
}

# the dashboard's port from the configuration (for the health check after an upgrade)
config_port() {
  python3 - "$ETC/home.toml" <<'PY'
import sys
try:
    import tomllib
    print(tomllib.load(open(sys.argv[1], "rb")).get("dashboard", {}).get("port", 8020))
except Exception:
    print(8020)
PY
}
