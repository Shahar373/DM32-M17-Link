#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Raspberry Pi RECEIVE-ONLY validation package for the M17Link SDR receiver (sdr/pi/README_HE.md).
#
#   sdr/pi/rx_validate.sh [--out DIR] [--endurance-s 600]                       # stage A: no hardware at all
#   sdr/pi/rx_validate.sh --live CONFIG.toml --i-confirm-receive-only [--minutes 10] [--uri usb:]   # + stage B
#
# Stage A (always): doctor, compat-check, modem-bench (throughput + real-time) and a real-time synthetic endurance.
# Stage B (only with --live and --i-confirm-receive-only): read-only hw-inspect, then `run --source pluto_iio (pyadi-iio; LIVE_SOURCE=pluto selects SoapySDR) --receiver
# modem --no-telegram` with an IQ recording, then OFFLINE replay of that recording through both receivers and a
# calibration report. Nothing here transmits, opens a TX buffer, writes the device's flash/EEPROM/xo_correction,
# changes a production config or sends Telegram. Session-only device settings (LO, rate, gain) last until the device
# is re-opened. Results go to one directory and a .tar.gz; labels: stage A = SYNTHETIC on this Pi (PI_VERIFIED when
# it passes), stage B = HARDWARE (receive) and FILE_REPLAY for the offline replays.
set -euo pipefail

OUT=""
LIVE=""
CONFIRM=0
MINUTES=10
ENDURANCE_S=600
URI=""
usage() { sed -n '3,14p' "$0"; exit 2; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --live) LIVE="$2"; shift 2 ;;
    --i-confirm-receive-only) CONFIRM=1; shift ;;
    --minutes) MINUTES="$2"; shift 2 ;;
    --endurance-s) ENDURANCE_S="$2"; shift 2 ;;
    --uri) URI="$2"; shift 2 ;;
    -h|--help) usage ;;
    *) echo "unknown argument: $1" >&2; usage ;;
  esac
done

# the live stage is refused before anything runs unless it is explicit and the config sends nothing
if [[ -n "$LIVE" ]]; then
  if [[ "$CONFIRM" != 1 ]]; then
    echo "--live needs --i-confirm-receive-only (that stage opens the Pluto for RX)" >&2
    exit 2
  fi
  [[ -f "$LIVE" ]] || { echo "no config at $LIVE" >&2; exit 2; }
  if grep -Eq '^[[:space:]]*enabled[[:space:]]*=[[:space:]]*true' "$LIVE"; then
    echo "the live config enables something (Telegram?): start from sdr/pi/rx_validation.toml.example" >&2
    exit 2
  fi
  [[ "$MINUTES" =~ ^[0-9]+$ ]] || { echo "--minutes must be a whole number" >&2; exit 2; }
fi

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY="${PYTHON:-python3}"
export PYTHONPATH="$REPO/sdr:$REPO/host/sdk/python${PYTHONPATH:+:$PYTHONPATH}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${OUT:-$HOME/m17link-rx-validation-$STAMP}"
mkdir -p "$OUT"
LOG="$OUT/run.log"
M() { "$PY" -m m17link_sdr "$@"; }
step() { echo "== $*" | tee -a "$LOG"; }
STATUS=0
record() {  # record NAME EXIT
  echo "$1 $2" >> "$OUT/steps.txt"
  if [[ "$2" != 0 ]]; then STATUS=1; fi
}
run_step() {  # run_step NAME OUTFILE CMD...
  local name="$1" outf="$2"; shift 2
  step "$name"
  set +e
  "$@" > "$OUT/$outf" 2>> "$LOG"
  local rc=$?
  set -e
  record "$name" "$rc"
  echo "   exit $rc -> $outf" | tee -a "$LOG"
}

# ---- system identity (read-only) -------------------------------------------------------------------------------
step "system"
{
  echo "date_utc: $STAMP"
  echo "uname: $(uname -a)"
  [[ -r /proc/device-tree/model ]] && echo "model: $(tr -d '\0' < /proc/device-tree/model)"
  echo "python: $("$PY" --version 2>&1)"
  echo "nproc: $(nproc)"
  [[ -r /etc/os-release ]] && grep -E '^(PRETTY_NAME|VERSION_ID)=' /etc/os-release
  command -v vcgencmd >/dev/null && { echo "temp: $(vcgencmd measure_temp)"; echo "throttled: $(vcgencmd get_throttled)"; }
  git -C "$REPO" rev-parse HEAD 2>/dev/null | sed 's/^/commit: /'
  free -m
} > "$OUT/system.txt" 2>&1 || true

# ---- stage A: no hardware ----------------------------------------------------------------------------------------
run_step doctor        doctor.json        M doctor --json
run_step compat-check  compat.json        M compat-check --json
run_step bench-throughput bench_throughput.json M modem-bench --rate 250k 1M --seconds 20 --mode throughput --json
run_step bench-realtime   bench_realtime.json   M modem-bench --rate 1M --seconds 20 --mode realtime --json
run_step endurance-realtime endurance.json M endurance --seconds "$ENDURANCE_S" --rate 1M --realtime --report-every 60 --json
command -v vcgencmd >/dev/null && { vcgencmd measure_temp; vcgencmd get_throttled; } >> "$OUT/system.txt" 2>&1 || true

# ---- stage B: live receive (opt-in) -----------------------------------------------------------------------------
if [[ -n "$LIVE" ]]; then
  cp "$LIVE" "$OUT/live_config.toml"
  SECS=$(( MINUTES * 60 ))
  REC=$(( SECS < 600 ? SECS : 600 ))
  mkdir -p "$OUT/recordings" "$OUT/logs"
  if [[ -n "$URI" ]]; then
    run_step hw-inspect hw_inspect.json M hw-inspect --uri "$URI" --json
  else
    run_step hw-inspect hw_inspect.json M hw-inspect --json
  fi
  run_step live-rx-modem live_status.jsonl M run --config "$LIVE" --source "${LIVE_SOURCE:-pluto_iio}" ${URI:+--pluto-uri "$URI"} --receiver modem --no-telegram \
      --seconds "$SECS" --plain --record "$REC" --record-dir "$OUT/recordings" --log-dir "$OUT/logs" \
      --status-file "$OUT/live_status.json"
  shopt -s nullglob
  for meta in "$OUT"/recordings/*.sigmf-meta; do
    b="$(basename "$meta" .sigmf-meta)"
    run_step "replay-baseline-$b" "replay_baseline_$b.json" M replay "$meta" --receiver baseline --mode fast --json
    run_step "replay-modem-$b"    "replay_modem_$b.json"    M replay "$meta" --receiver modem --mode fast --json
    run_step "calibration-$b"     "calibration_$b.json"     M calibration-report "$meta" --json
    run_step "psd-$b"             "psd_$b.json"             M analyze --file "$meta" --psd --offset 100000 --json
  done
  shopt -u nullglob
fi

# ---- collect ----------------------------------------------------------------------------------------------------
step "collect"
TAR="$OUT.tar.gz"
# recordings can be large: the tarball holds them only with KEEP_IQ=1 (operator recordings are private)
if [[ "${KEEP_IQ:-0}" == 1 ]]; then
  tar -czf "$TAR" -C "$(dirname "$OUT")" "$(basename "$OUT")"
else
  tar -czf "$TAR" --exclude='*.sigmf-data' -C "$(dirname "$OUT")" "$(basename "$OUT")"
fi
echo "results: $OUT" | tee -a "$LOG"
echo "archive: $TAR" | tee -a "$LOG"
echo "steps:"; cat "$OUT/steps.txt"
exit "$STATUS"
