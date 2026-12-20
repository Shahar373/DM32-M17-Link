#!/bin/sh
# SPDX-License-Identifier: MIT
# Install (or reinstall) the M17Link vehicle gateway on Raspberry Pi OS 12 / Debian 12 (arm64; amd64 works too).
#
#   sudo ./deployment/raspberry-pi/install.sh [--start] [--yes] [--no-build] [--offline] [--with-pluto]
#                                             [--profile oldsdr-sim|oldsdr-hardware|oldsdr-lab]
#
# Run it from an extracted release (make-release.sh). It is idempotent: running it again installs the release
# into /opt/m17link-gateway/releases/<name> and switches /opt/m17link-gateway/current to it.
#   - creates the system user m17gw (groups dialout, plugdev) if missing
#   - creates /etc/m17link-gateway, /var/lib/m17link-gateway/vehicle, /var/log/m17link-gateway
#   - creates a Python venv, installs the packages, builds libm17link.so from the shipped C sources
#   - writes /etc/m17link-gateway/vehicle-gateway.toml ONLY if it does not exist (never overwrites your settings)
#   - installs m17link-vgw.service and the daily backup timer; does not enable or start them unless --start
# It never changes network settings, never touches other SDR or radio services, never deletes data, never transmits
# (the shipped configuration uses the simulator with physical TX disabled). Run inspect.sh and check-deps.sh first.
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
START=0; BUILD=1; OFFLINE=0; WITH_PLUTO=0; PROFILE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --start) START=1; shift ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    --no-build) BUILD=0; shift ;;
    --offline) OFFLINE=1; shift ;;
    --with-pluto) WITH_PLUTO=1; shift ;;
    --profile) [ $# -ge 2 ] || die "--profile needs a name: oldsdr-sim | oldsdr-hardware | oldsdr-lab"; PROFILE=$2; shift 2 ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) die "unknown option $1" ;;
  esac
done
case "$PROFILE" in oldsdr-hardware|oldsdr-lab) WITH_PLUTO=1 ;; esac    # the Pluto driver goes into this release's venv
need_root
SRC=$(cd "$HERE/../.." && pwd)
[ -f "$SRC/RELEASE" ] || die "run this from an extracted release (gateway/deployment/raspberry-pi/make-release.sh builds one)"
NAME=$(sed -n 's/^name=//p' "$SRC/RELEASE")
[ -n "$NAME" ] || die "$SRC/RELEASE has no name"
if [ -f "$SRC/SHA256SUMS" ]; then           # K18: every file of the release, as make-release.sh built it
  (cd "$SRC" && sha256sum --quiet -c SHA256SUMS) || die "the release is incomplete or was changed after it was built (SHA256SUMS); extract it again"
  ok "release files verified (SHA256SUMS)"
else
  warn "this release has no SHA256SUMS (built before K18); its files cannot be verified"
fi
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || die "Python 3.11 or newer is needed"

title "Checks"
sh "$HERE/check-deps.sh" --quiet || die "missing dependencies (see above); install them and run again"
if unit_active "$UNIT"; then
  RUNNING=1; info "$UNIT is running: it will be restarted onto the new release only with --start"
else
  RUNNING=0
  if port_in_use "$PORT"; then
    die "TCP port $PORT is already in use by $(port_owner "$PORT" || echo 'another program'); set [server] port in $CONFIG (or M17VGW_PORT) and run again"
  fi
fi
if unit_exists "$PHASE10_UNIT"; then
  warn "the Phase 10 gateway ($PHASE10_UNIT) is installed. Both can be installed side by side (different port, config,"
  warn "data directory and unit), but only ONE may use the radio at a time. The vehicle gateway takes the M17Link"
  warn "device lock in /run/m17link AND in the Phase 10 lock directory (/var/lib/m17link-gateway/run), so whichever"
  warn "starts second shows the radio as 'in use' and waits. To switch: systemctl stop $PHASE10_UNIT"
fi

title "User and directories"
if [ -z "$ROOT" ] && ! id "$APP_USER" >/dev/null 2>&1; then
  useradd --system --home-dir /var/lib/m17link-gateway --shell /usr/sbin/nologin --user-group "$APP_USER"
  ok "created system user $APP_USER"
