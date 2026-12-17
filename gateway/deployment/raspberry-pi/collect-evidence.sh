#!/bin/sh
# SPDX-License-Identifier: MIT
# Collect the evidence an operator brings back from a Raspberry Pi integration session, into one archive.
# READ ONLY: it changes no setting, opens no radio, SDR or serial port, and transmits nothing. It asks the running
# gateway over its local API (needs an admin or viewer token in $TOKEN), and reads system information.
#
#   TOKEN=... ./deployment/raspberry-pi/collect-evidence.sh [OUT_DIR]
#
# What it writes (secrets redacted by the gateway; still read the archive before sharing it):
#   release.txt      release, versions, m17link_sdr copies (G7), throttling, temperature
#   check-config.txt the effective non-secret configuration and its warnings
#   status.json radio.json autonomy.json  the gateway's own view (radio health, line discipline, G1 channel state)
#   timing.json      half-duplex timing summary and the last timelines (docs/integration/HALF_DUPLEX_TIMING.md)
#   receiver.json    which receiver was requested and which runs (baseline | modem), fallbacks, channel state
#   diagnostics.zip  the gateway's redacted diagnostics export
#   journal.txt      the service log of the last 6 hours
#   inspect.txt      inspect.sh (system, ports, radio/SDR services left alone, USB devices)
#   EVIDENCE.md      the form for the operator's own results (docs/hardware/OPERATOR_EVIDENCE.md), to fill in
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
OUT=${1:-"$HOME/m17link-logs/evidence-$(date +%Y%m%d-%H%M)"}
mkdir -p "$OUT"
API="http://127.0.0.1:${PORT}/api/v1"
AUTH=""
[ -n "${TOKEN:-}" ] && AUTH="Authorization: Bearer $TOKEN"
get() {  # get PATH FILE
  if [ -n "$AUTH" ]; then
    curl -fsS -m 20 -H "$AUTH" "$API$1" -o "$2"; rc=$?
  else
    curl -fsS -m 20 "$API$1" -o "$2"; rc=$?
  fi
  if [ "$rc" -eq 0 ]; then ok "$2"; else warn "could not read $1 (is the gateway running, is TOKEN set?)"; fi
}
title "Collecting into $OUT (read only)"
{
  echo "collected: $(date -Is)"
  echo "release: $(current_release)"
  [ -f "$CURRENT/RELEASE" ] && cat "$CURRENT/RELEASE"
  if [ -x "$CURRENT/venv/bin/python" ]; then
    M17LINK_VGW_VENDOR="$CURRENT/vendor" "$CURRENT/venv/bin/python" - <<'PYEOF' 2>&1
import m17link_vgw
from m17link_vgw import _paths
from m17link_vgw.radio.modem import sdr_modem_parts, sdr_version
from m17link_vgw.radio.txgate import PHYSICAL_AUTONOMY_AUTHORIZED
print("m17link_vgw", m17link_vgw.__version__)
print("m17link_sdr", sdr_version(), "| ModemReceiver (PR #27 receiver):", sdr_modem_parts() is not None)
print("m17link_sdr copies (G7, must be 1):", _paths.copies("m17link_sdr"))
print("physical autonomy authorized (code constant):", PHYSICAL_AUTONOMY_AUTHORIZED)
PYEOF
  fi
  command -v vcgencmd >/dev/null 2>&1 && { vcgencmd get_throttled; vcgencmd measure_temp; }
  uname -a
} > "$OUT/release.txt" 2>&1 && ok "$OUT/release.txt"
if [ -x "$CURRENT/venv/bin/python" ] && [ -r "$CONFIG" ]; then
  if M17LINK_VGW_VENDOR="$CURRENT/vendor" "$CURRENT/venv/bin/python" -m m17link_vgw check-config \
      --config "$CONFIG" > "$OUT/check-config.txt" 2>&1; then
    ok "$OUT/check-config.txt"
  else
    warn "check-config reported a problem (see the file)"
  fi
else
  warn "no installed release or no readable $CONFIG (run with sudo to read the configuration)"
fi
get /status "$OUT/status.json"
get /radio "$OUT/radio.json"
get /autonomy "$OUT/autonomy.json"
if [ -s "$OUT/radio.json" ] && command -v python3 >/dev/null 2>&1; then
  # read only: pick two views out of the file just fetched
  if python3 - "$OUT" <<'PYEOF' 2>&1
import json, sys
o = sys.argv[1]
d = json.load(open(o + "/radio.json"))
h = d.get("health", {}) or {}
m = h.get("modem", {}) or {}
json.dump((d.get("scheduler") or {}).get("timing", {}), open(o + "/timing.json", "w"), indent=1, ensure_ascii=False)
json.dump({"receiver_selection": m.get("receiver_selection"), "receiver": m.get("receiver"),
           "channel": h.get("channel"), "afc": m.get("afc"), "activity": m.get("activity"),
           "rx_lo": h.get("rx_lo"), "tx_lo": h.get("tx_lo"), "state": h.get("state"),
           "tx_check": d.get("tx_check")}, open(o + "/receiver.json", "w"), indent=1, ensure_ascii=False)
PYEOF
  then ok "$OUT/timing.json, $OUT/receiver.json"; else warn "could not split radio.json"; fi
fi
get /diagnostics/export "$OUT/diagnostics.zip"
if have_systemd; then
  if journalctl -u "$UNIT" --since "-6 hours" --no-pager > "$OUT/journal.txt" 2>&1; then
    ok "$OUT/journal.txt"
  else
    warn "journal not readable (run with sudo)"
  fi
fi
sh "$(dirname "$0")/inspect.sh" > "$OUT/inspect.txt" 2>&1 && ok "$OUT/inspect.txt"
FORM="$CURRENT/docs/hardware/OPERATOR_EVIDENCE.md"
[ -f "$FORM" ] || FORM="$(dirname "$0")/../../docs/hardware/OPERATOR_EVIDENCE.md"
[ -f "$FORM" ] && cp "$FORM" "$OUT/EVIDENCE.md" && ok "$OUT/EVIDENCE.md (fill in your results)"
tar -C "$(dirname "$OUT")" -czf "$OUT.tar.gz" "$(basename "$OUT")" && ok "archive: $OUT.tar.gz"
info "Read the archive before sending it to anyone: tokens and passwords are redacted, callsigns and positions are not."
