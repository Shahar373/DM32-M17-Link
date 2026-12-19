#!/bin/sh
# SPDX-License-Identifier: MIT
# Start, watch and collect the 12-hour SIMULATED endurance run from an installed release. SIMULATION: the run starts its own
# simulator gateway on a free localhost port with a temporary data directory; it does not touch the installed service, its
# configuration or its data, and it never talks to a radio, an SDR or Telegram.
#
#   sh run-endurance.sh start [--hours 12] [--dir DIR]   start detached (survives SSH disconnection); refuses a second run
#   sh run-endurance.sh status [DIR]                      progress, failed checks, errors, memory, ETA; says if it was interrupted
#   sh run-endurance.sh list                              the evidence directories found
#
# Evidence: every run gets its own NEW directory (default ~/m17link-evidence/endurance-<UTC time>, never reused or
# overwritten): meta.txt (what was started), run.log, progress.json (rewritten every minute by the runner), result.json (only a
# run that reached its end writes it) and INTERRUPTED.txt (written by `status` when the process is gone without a result).
# A reboot or a killed process ends the run: it is NOT resumed automatically. Start a new one; the old directory stays.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$(cd "$HERE/../.." && pwd)
CURRENT=${M17VGW_ROOT:-}/opt/m17link-gateway/current
BASE=${M17_EVIDENCE_BASE:-$HOME/m17link-evidence}
die() { printf '[error] %s\n' "$*" >&2; exit 1; }

pick_python() {
  if [ -n "${PYTHON:-}" ]; then echo "$PYTHON"; return; fi
  for p in "$SRC/venv/bin/python" "$CURRENT/venv/bin/python"; do [ -x "$p" ] && { echo "$p"; return; }; done
  die "no release venv found (looked in $SRC/venv and $CURRENT/venv): run install.sh first, or set PYTHON"
}
alive() { [ -f "$1/pid" ] && kill -0 "$(cat "$1/pid")" 2>/dev/null; }

cmd=${1:-}; [ $# -gt 0 ] && shift || true
case "$cmd" in
  start)
    HOURS=12; DIR=""
    while [ $# -gt 0 ]; do
      case "$1" in --hours) HOURS=$2; shift 2 ;; --dir) DIR=$2; shift 2 ;; *) die "unknown option $1" ;; esac
    done
    RUNNER=${M17_ENDURANCE_RUNNER:-$SRC/endurance/run_vehicle12h.py}
    [ -f "$RUNNER" ] || die "runner not found: $RUNNER (this release was built without endurance/)"
    PY=$(pick_python)
    "$PY" -c 'import m17link_vgw' 2>/dev/null || die "$PY cannot import m17link_vgw (is the release installed into its venv?)"
    mkdir -p "$BASE"
    for d in "$BASE"/endurance-*; do
      [ -d "$d" ] && alive "$d" && die "a run is already in progress ($d, pid $(cat "$d/pid")); wait for it or look at it with: sh $0 status $d"
    done
    [ -n "$DIR" ] || DIR=$BASE/endurance-$(date -u +%Y%m%dT%H%M%SZ)
    [ -e "$DIR" ] && die "$DIR already exists: evidence directories are never reused"
    # the scenario has fixed minimum waits (outage and expiry phases): below 0.25 h it overruns its own plan (measured: a 0.02 h
    # request ran for more than 6 minutes and failed a check). 0.3 h is the shortest validated dry run
    if [ "${M17_ENDURANCE_ALLOW_SHORT:-0}" != 1 ] && ! awk -v h="$HOURS" 'BEGIN { exit !(h + 0 >= 0.25) }'; then
      die "--hours $HOURS is too short: the scenario needs at least 0.25 h (use 0.3 for a short dry run, 12 for the campaign)"
    fi
    mkdir -p "$DIR"
    {
      echo "started_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"; echo "host=$(hostname)"; echo "hours=$HOURS"
      echo "python=$("$PY" -V 2>&1)"; echo "release=$(sed -n 's/^name=//p' "$SRC/RELEASE" 2>/dev/null)"
      echo "label=SIMULATION (HOST measurement on this machine; no radio, no RF, no Telegram)"
      echo "command=$PY $RUNNER --hours $HOURS --out $DIR/result.json --progress $DIR/progress.json"
    } > "$DIR/meta.txt"
    # setsid: a new session, so the SSH hang-up (SIGHUP) does not reach it; nohup: ignore SIGHUP anyway; stdin from /dev/null
    setsid nohup "$PY" "$RUNNER" --hours "$HOURS" --out "$DIR/result.json" --progress "$DIR/progress.json" \
      > "$DIR/run.log" 2>&1 < /dev/null &
    echo $! > "$DIR/pid"
    sleep 2
    alive "$DIR" || { echo "[error] the run exited immediately; see $DIR/run.log" >&2; tail -n 20 "$DIR/run.log" >&2; exit 1; }
    echo "started: pid $(cat "$DIR/pid"), evidence in $DIR"
    echo "watch:   sh $0 status $DIR"
    ;;
  status)
    DIR=${1:-}
    [ -n "$DIR" ] || DIR=$(ls -d "$BASE"/endurance-* 2>/dev/null | sort | tail -n 1 || true)
    [ -d "${DIR:-/nonexistent}" ] || die "no evidence directory (looked in $BASE)"
    PY=$(pick_python)
    # a result wins over "still alive": the runner writes result.json a moment before its process exits
    if [ -s "$DIR/result.json" ]; then RUN=finished; elif alive "$DIR"; then RUN=running; else RUN=gone; fi
    "$PY" - "$DIR" "$RUN" <<'PYEOF'
