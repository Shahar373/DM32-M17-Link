#!/bin/sh
# SPDX-License-Identifier: MIT
# Install the M17Link Gateway as a systemd service (Raspberry Pi OS 12 / Debian 12, arm64 or amd64).
#
#   sudo deploy/install.sh                 install or update the code, create the user, config and service
#   deploy/install.sh --root DIR --no-systemd --no-user    an isolated install under DIR (tests, packaging)
#
# Needs: python3-venv, cmake, a C compiler; for voice messages also libcodec2-1.0 (apt).
# It does not start the service and never enables simulated-auto or a public bind. Read
# docs/phase10/RASPBERRY_PI_INSTALLATION.md first.
set -eu
ROOT=""
SYSTEMD=1
MKUSER=1
PY=${PYTHON:-python3}
USER_NAME=m17gw
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=$2; shift 2 ;;
    --no-systemd) SYSTEMD=0; shift ;;
    --no-user) MKUSER=0; shift ;;
    --python) PY=$2; shift 2 ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
SRC=$(cd "$(dirname "$0")/../.." && pwd)
OPT=$ROOT/opt/m17link-gateway
ETC=$ROOT/etc/m17link-gateway
VAR=$ROOT/var/lib/m17link-gateway

"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || {
  echo "Python 3.11 or newer is needed" >&2; exit 1; }

if [ "$MKUSER" = 1 ] && ! id "$USER_NAME" >/dev/null 2>&1; then
  useradd --system --home-dir /var/lib/m17link-gateway --shell /usr/sbin/nologin --user-group "$USER_NAME"
  usermod -aG dialout "$USER_NAME"
fi

mkdir -p "$OPT" "$ETC" "$VAR"
[ -d "$OPT/venv" ] || "$PY" -m venv "$OPT/venv"
"$OPT/venv/bin/pip" install --quiet --upgrade pip
"$OPT/venv/bin/pip" install --quiet "$SRC/host/sdk/python" "$SRC/gateway"
sh "$SRC/gateway/deploy/build-native.sh" "$OPT/venv"
mkdir -p "$OPT/bin"
install -m 0755 "$SRC/gateway/deploy/backup.sh" "$OPT/bin/backup.sh"

if [ ! -f "$ETC/gateway.toml" ]; then
  "$OPT/venv/bin/m17link-gateway" example-config | \
    sed -e 's|^data_dir = .*|data_dir = "/var/lib/m17link-gateway"|' > "$ETC/gateway.toml"
  echo "wrote $ETC/gateway.toml: edit it (callsign, radio port) before starting"
fi
chmod 0640 "$ETC/gateway.toml"
chmod 0750 "$VAR"
if [ "$MKUSER" = 1 ]; then
  chown root:"$USER_NAME" "$ETC" "$ETC/gateway.toml"
  chmod 0750 "$ETC"
  chown "$USER_NAME":"$USER_NAME" "$VAR"
fi
if [ "$SYSTEMD" = 1 ]; then
  install -m 0644 "$SRC/gateway/deploy/m17link-gateway.service" /etc/systemd/system/m17link-gateway.service
  systemctl daemon-reload
  echo "installed. Next: edit $ETC/gateway.toml, create a token, then: systemctl enable --now m17link-gateway"
else
  echo "installed under $ROOT (no systemd unit)"
fi
