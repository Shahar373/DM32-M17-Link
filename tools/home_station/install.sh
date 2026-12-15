#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Install the M17Link Home Station (docs/home-station/RASPBERRY_PI_INSTALL.md).
#
#   sudo tools/home_station/install.sh [--profile receive-only|gateway] [--enable]
#   tools/home_station/install.sh --root /tmp/stage --no-venv        a staging install (tests, packaging)
#   tools/home_station/install.sh --dry-run                          print every step, change nothing
#   sudo tools/home_station/install.sh --tarball m17link-home-0.1.0.tar.gz --sha256 HEX --version 0.1.0
#
# What it does: stages a new release under /opt/m17link-home/releases/<version>-<time>/ (source tree, SHA-256
# manifest, a Python virtual environment, the native core library), points /opt/m17link-home/current at it, installs
# the launcher, the systemd units and the tmpfiles entry, creates the m17link system user, and writes example
# configuration files ONLY where none exist. It never overwrites a configuration file (a newer example is written
# beside it as *.example-<version>), never creates a token or a password, never asks for or stores a Telegram token,
# never opens a firewall or router port, and does not start anything unless --enable is given.
# It does not install SDRplay's API or SDRconnect (their licence forbids redistribution): see HARDWARE_SUPPORT.md.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"

SOURCE=$(cd "$HERE/../.." && pwd)
TARBALL="" SHA="" PIN="" PROFILE=receive-only VENV=1 PY=${PYTHON:-python3} WHEELS="" ENABLE=0 KEEP=3 NATIVE=1
usage() { sed -n '2,18p' "$0"; }
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=$(mkdir -p "$2" && cd "$2" && pwd); shift 2 ;;
    --dry-run) DRY=1; shift ;;
    --source) SOURCE=$(cd "$2" && pwd); shift 2 ;;
    --tarball) TARBALL=$2; shift 2 ;;
    --sha256) SHA=$2; shift 2 ;;
    --version) PIN=$2; shift 2 ;;
    --profile) PROFILE=$2; shift 2 ;;
    --no-venv) VENV=0; shift ;;
    --no-native) NATIVE=0; shift ;;
    --python) PY=$2; shift 2 ;;
    --wheelhouse) WHEELS=$2; shift 2 ;;
    --enable) ENABLE=1; shift ;;
    --no-systemd) SYSTEMD=0; shift ;;
    --keep) KEEP=$2; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option $1 (see --help)" ;;
  esac
done
case "$PROFILE" in receive-only|gateway) ;; *) die "--profile is receive-only or gateway" ;; esac
paths
need_root_user

# ---- 1. the source: a checkout, or a release tarball checked against its SHA-256 ----------------------------------
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
if [ -n "$TARBALL" ]; then
  [ -f "$TARBALL" ] || die "no such tarball: $TARBALL"
  if [ -z "$SHA" ] && [ -f "$TARBALL.sha256" ]; then SHA=$(cut -d' ' -f1 < "$TARBALL.sha256"); fi
  [ -n "$SHA" ] || die "a tarball needs --sha256 HEX (or a $TARBALL.sha256 file beside it)"
  GOT=$(sha256sum "$TARBALL" | cut -d' ' -f1)
  [ "$GOT" = "$SHA" ] || die "SHA-256 mismatch for $TARBALL: expected $SHA, got $GOT. Nothing was installed."
  say "tarball SHA-256 verified"
  tar -xzf "$TARBALL" -C "$WORK"
  SOURCE=$(find "$WORK" -mindepth 1 -maxdepth 1 -type d | head -n 1)
fi
[ -f "$SOURCE/home_station/m17link_home/__init__.py" ] || die "$SOURCE is not an M17Link source tree"
VERSION=$(src_version "$SOURCE")
[ -n "$VERSION" ] || die "cannot read the version from $SOURCE"
if [ -n "$PIN" ] && [ "$PIN" != "$VERSION" ]; then
  die "version pin: --version $PIN was asked for, the source is $VERSION. Nothing was installed."
