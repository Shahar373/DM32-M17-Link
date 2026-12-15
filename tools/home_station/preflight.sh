#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Read-only checks before (and after) starting the home station: configuration, permissions, directories, disk,
# port, database, receiver configuration, token file permissions, and the hardware discovery report.
#   sudo /opt/m17link-home/bin/preflight.sh [--json]      [--root DIR]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=$(cd "$2" && pwd); shift 2 ;;
    -h|--help) sed -n '2,5p' "$0"; exit 0 ;;
    *) ARGS+=("$1"); shift ;;
  esac
done
paths
rc=0
hs preflight "${ARGS[@]}" || rc=$?
[ "${ARGS[*]:-}" = "--json" ] || hs discover --run-dir "${ROOT}/run/m17link" || true
exit $rc
