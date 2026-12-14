#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# The 24-hour soak, for the operator to run on the Raspberry Pi (docs/home-station/24H_SOAK.md).
#
#   tools/home_station/soak_24h.sh --synthetic [--hours 24] [--out DIR]
#       a separate, temporary home station (its own directories and port) with the real receiver worker fed by the
#       SYNTHETIC IQ source and the offline mock Telegram, under mixed load (API polling, WebSocket clients incl. a
#       slow one, a worker SIGKILL every 15 min, a backup every 20 min). Touches no hardware and no installed service.
#       Stop the installed services first if you want the Pi's whole CPU for it.
#
#   tools/home_station/soak_24h.sh --installed [--hours 24] [--out DIR]
#       observes the INSTALLED services as they run (read only): every 60 s the memory, threads and open files of
#       m17link-home and m17link-home-receiver (and m17link-gateway if present), their restart counters, the CPU
#       temperature and throttling, the disk, and the dashboard's /api/v1/livez. Changes nothing.
#
# Both write DIR/soak.csv (or perf.json) and DIR/summary.txt. Run it under nohup or tmux:
#   nohup tools/home_station/soak_24h.sh --installed --out ~/soak > ~/soak.log 2>&1 &
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
MODE="" SECS="" HOURS=24 OUT="$PWD/m17link-home-soak-$(date -u +%Y%m%dT%H%M%SZ)" PORT=8020 INTERVAL=60
while [ $# -gt 0 ]; do
  case "$1" in
    --synthetic) MODE=synthetic; shift ;;
    --installed) MODE=installed; shift ;;
    --hours) HOURS=$2; shift 2 ;;
    --seconds) SECS=$2; shift 2 ;;
    --out) OUT=$2; shift 2 ;;
    --port) PORT=$2; shift 2 ;;
    --interval) INTERVAL=$2; shift 2 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
[ -n "$MODE" ] || { sed -n '2,20p' "$0"; exit 2; }
mkdir -p "$OUT"
PY=python3
[ -x /opt/m17link-home/current/venv/bin/python ] && PY=/opt/m17link-home/current/venv/bin/python

if [ "$MODE" = synthetic ]; then
  cd "$HERE/../../home_station"
  exec "$PY" "$HERE/perf.py" --scenarios soak --soak-minutes "$(( HOURS * 60 ))" --out "$OUT"
fi

CSV=$OUT/soak.csv
UNITS=(m17link-home m17link-home-receiver m17link-gateway)
{
  printf 'epoch,unit,pid,rss_kb,threads,fds,restarts,active'
  printf ',temp_c,throttled,disk_pct,livez_ms\n'
} > "$CSV"
END=$(( $(date +%s) + ${SECS:-$(( HOURS * 3600 ))} ))
echo "observing ${UNITS[*]} for $HOURS h every $INTERVAL s -> $CSV"
while [ "$(date +%s)" -lt "$END" ]; do
  now=$(date +%s)
  temp=""; [ -r /sys/class/thermal/thermal_zone0/temp ] && temp=$(awk '{printf "%.1f", $1/1000}' /sys/class/thermal/thermal_zone0/temp)
  thr=""; command -v vcgencmd >/dev/null 2>&1 && thr=$(vcgencmd get_throttled 2>/dev/null | cut -d= -f2)
  disk=$(df -P /var/lib 2>/dev/null | awk 'NR==2 {gsub("%","",$5); print $5}')
  t0=$(date +%s%N)
  if "$PY" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:$PORT/api/v1/livez', timeout=5)" 2>/dev/null; then
    lz=$(( ($(date +%s%N) - t0) / 1000000 ))
  else
    lz=-1
  fi
  for u in "${UNITS[@]}"; do
    systemctl cat "$u" >/dev/null 2>&1 || continue
    pid=$(systemctl show -p MainPID --value "$u" 2>/dev/null || echo 0)
    rs=$(systemctl show -p NRestarts --value "$u" 2>/dev/null || echo "")
    act=$(systemctl is-active "$u" 2>/dev/null || true)
    rss="" thr_n="" fds=""
    if [ "${pid:-0}" != 0 ] && [ -r "/proc/$pid/status" ]; then
      rss=$(awk '/^VmRSS/ {print $2}' "/proc/$pid/status")
      thr_n=$(awk '/^Threads/ {print $2}' "/proc/$pid/status")
      fds=$(ls "/proc/$pid/fd" 2>/dev/null | wc -l)
    fi
    printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' "$now" "$u" "$pid" "$rss" "$thr_n" "$fds" "$rs" "$act" \
      "$temp" "$thr" "$disk" "$lz" >> "$CSV"
  done
  sleep "$INTERVAL"
done

"$PY" - "$CSV" > "$OUT/summary.txt" <<'PY'
import csv, statistics, sys
rows = list(csv.DictReader(open(sys.argv[1])))
t0 = min(int(r["epoch"]) for r in rows) if rows else 0
print("M17Link Home Station soak summary (installed services, observed read-only)")
for unit in sorted({r["unit"] for r in rows}):
    pts = [((int(r["epoch"]) - t0), int(r["rss_kb"]) / 1024) for r in rows if r["unit"] == unit and r["rss_kb"]]
    after = [p for p in pts if p[0] >= 3600] or pts         # the first hour is warm-up
    if len(after) < 3:
        print(f"{unit}: not enough samples"); continue
    xs, ys = [p[0] for p in after], [p[1] for p in after]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs) or 1
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den * 3600
    q = max(1, len(after) // 4)
    pids = {r["pid"] for r in rows if r["unit"] == unit}
    rs = [r["restarts"] for r in rows if r["unit"] == unit and r["restarts"]]
    print(f"{unit}: RSS start {pts[0][1]:.1f} MB, end {pts[-1][1]:.1f} MB, max {max(ys):.1f} MB; after warm-up: "
          f"first-quarter median {statistics.median(ys[:q]):.1f} MB, last-quarter median {statistics.median(ys[-q:]):.1f} MB, "
          f"trend {slope:+.2f} MB/h; processes seen {len(pids)}; systemd restarts {rs[0] if rs else '?'} -> {rs[-1] if rs else '?'}")
lz = [int(r["livez_ms"]) for r in rows if r["unit"] == "m17link-home"]
if lz:
    print(f"dashboard /livez: {sum(1 for x in lz if x < 0)} failed of {len(lz)}; median {statistics.median([x for x in lz if x >= 0] or [0])} ms")
temps = [float(r["temp_c"]) for r in rows if r["temp_c"]]
if temps:
    print(f"CPU temperature: max {max(temps):.1f} C")
print("A memory trend is only meaningful after warm-up and over many hours; a flat last-quarter median is the evidence.")
PY
cat "$OUT/summary.txt"