import json, os, sys, time
d, run = sys.argv[1:3]
def load(n):
    try:
        with open(os.path.join(d, n)) as f: return json.load(f)
    except (OSError, ValueError): return None
p, r = load("progress.json"), load("result.json")
print("directory :", d)
for line in open(os.path.join(d, "meta.txt")) if os.path.exists(os.path.join(d, "meta.txt")) else []:
    if line.startswith(("started_utc", "hours", "host", "release")): print(line.rstrip())
if run == "finished" and r:
    bad = [c for c in r.get("checks", []) if c.get("result") == "FAIL"]
    nc = [c for c in r.get("checks", []) if c.get("result") == "not_checked"]
    print(f"state     : FINISHED  duration {r.get('duration_s')} s of {r.get('hours')} h  checks {len(r.get('checks', []))}  FAIL {len(bad)}  not_checked {len(nc)}  errors {r.get('error_count', r.get('errors'))}")
    for c in bad: print("  FAIL:", c.get("check"), c.get("observed"))
elif p:
    t, of = p.get("t_s", 0), p.get("of_s", 0)
    eta = (f", {int((of - t) / 60)} min left" if t <= of else ", overrunning its plan (fixed waits)") if run == "running" and of else ""
    print(f"state     : {run.upper()}  t={t:.0f} s of {of:.0f} s ({100 * t / of if of else 0:.1f} %){eta}")
    print(f"            failed checks {p.get('checks_failed')}  errors {p.get('errors')}  sent {p.get('sent')}  rss {p.get('rss_mb')} MB")
    if p.get("phases"): print("            last phase:", p["phases"][-1].get("what"))
    if run == "gone":
        note = os.path.join(d, "INTERRUPTED.txt")
        if not os.path.exists(note):
            with open(note, "w") as f:
                f.write(f"interrupted {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}: the process is gone and no result.json exists.\n"
                        f"last progress: t={t:.0f} s of {of:.0f} s (completed duration {t / 3600:.2f} h). Evidence kept; not resumed.\n")
        print("            INTERRUPTED: no result file. Completed duration at the last snapshot:", f"{t / 3600:.2f} h", "(see INTERRUPTED.txt)")
else:
    print(f"state     : {run.upper()}  (no progress file yet)")
PYEOF
    ;;
  list)
    ls -d "$BASE"/endurance-* 2>/dev/null || echo "(none in $BASE)"
    ;;
  *) sed -n '2,15p' "$0"; exit 2 ;;
esac
