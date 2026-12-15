#!/bin/sh
# SPDX-License-Identifier: MIT
# Linux: isolated environment in .venv, dependencies, doctor and self-test. Host only; never touches a radio.
set -eu
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
command -v "$PY" >/dev/null 2>&1 || { echo "[ERROR 10] $PY not found (install python3, python3-venv)"; exit 1; }
"$PY" -c 'import sys,struct; sys.exit(0 if sys.version_info>=(3,11) and struct.calcsize("P")==8 else 1)' || {
  echo "[ERROR 11] Python 3.11+ 64-bit is required"; exit 1; }
[ -x .venv/bin/python ] || "$PY" -m venv .venv || { echo "[ERROR 12] python3 -m venv failed (apt install python3-venv)"; exit 1; }
PIPARGS=""
[ -d wheelhouse ] && PIPARGS="--no-index --find-links wheelhouse"
# shellcheck disable=SC2086
.venv/bin/python -m pip install --disable-pip-version-check -q $PIPARGS -r requirements.txt || {
  echo "[ERROR 13] pip install failed (network, or provide a wheelhouse/ folder)"; exit 1; }
# shellcheck disable=SC2086
.venv/bin/python -m pip install --disable-pip-version-check -q $PIPARGS -r requirements-optional.txt 2>/dev/null || \
  echo "[note] optional sounddevice not installed (browser UI does not need it)"
.venv/bin/python -m audiolab doctor
.venv/bin/python -m audiolab selftest
echo "Installed. Start with ./start_audio_lab.sh  (optional radio fixed-point backend: ./build_native.sh)"
