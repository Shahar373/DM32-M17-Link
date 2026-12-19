#!/bin/sh
# SPDX-License-Identifier: MIT
# Dry run of the Raspberry Pi deployment scripts on a development machine or CI runner (HOST verification only:
# no systemd, no system user, nothing outside a temporary test root). Builds a release, installs it under
# M17VGW_ROOT, starts the installed gateway (simulator) briefly, checks /api/v1/health, backs up, installs again
# (idempotency: the configuration must be kept), then uninstalls without and with --purge.
#   gateway/deployment/test-dry-run.sh [--web]
set -eu
REPO=$(cd "$(dirname "$0")/../.." && pwd)
W=$(mktemp -d); R=$W/root; mkdir -p "$R"
PORT=${M17VGW_TEST_PORT:-18480}
PID=""
cleanup() { [ -n "$PID" ] && kill "$PID" 2>/dev/null; rm -rf "$W"; }
trap cleanup EXIT
fail() { echo "DRY-RUN FAILED: $*" >&2; exit 1; }
WEBARG="--no-web"; [ "${1:-}" = "--web" ] && WEBARG=""
# shellcheck disable=SC2086
TAR=$(sh "$REPO/gateway/deployment/raspberry-pi/make-release.sh" $WEBARG --out "$W/dist" | tail -n 1)
tar -C "$W" -xzf "$TAR"
REL=$(find "$W" -maxdepth 1 -type d -name 'm17link-vgw-*' | head -n 1)
export M17VGW_ROOT="$R" M17VGW_PORT="$PORT"
# K18: a release whose files were changed after the build is refused before anything is installed
[ -s "$REL/SHA256SUMS" ] || fail "the release has no SHA256SUMS"
cp -a "$REL" "$W/tampered"; echo "# changed" >> "$W/tampered/RELEASE"
if sh "$W/tampered/deployment/raspberry-pi/install.sh" > "$W/install0.log" 2>&1; then fail "a changed release was installed"; fi
grep -q "SHA256SUMS" "$W/install0.log" || { cat "$W/install0.log"; fail "the changed release was refused for another reason"; }
[ -e "$R/opt/m17link-gateway/current" ] && fail "the changed release left an installation behind"
rm -rf "$W/tampered"
sh "$REL/deployment/raspberry-pi/install.sh" --profile oldsdr-sim > "$W/install1.log" 2>&1 || { cat "$W/install1.log"; fail "install"; }
grep -q "release files verified (SHA256SUMS)" "$W/install1.log" || fail "install did not verify SHA256SUMS"
C=$R/etc/m17link-gateway/vehicle-gateway.toml
[ -f "$C" ] || fail "no configuration written"
grep -q '^tx_enabled = false' "$C" || fail "physical TX is not disabled in the installed configuration"
grep -q '^sharing_enabled = false' "$C" || fail "location sharing is not disabled in the installed configuration"
grep -q "^backend = \"simulator\"" "$C" || fail "profile oldsdr-sim was not installed"
# point the installed configuration at the test root
sed -i "s|^data_dir = .*|data_dir = \"$R/var/lib/m17link-gateway/vehicle\"|; s|^port = 8480|port = $PORT|; \
s|^token_file = \"/var/lib|token_file = \"$R/var/lib|" "$C"
echo "# test marker" >> "$C"
CUR=$R/opt/m17link-gateway/current
M17LINK_VGW_VENDOR=$CUR/vendor M17LINK_LIB=$CUR/lib/libm17link.so "$CUR/venv/bin/python" -m m17link_vgw run --config "$C" \
  > "$W/run.log" 2>&1 &
PID=$!
i=0; until curl -fsS "http://127.0.0.1:$PORT/api/v1/health" 2>/dev/null | grep -q '"ok":true'; do
  i=$((i + 1)); [ $i -gt 30 ] && { cat "$W/run.log"; fail "health"; }; sleep 1; done