fi
if [ -z "$ROOT" ]; then
  for g in dialout plugdev; do getent group "$g" >/dev/null && usermod -aG "$g" "$APP_USER"; done
fi
mkdir -p "$RELEASES" "$ETC" "$DATA" "$BACKUPS" "$LOGS"
chmod 0750 "$DATA" "$BACKUPS" "$LOGS"
if [ -z "$ROOT" ]; then
  chown "$APP_USER:$APP_USER" "$DATA" "$BACKUPS" "$LOGS"
  chown root:"$APP_USER" "$ETC"; chmod 0750 "$ETC"
fi

title "Release $NAME"
DEST=$RELEASES/$NAME
if [ -d "$DEST" ] && [ "$(current_release)" = "$NAME" ]; then
  info "$NAME is the current release: reinstalling its packages in place"
fi
mkdir -p "$DEST"
(cd "$SRC" && tar --exclude='./venv' -cf - .) | (cd "$DEST" && tar -xf -)
[ -d "$DEST/venv" ] || "$PY" -m venv "$DEST/venv"
PIP="$DEST/venv/bin/python -m pip --disable-pip-version-check --quiet"
if [ "$OFFLINE" = 1 ] || [ -d "$DEST/wheels" ]; then
  if [ -d "$DEST/wheels" ]; then PIPSRC="--no-index --find-links $DEST/wheels"; else die "--offline needs a release made with --wheels"; fi
else
  PIPSRC=""
fi
# shellcheck disable=SC2086
$PIP install $PIPSRC --upgrade pip setuptools wheel >/dev/null 2>&1 || true
# shellcheck disable=SC2086
$PIP install $PIPSRC --no-build-isolation "$DEST/pkgs/m17link-sdk" "$DEST/pkgs/m17link-station-map" \
  "$DEST/pkgs/m17link-gateway" "$DEST/pkgs/m17link-vgw" || die "pip install failed (no internet? build the release with --wheels)"
ok "Python packages installed in $DEST/venv"
# pyadi-iio (ADALM-PLUTO) lives in each release's own venv: install it with --with-pluto, and again automatically on
# every reinstall / upgrade while the configuration uses a Pluto backend. libiio itself comes from apt (libiio0).
if [ -f "$CONFIG" ] && grep -Eq '^backend[[:space:]]*=[[:space:]]*"(pluto|split_sdr)"' "$CONFIG"; then WITH_PLUTO=1; fi
if [ "$WITH_PLUTO" = 1 ]; then
  # shellcheck disable=SC2086
  if $PIP install $PIPSRC "pyadi-iio>=0.0.17" >/dev/null 2>&1; then ok "pyadi-iio installed (Pluto backends)"
  else warn "pyadi-iio could not be installed (sudo apt install libiio0 libiio-utils; with --offline it is not in the wheels). The Pluto will show 'unavailable' until it is."; fi
fi

if [ "$BUILD" = 1 ]; then
  BT=$(mktemp -d); trap 'rm -rf "$BT"' EXIT
  cmake -S "$DEST/native" -B "$BT" -DCMAKE_BUILD_TYPE=Release >/dev/null
  cmake --build "$BT" --target m17link_core -j "$(nproc 2>/dev/null || echo 2)" >/dev/null
  mkdir -p "$DEST/lib"
  LIB=$(find "$BT" -name 'libm17link.so' | head -n 1)
  [ -n "$LIB" ] || die "libm17link.so was not built"
  install -m 0644 "$LIB" "$DEST/lib/libm17link.so"
  ok "built $DEST/lib/libm17link.so"
