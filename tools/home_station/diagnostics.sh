#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# A redacted diagnostics bundle (no tokens, no chat ids, no passwords) to attach to a problem report.
#   sudo /opt/m17link-home/bin/diagnostics.sh [--out FILE]      [--root DIR]
# Read FILE before you send it anywhere.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib.sh"
OUT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=$(cd "$2" && pwd); shift 2 ;;
    --out) OUT=$2; shift 2 ;;
    -h|--help) sed -n '2,5p' "$0"; exit 0 ;;
    *) die "unknown option $1" ;;
  esac
done
paths
OUT=${OUT:-$PWD/m17link-home-diagnostics-$(date -u +%Y%m%dT%H%M%SZ).json}
hs diagnostics --out "$OUT"
if use_systemd; then
  J=${OUT%.json}-journal.txt
  journalctl -u m17link-home -u m17link-home-receiver --since -1h --no-pager 2>/dev/null | \
    "$OPT/bin/m17link-home" --config "$ETC/home.toml" diagnostics --redact-stdin > "$J" 2>/dev/null || true
  [ -s "$J" ] && echo "journal (last hour, redacted): $J"
fi
echo "wrote $OUT: read it before sending it to anyone"
