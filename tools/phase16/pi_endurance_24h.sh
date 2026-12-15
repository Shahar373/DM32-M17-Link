#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 16H: the 24-hour integrated endurance run, for the operator to start ON THE RASPBERRY PI.
#
#   tools/phase16/pi_endurance_24h.sh [--hours 24] [--out DIR]
#
# Runs tools/phase16/endurance.py: the Gateway, Station Map and Home Station demos side by side, OFFLINE and
# SIMULATED (simulated radio and receiver, mock Telegram, synthetic positions), on loopback ports 18017/18417/18020.
# It opens no radio, SDR or serial port, sends nothing to Telegram and transmits nothing. It does not touch the
# installed services; stop them first if you want the Pi's whole CPU for the run.
#
# Every 30 s it also records the CPU temperature and throttling flags (vcgencmd, when present) next to the result.
# Results: DIR/endurance.json, DIR/endurance.md, DIR/thermal.csv. Run it under nohup or tmux:
#   nohup tools/phase16/pi_endurance_24h.sh --out ~/m17link-endurance > ~/m17link-endurance.log 2>&1 &
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
hours=24
out="$HOME/m17link-endurance-$(date +%Y%m%d-%H%M%S)"
while [ $# -gt 0 ]; do
	case "$1" in
	--hours) hours=$2; shift 2 ;;
	--out) out=$2; shift 2 ;;
	*) echo "usage: $0 [--hours N] [--out DIR]" >&2; exit 2 ;;
	esac
done
mkdir -p "$out"
PY=${PYTHON:-}
[ -n "$PY" ] || { [ -x "$ROOT/.venv/bin/python" ] && PY="$ROOT/.venv/bin/python" || PY=python3; }
arch=$(uname -m)
model=$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || echo "not a Raspberry Pi (no device-tree model)")
echo "machine: $model ($arch)" | tee "$out/machine.txt"
case "$model" in *"Raspberry Pi"*) ;; *) echo "WARNING: this is not a Raspberry Pi: the numbers will not be Pi numbers" | tee -a "$out/machine.txt" ;; esac
(
	echo "t,temp_c,throttled"
	while :; do
		t=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo "")
		th=$(vcgencmd get_throttled 2>/dev/null | cut -d= -f2 || echo "")
		echo "$(date +%s),${t:+$(awk "BEGIN{print $t/1000}")},$th"
		sleep 30
	done
) > "$out/thermal.csv" &
tp=$!
trap 'kill $tp 2>/dev/null || true' EXIT INT TERM
minutes=$(awk "BEGIN{print $hours*60}")
"$PY" "$ROOT/tools/phase16/endurance.py" --minutes "$minutes" --sample 60 --poll 10 --out "$out"
echo "results in $out"
