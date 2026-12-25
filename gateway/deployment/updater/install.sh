#!/bin/sh
# SPDX-License-Identifier: MIT
# Install the FP3.1 updater service next to the vehicle gateway. Run from a checkout of this repository:
#     sudo sh gateway/deployment/updater/install.sh /path/to/RadioFoundry
# The second path is a RadioFoundry checkout at the pinned commit (the external flashing tool; MIT).
# It does not enable or start anything, does not touch a radio and does not delete data.
set -eu
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
[ $# = 1 ] && [ -f "$1/stub/stubtool.py" ] || { echo "usage: install.sh RADIOFOUNDRY_CHECKOUT" >&2; exit 1; }
id m17gw >/dev/null 2>&1 || { echo "install the vehicle gateway first (user m17gw is missing)" >&2; exit 1; }
SRC=$(cd "$(dirname "$0")/../../.." && pwd)
RF=$(cd "$1" && pwd)
OPT=/opt/m17link-updater
mkdir -p "$OPT/tool" "$OPT/lib" /etc/m17link-updater /etc/systemd/system/m17link-vgw.service.d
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
printf '[Service]\nEnvironment=PYTHONPATH=%s\n' "$OPT/lib" > /etc/systemd/system/m17link-vgw.service.d/updater.conf
install -m 0644 "$SRC/gateway/deployment/updater/m17link-updater.service" /etc/systemd/system/
install -d -o m17gw -g m17gw -m 0750 /var/lib/m17link-updater /var/lib/m17link-updater/inbox
systemctl daemon-reload
"$OPT/venv/bin/python" -m m17link_updater --data "$(mktemp -d)" --tool "$OPT/tool" status | grep -q '"available": true' \
  || { echo "the tool copy does not match the pinned commit" >&2; exit 1; }
echo "installed. Next: gateway/deployment/updater/README_HE.md"