fi

# ---- 2. preflight -----------------------------------------------------------------------------------------------------
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || die "Python 3.11 or newer is needed ($PY)"
FREE_MB=$(df -Pm "${ROOT:-/}" | awk 'NR==2 {print $4}')
[ "${FREE_MB:-0}" -ge 300 ] || die "less than 300 MB free on ${ROOT:-/} (${FREE_MB} MB)"
say "M17Link Home Station $VERSION  profile=$PROFILE  root=${ROOT:-/}  arch=$(uname -m)  python=$("$PY" -V 2>&1)"
[ "$DRY" = 1 ] && say "DRY RUN: nothing will be changed"

# ---- 3. user and directories ------------------------------------------------------------------------------------------
if use_systemd && ! id "$SVC_USER" >/dev/null 2>&1; then
  run useradd --system --home-dir /var/lib/m17link-home --shell /usr/sbin/nologin --user-group "$SVC_USER"
  # plugdev: USB receivers through libusb (SDRplay's udev rules use it). No dialout: the home station never opens
  # a serial port (Profile B's gateway runs as its own user, m17gw)
  getent group plugdev >/dev/null 2>&1 && run usermod -aG plugdev "$SVC_USER"
elif ! use_systemd; then
  say "staging/no-systemd install: the m17link user is not created (it would be on a real install)"
fi
run mkdir -p "$OPT/releases" "$OPT/bin" "$ETC" "$VAR" "$VAR/sessions" "$VAR/backups" "$UNITS" "$TMPF"
run chmod 0750 "$ETC" "$VAR"

# ---- 4. stage the release ---------------------------------------------------------------------------------------------
REL_NAME="$VERSION-$(date -u +%Y%m%d%H%M%S)"
n=1; base=$REL_NAME
while [ -e "$OPT/releases/$REL_NAME" ]; do n=$((n + 1)); REL_NAME="$base-$n"; done   # two installs in one second
REL=$OPT/releases/$REL_NAME
SRC_PARTS=(CMakeLists.txt LICENSE THIRD_PARTY_NOTICES.md core host plugins/onair tools/cli tools/home_station
           firmware/apps/m17l_vd.c firmware/apps/m17l_vd.h
           tools/gateway_stress.py gateway sdr/m17link_sdr sdr/requirements.txt home_station docs/home-station)
run mkdir -p "$REL/src"
for p in "${SRC_PARTS[@]}"; do
  [ -e "$SOURCE/$p" ] || continue
  run mkdir -p "$REL/src/$(dirname "$p")"
  run cp -a "$SOURCE/$p" "$REL/src/$p"
done
if [ "$DRY" != 1 ]; then
  find "$REL/src" \( -name __pycache__ -o -name '*.pyc' -o -name .pytest_cache \) -prune -exec rm -rf {} +
  printf '%s\n' "$VERSION" > "$REL/VERSION"
  make_manifest "$REL"
  check_manifest "$REL" || die "the staged release does not match its own manifest"
  say "staged $REL ($(wc -l < "$REL/MANIFEST.sha256") files, SHA-256 manifest written and checked)"
fi

# ---- 5. Python environment and native core ----------------------------------------------------------------------------
if [ "$VENV" = 1 ]; then
  # --system-site-packages: SoapySDR's Python bindings come from apt (python3-soapysdr), not from pip
  run "$PY" -m venv --system-site-packages "$REL/venv"
  PIPOPT=(--quiet --disable-pip-version-check)
  [ -n "$WHEELS" ] && PIPOPT+=(--no-index --find-links "$WHEELS")
  run "$REL/venv/bin/pip" install "${PIPOPT[@]}" -r "$REL/src/home_station/requirements.txt"
  run "$REL/venv/bin/pip" install "${PIPOPT[@]}" --no-deps "$REL/src/host/sdk/python" "$REL/src/gateway"
  if [ "$NATIVE" = 1 ]; then
    run sh "$REL/src/gateway/deploy/build-native.sh" "$REL/venv" || die "the native core library did not build"
  fi
  PYBIN=$REL/venv/bin/python
