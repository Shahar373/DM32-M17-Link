#!/bin/sh
# SPDX-License-Identifier: MIT
# Remove the service and the code. The data (/var/lib/m17link-gateway) and the configuration
# (/etc/m17link-gateway) are kept unless --purge is given.
set -eu
systemctl disable --now m17link-gateway 2>/dev/null || true
rm -f /etc/systemd/system/m17link-gateway.service
systemctl daemon-reload 2>/dev/null || true
rm -rf /opt/m17link-gateway
if [ "${1:-}" = "--purge" ]; then
  rm -rf /var/lib/m17link-gateway /etc/m17link-gateway
  userdel m17gw 2>/dev/null || true
  echo "removed, including data and configuration"
else
  echo "removed; data in /var/lib/m17link-gateway and configuration in /etc/m17link-gateway were kept"
fi
