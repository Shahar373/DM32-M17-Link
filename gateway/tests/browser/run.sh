#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Browser tests for the gateway web application, against the SIMULATED gateway (no radio, no RF, mock Telegram).
#   gateway/tests/browser/run.sh            build the app if needed, start the backend, run all tests
#   SHARD=2/4 gateway/tests/browser/run.sh  one of four parts, to run them side by side (part 1 also runs hddata and live_audio)
#   ONLY=voice gateway/tests/browser/run.sh run the tests whose name matches
# Needs: Node 20+, Playwright with Chromium (require('playwright')), Python with the gateway dependencies.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
GW="$(cd "$HERE/../.." && pwd)"
REPO="$(cd "$GW/.." && pwd)"
FE="$GW/frontend"
PY="${PYTHON:-python3}"
export SHARD="${SHARD:-1/1}"

# 1. build when dist is missing or older than the sources
if [ ! -f "$FE/dist/index.html" ] || [ -n "$(find "$FE/src" "$FE/public" "$FE/index.html" "$FE/package.json" -newer "$FE/dist/index.html" -print -quit)" ]; then
  echo "== building the web application"
  if [ ! -d "$FE/node_modules" ]; then "$GW/scripts/build_frontend.sh"; else (cd "$FE" && npm run typecheck && npm run build); fi
fi

# 2. the simulated backend on a free port with a temporary data directory
PORT="$("$PY" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
DATA="$(mktemp -d -t m17gw-browser-XXXXXX)"
LOG="$DATA/backend.log"
export PYTHONPATH="$GW/vgw:$REPO/station_map${PYTHONPATH:+:$PYTHONPATH}"
"$PY" -m m17link_vgw sim --port "$PORT" --data "$DATA" --time-scale 5 --static "$FE/dist" >"$LOG" 2>&1 &
PID=$!
cleanup() { kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; rm -rf "$DATA"; }
trap cleanup EXIT
for _ in $(seq 1 120); do
  if curl -fsS "http://127.0.0.1:$PORT/api/v1/health" >/dev/null 2>&1; then break; fi
  if ! kill -0 "$PID" 2>/dev/null; then echo "backend exited:"; cat "$LOG"; exit 1; fi
  sleep 0.25
done
curl -fsS "http://127.0.0.1:$PORT/api/v1/health" >/dev/null || { echo "backend did not start:"; cat "$LOG"; exit 1; }
echo "== backend (SIMULATION) on http://127.0.0.1:$PORT, data $DATA"
sleep 3 # let the simulated stations report a first position

# 3. the tests
cd "$HERE"
set +e
BASE="http://127.0.0.1:$PORT" node "$HERE/tests.mjs"
RC=$?
set -e
if [ $RC -eq 0 ] && [ -z "${ONLY:-}" ] && [ "${SHARD%%/*}" = 1 ]; then PYTHON="$PY" node "$HERE/hddata.mjs"; RC=$?; fi
if [ $RC -eq 0 ] && [ -z "${ONLY:-}" ] && [ "${SHARD%%/*}" = 1 ]; then PYTHON="$PY" node "$HERE/live_audio.mjs"; RC=$?; fi     # starts its own simulated backends
if [ $RC -ne 0 ]; then echo "== backend log (tail)"; tail -n 40 "$LOG"; fi
exit $RC