else
  say "--no-venv: no virtual environment (staging test); the launcher uses $PY"
  PYBIN=$PY
fi

# ---- 6. launcher (always through /opt/m17link-home/current, so a switch is one symlink) ------------------------------
LAUNCH=$OPT/bin/m17link-home
if [ "$DRY" != 1 ]; then
  if [ "$VENV" = 1 ]; then PYREF='/opt/m17link-home/current/venv/bin/python'; else PYREF=$PYBIN; fi
  [ -n "$ROOT" ] && PYREF=${PYREF/#\/opt\/m17link-home/$OPT}
  CUR='/opt/m17link-home/current'
  [ -n "$ROOT" ] && CUR=$OPT/current
  cat > "$LAUNCH.new" <<EOF
#!/bin/sh
# M17Link Home Station launcher (written by install.sh). Runs the release that $CUR points to.
CUR=$CUR
export PYTHONPATH="\$CUR/src/home_station\${PYTHONPATH:+:\$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
exec $PYREF -m m17link_home "\$@"
EOF
  chmod 0755 "$LAUNCH.new"
  mv -f "$LAUNCH.new" "$LAUNCH"
fi
for s in backup restore preflight diagnostics upgrade uninstall rollback lib; do
  run install -m 0755 "$HERE/$s.sh" "$OPT/bin/$s.sh"
done

# ---- 7. switch to the new release ---------------------------------------------------------------------------------------
PREV=$(current_release)
switch_current "releases/$REL_NAME"
say "current -> releases/$REL_NAME${PREV:+ (was $PREV)}"

# ---- 8. configuration: written only where none exists ------------------------------------------------------------------
put_config() {   # put_config NAME CONTENT-GENERATOR...
  local name=$1; shift
  local dst=$ETC/$name tmp
  tmp=$(mktemp)
  "$@" > "$tmp"
  if [ -f "$dst" ]; then
    if cmp -s "$tmp" "$dst"; then
      say "kept $dst (unchanged)"
    else
      run install -m 0640 "$tmp" "$dst.example-$VERSION"
      use_systemd && run chown root:"$SVC_USER" "$dst.example-$VERSION"
      say "kept $dst (YOUR file, not changed); the $VERSION example is beside it: $dst.example-$VERSION"
    fi
  else
    run install -m 0640 "$tmp" "$dst"
    use_systemd && run chown root:"$SVC_USER" "$dst"     # readable by the service, not writable by it
    say "wrote $dst: review it before starting"
  fi
  rm -f "$tmp"
}
home_example() {
  PYTHONPATH="$SOURCE/home_station" "$PYBIN" -m m17link_home example-config | sed \
    -e "s|^profile = .*|profile = \"$PROFILE\"          # receive-only (SDR, default) \| gateway (DM32 through the gateway)|" \
    -e "s|^adapter = .*|adapter = \"$([ "$PROFILE" = gateway ] && echo none || echo sdr-worker)\"|"
}
sdr_example() {
  cat <<'EOF'
# M17Link SDR receiver for the home station (sdr/m17link_sdr). RECEIVE ONLY. No secrets in this file.
# Telegram forwarding stays OFF until you create the token file yourself (owned by m17link, mode 0600) and
# set enabled = true and chat_id. Only the callsigns in allowed_sources are ever forwarded.
[receiver]
source = "sdrconnect"            # sdrconnect (SDRconnect headless) | soapy (SoapySDRPlay3) | pluto
channel_hz = 433475000.0
sample_rate = 250000.0
lo_offset_hz = 50000.0
receiver_name = "home station"
host = "127.0.0.1"
port = 5454
control = true

[filters]
allowed_sources = []             # e.g. ["4X1ABC"]: nothing is forwarded until you list your stations
allowed_destinations = []
allowed_can = []

[telegram]
enabled = false
token_file = "/etc/m17link-home/telegram.token"
chat_id = 0
queue_max = 200
EOF
}
if [ "$DRY" = 1 ]; then
  say "[dry-run] would write $ETC/home.toml and $ETC/sdr_rx.toml only if they do not exist"
else
  put_config home.toml home_example
  put_config sdr_rx.toml sdr_example
fi
# paths in a staging install point into the staging root
if [ -n "$ROOT" ] && [ "$DRY" != 1 ] && grep -q '^data_dir = "/var/lib' "$ETC/home.toml"; then
  sed -i -e "s|\"/var/lib/m17link-home|\"$VAR|g" -e "s|\"/run/m17link|\"$ROOT/run/m17link|g" \
    -e "s|\"/etc/m17link-home|\"$ETC|g" "$ETC/home.toml"
  mkdir -p "$ROOT/run/m17link"
fi

# ---- 9. systemd units and tmpfiles -------------------------------------------------------------------------------------
for u in m17link-home.service m17link-home-receiver.service m17link-home-backup.service m17link-home-backup.timer; do
  if [ -f "$UNITS/$u" ] && ! cmp -s "$SOURCE/home_station/deploy/systemd/$u" "$UNITS/$u"; then
    run cp -a "$UNITS/$u" "$UNITS/$u.bak-$(date -u +%Y%m%d%H%M%S)"
  fi
  run install -m 0644 "$SOURCE/home_station/deploy/systemd/$u" "$UNITS/$u"
done
run install -m 0644 "$SOURCE/home_station/deploy/systemd/m17link-home.tmpfiles.conf" "$TMPF/m17link-home.conf"

if use_systemd; then
  # not recursive: the operator's token files in $ETC stay owned by $SVC_USER (mode 0600), as the services require
  run chown root:"$SVC_USER" "$ETC"
  run chown "$SVC_USER":"$SVC_USER" "$VAR" "$VAR/sessions" "$VAR/backups"
  run systemd-tmpfiles --create "$TMPF/m17link-home.conf"
  run systemctl daemon-reload
fi

# ---- 10. record, prune old releases -------------------------------------------------------------------------------------
write_state version="$VERSION" release="releases/$REL_NAME" previous="${PREV:-}" profile="$PROFILE" action=install
if [ "$DRY" != 1 ]; then
  CURN=$(basename "$(current_release)")
  PREVN=$(basename "${PREV:-none}")
  ls -1t "$OPT/releases" | { grep -v -x -e "$CURN" -e "$PREVN" || true; } | tail -n +"$(( KEEP > 2 ? KEEP - 1 : 1 ))" | while read -r old; do
    rm -rf "${OPT:?}/releases/$old"; say "removed old release $old"
  done
fi

# ---- 11. next steps -----------------------------------------------------------------------------------------------------
if use_systemd && [ "$ENABLE" = 1 ]; then
  run "$LAUNCH" --config /etc/m17link-home/home.toml check-config
  if [ "$PROFILE" = receive-only ]; then run systemctl enable --now m17link-home-receiver.service; fi
  run systemctl enable --now m17link-home.service m17link-home-backup.timer
fi
cat <<EOF

Installed M17Link Home Station $VERSION ($PROFILE) under ${ROOT:-/}.
Next steps (nothing has been started$([ "$ENABLE" = 1 ] && echo ' except what --enable started')):
  1. review $ETC/home.toml$([ "$PROFILE" = receive-only ] && echo " and $ETC/sdr_rx.toml")
  2. preflight:            sudo $OPT/bin/preflight.sh
  3. a dashboard token:    sudo -u m17link $LAUNCH --config /etc/m17link-home/home.toml token create NAME admin
  4. start:                sudo systemctl enable --now $([ "$PROFILE" = receive-only ] && echo 'm17link-home-receiver ')m17link-home m17link-home-backup.timer
  The dashboard listens on 127.0.0.1:8020 only. For remote access see docs/home-station/TAILSCALE.md.
EOF