fi
# self-test of the release: imports, the native library and the example configuration
M17LINK_VGW_VENDOR=$DEST/vendor M17LINK_LIB=$DEST/lib/libm17link.so "$DEST/venv/bin/python" - "$DEST" <<'PYEOF' || die "release self-test failed"
import sys
import m17link_vgw, m17link_sdr, m17link_station_map, m17link_gateway  # noqa: F401
from m17link import core
assert core.lib is not None  # importing m17link.core loaded libm17link.so
from m17link_vgw import config
cfg = config.load(sys.argv[1] + "/pkgs/m17link-vgw/m17link_vgw/config/example.toml")
assert cfg.radio.tx_enabled is False and cfg.location.sharing_enabled is False
assert cfg.autonomy.enabled is False                       # G16: off unless the operator turns it on
from m17link_vgw import _paths
sdr = _paths.copies("m17link_sdr")
# SDR handoff G7: exactly one m17link_sdr, the vendored one (a pip copy in this venv would shadow it)
assert len(sdr) == 1, f"more than one m17link_sdr is importable: {sdr}"
print("self-test ok: m17link_vgw", m17link_vgw.__version__, "| m17link_sdr",
      getattr(m17link_sdr, "__version__", "?"), "from", sdr[0])
PYEOF

title "Configuration"
if [ -f "$CONFIG" ]; then
  ok "keeping your configuration $CONFIG (the new example is $DEST/pkgs/m17link-vgw/m17link_vgw/config/example.toml)"
  [ -z "$PROFILE" ] || warn "--profile $PROFILE ignored: $CONFIG exists and is never overwritten (copy $SRC/profiles/$PROFILE.toml over it yourself, after a backup)"
else
  SRCCFG="$DEST/pkgs/m17link-vgw/m17link_vgw/config/example.toml"
  if [ -n "$PROFILE" ]; then
    case "$PROFILE" in oldsdr-sim|oldsdr-hardware|oldsdr-lab) ;; *) die "unknown profile $PROFILE (oldsdr-sim | oldsdr-hardware | oldsdr-lab)" ;; esac
    [ -f "$SRC/profiles/$PROFILE.toml" ] || die "this release has no profiles/$PROFILE.toml"
    SRCCFG="$SRC/profiles/$PROFILE.toml"
  fi
  sed -e "s|^static_dir = .*|static_dir = \"$OPT/current/web\"|" "$SRCCFG" > "$CONFIG"
  ok "wrote $CONFIG from ${PROFILE:-the example} (physical TX disabled, location sharing disabled, Telegram mock)"
  info "edit it with configure.sh (callsign, backend, Telegram token file) before using a radio"
fi
chmod 0640 "$CONFIG"
[ -z "$ROOT" ] && chown root:"$APP_USER" "$CONFIG"

title "Switch to $NAME"
PREV=$(current_release)
if [ -n "$PREV" ] && [ "$PREV" != "$NAME" ]; then echo "$PREV" > "$OPT/previous"; fi
ln -sfn "releases/$NAME" "$OPT/current.new" && mv -Tf "$OPT/current.new" "$CURRENT"
ok "current -> releases/$NAME"
[ -n "$PREV" ] && [ "$PREV" != "$NAME" ] && info "previous release: $PREV (rollback.sh switches back)"

title "systemd"
mkdir -p "$SYSTEMD_DIR" "$TMPFILES_DIR"
for f in m17link-vgw.service m17link-vgw-backup.service m17link-vgw-backup.timer; do
  install -m 0644 "$DEST/deployment/systemd/$f" "$SYSTEMD_DIR/$f"
done
install -m 0644 "$DEST/deployment/systemd/m17link-vgw.tmpfiles.conf" "$TMPFILES_DIR/m17link-vgw.conf"
if have_systemd; then
  systemd-tmpfiles --create "$TMPFILES_DIR/m17link-vgw.conf" || true
  systemctl daemon-reload
  "$CURRENT/venv/bin/python" -m m17link_vgw check-config --config "$CONFIG" || warn "check-config reported problems (see above)"
  if [ "$START" = 1 ]; then
    systemctl enable "$UNIT" "$BACKUP_UNIT" >/dev/null
    systemctl restart "$UNIT"
    if wait_healthy 60; then ok "$UNIT is running and healthy on port $PORT"
    else warn "$UNIT did not become healthy within 60 s: journalctl -u $UNIT -n 100"; exit 1; fi
  elif [ "$RUNNING" = 1 ]; then
    warn "$UNIT still runs the previous release until: sudo systemctl restart $UNIT"
  else
    info "not started. Start with: sudo $DEST/deployment/raspberry-pi/start.sh"
  fi
else
  info "systemd is not running here (test root or container): units copied, nothing enabled"
fi
ok "installed $NAME"