echo "health ok"
if [ "${DRYRUN_ENDURANCE_SMOKE:-0}" = 1 ]; then
  # opt-in (about 20 minutes): the real runner of the INSTALLED release in its own venv, detached, for DRYRUN_ENDURANCE_HOURS (default 0.3 h = 18 min)
  export M17_EVIDENCE_BASE="$W/evidence"
  sh "$CUR/deployment/raspberry-pi/run-endurance.sh" start --hours "${DRYRUN_ENDURANCE_HOURS:-0.3}" > "$W/endurance-start.log" 2>&1 || { cat "$W/endurance-start.log"; fail "run-endurance start"; }
  ED=$(ls -d "$W"/evidence/endurance-* | tail -n 1)
  i=0; until [ -f "$ED/result.json" ]; do i=$((i + 1)); [ $i -gt 1500 ] && { tail -n 20 "$ED/run.log"; fail "the installed endurance run did not finish"; }; sleep 1; done
  sh "$CUR/deployment/raspberry-pi/run-endurance.sh" status "$ED" | grep -q "FINISHED" || fail "status does not say FINISHED"
  [ -s "$ED/progress.json" ] && [ -s "$ED/meta.txt" ] && [ -s "$ED/run.log" ] || fail "endurance evidence files missing"
  echo "installed-release endurance smoke ok"
fi
# the 12 h endurance command is part of the installed release (never started here: a stub runner is used by the unit tests)
for f in run_endurance.py run_vehicle12h.py report_md.py; do [ -f "$CUR/endurance/$f" ] || fail "release lacks endurance/$f"; done
[ -x "$CUR/deployment/raspberry-pi/run-endurance.sh" ] || [ -f "$CUR/deployment/raspberry-pi/run-endurance.sh" ] || fail "release lacks run-endurance.sh"
M17_EVIDENCE_BASE="$W/evidence" sh "$CUR/deployment/raspberry-pi/run-endurance.sh" list > /dev/null || fail "run-endurance.sh list"
if [ -z "$WEBARG" ]; then
  [ -f "$CUR/web/index.html" ] || fail "release lacks the web app (web/index.html)"
  curl -fsS "http://127.0.0.1:$PORT/" | grep -qi "<html" || fail "the web app is not served at /"
  echo "web app served"
fi
# the installed release can run the SIMULATED DM32 (own port and data dir; never a serial port)
SP=$((PORT+1)); sh "$CUR/deployment/raspberry-pi/run-sim-dm32.sh" --port "$SP" --data "$W/simdm32" > "$W/simdm32.log" 2>&1 &
SPID=$!
n=0; until curl -fsS "http://127.0.0.1:$SP/api/v1/health" > /dev/null 2>&1; do n=$((n+1)); [ $n -gt 40 ] && { cat "$W/simdm32.log"; kill $SPID 2>/dev/null; fail "simulated DM32 did not start"; }; sleep 0.5; done
sleep 1
curl -fsS "http://127.0.0.1:$SP/api/v1/radio/dm32" | grep -q '"simulated": *true' || { kill $SPID 2>/dev/null; fail "dm32 view not simulated"; }
kill $SPID 2>/dev/null; wait $SPID 2>/dev/null || true
echo "simulated DM32 from the installed release ok"
code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/v1/status")
[ "$code" = 401 ] || fail "status without login answered $code (expected 401)"
sh "$CUR/deployment/raspberry-pi/backup.sh" || fail "backup"
find "$R/var/lib/m17link-gateway/vehicle-backups" -name gateway.sqlite3 | grep -q . || fail "no backup database"
kill "$PID"; wait "$PID" 2>/dev/null || true; PID=""
sh "$REL/deployment/raspberry-pi/install.sh" > "$W/install2.log" 2>&1 || { cat "$W/install2.log"; fail "second install"; }
grep -q '^# test marker' "$C" || fail "the second install overwrote the configuration"
cp -R "$CUR/deployment/raspberry-pi" "$W/scripts"
sh "$W/scripts/uninstall.sh" --yes > /dev/null || fail "uninstall"
[ -f "$C" ] && [ -d "$R/var/lib/m17link-gateway/vehicle" ] || fail "uninstall without --purge removed data"
[ ! -e "$CUR" ] || fail "uninstall left the program files"
sh "$REL/deployment/raspberry-pi/install.sh" > /dev/null 2>&1 || fail "reinstall"
sh "$W/scripts/uninstall.sh" --purge --yes > /dev/null || fail "purge"
[ ! -e "$C" ] || fail "purge kept the configuration"
find "$R/root" -name gateway.sqlite3 | grep -q . || fail "purge made no final backup"
echo "DRY-RUN PASSED (HOST: scripts under a test root; systemd, user creation and the Pi itself not exercised)"
