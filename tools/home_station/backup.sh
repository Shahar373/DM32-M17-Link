#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# A backup of the home station now (the systemd timer takes one daily). Secrets are never included.
#   sudo /opt/m17link-home/bin/backup.sh [--tag NAME] [--dir DIR]      [--root DIR] [--dry-run]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=$(cd "$2" && pwd); shift 2 ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,4p' "$0"; exit 0 ;;
    *) ARGS+=("$1"); shift ;;
  esac
done
paths
hs backup "${ARGS[@]}"
