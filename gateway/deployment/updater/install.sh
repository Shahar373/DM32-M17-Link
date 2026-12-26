#!/bin/sh
# SPDX-License-Identifier: MIT
# Install the FP3.1 updater service next to the vehicle gateway. Run from a checkout of this repository:
#     sudo sh gateway/deployment/updater/install.sh /path/to/RadioFoundry            # the vehicle gateway (user m17gw)
#     sudo sh gateway/deployment/updater/install.sh /path/to/RadioFoundry USER      # "oldsdr": the gateway is USER's unit
# The second path is a RadioFoundry checkout at the pinned commit (the external flashing tool; MIT).
# It does not enable or start anything, does not touch a radio and does not delete data.
set -eu
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
[ $# -ge 1 ] && [ $# -le 2 ] && [ -f "$1/stub/stubtool.py" ] || { echo "usage: install.sh RADIOFOUNDRY_CHECKOUT [OLDSDR_USER]" >&2; exit 1; }
# The updater runs as the gateway's own user: the device lock files are written by their owner only
U=${2:-m17gw}
if [ $# = 2 ]; then
  case $U in ''|*[!a-z0-9_-]*|root) echo "not a gateway user: $U" >&2; exit 1 ;; esac
  id "$U" >/dev/null 2>&1 || { echo "no user $U" >&2; exit 1; }
  ! id m17gw >/dev/null 2>&1 || { echo "this computer has the vehicle gateway (user m17gw): give no user" >&2; exit 1; }
  G=$(id -gn "$U")
else
  id m17gw >/dev/null 2>&1 || { echo "install the vehicle gateway first (user m17gw is missing), or name the oldsdr user" >&2; exit 1; }
  G=m17gw
fi
R=${M17LINK_INSTALL_ROOT:-}             # tests only: everything is written under this folder
SRC=$(cd "$(dirname "$0")/../../.." && pwd)
RF=$(cd "$1" && pwd)
OPT=$R/opt/m17link-updater
ETC=$R/etc
mkdir -p "$OPT/tool" "$OPT/lib" "$ETC/m17link-updater" "$ETC/systemd/system"
# only what the updater loads; it refuses the folder if any of these differs from the pinned hashes
for d in stub tools/rfoundry boards/dm32; do
  mkdir -p "$OPT/tool/$d"
  cp -R "$RF/$d/." "$OPT/tool/$d/"
done
mkdir -p "$OPT/tool/tools"
cp "$RF/tools/hrc7000_codec.py" "$OPT/tool/tools/"
find "$OPT/tool" -name __pycache__ -type d -prune -exec rm -rf {} +
python3 -m venv "$OPT/venv"
"$OPT/venv/bin/pip" install --quiet "$SRC/host/sdk/python" "$SRC/updater"
# the gateway only needs the small client; a folder of its own survives gateway upgrades
rm -rf "$OPT/lib/m17link_updater"
cp -R "$SRC/updater/m17link_updater" "$OPT/lib/"
install -m 0644 "$SRC/gateway/deployment/updater/m17link-updater.service" "$ETC/systemd/system/"
if [ $# = 2 ]; then
  GW=$ETC/systemd/user/m17link-gateway@.service.d
  mkdir -p "$GW" "$ETC/systemd/system/m17link-updater.service.d" "$ETC/tmpfiles.d"
  # the lock folder both see (the updater has a /tmp of its own), made again at every start of the computer
  printf 'd /run/m17link 0750 %s %s -\n' "$U" "$G" > "$ETC/tmpfiles.d/m17link-updater.conf"
  systemd-tmpfiles --create "$ETC/tmpfiles.d/m17link-updater.conf"
  DROP=$ETC/systemd/system/m17link-updater.service.d/user.conf
  printf '[Service]\nUser=%s\nGroup=%s\n' "$U" "$G" > "$DROP"
  # ProtectHome hides the user's home from the service: the library it needs is copied out of it
  LIB=$(getent passwd "$U" | cut -d: -f6)/m17link/gateway-current/lib/libm17link.so
  if [ -f "$LIB" ]; then
    cp "$LIB" "$OPT/lib/libm17link.so"
    printf 'Environment=M17LINK_LIB=%s\n' "$OPT/lib/libm17link.so" >> "$DROP"
  else
    echo "warning: $LIB not found: activate the gateway first, then run this again" >&2
  fi
else
  GW=$ETC/systemd/system/m17link-vgw.service.d
  mkdir -p "$GW"
fi
printf '[Service]\nEnvironment=PYTHONPATH=%s\n' "$OPT/lib" > "$GW/updater.conf"
install -d -o "$U" -g "$G" -m 0750 "$R/var/lib/m17link-updater" "$R/var/lib/m17link-updater/inbox"
systemctl daemon-reload
"$OPT/venv/bin/python" -m m17link_updater --data "$(mktemp -d)" --tool "$OPT/tool" status | grep -q '"available": true' \
  || { echo "the tool copy does not match the pinned commit" >&2; exit 1; }
echo "installed. Next: gateway/deployment/updater/README_HE.md"
