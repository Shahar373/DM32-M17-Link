#!/bin/sh
# SPDX-License-Identifier: MIT
# Offline tests; never opens a microphone, speaker, radio or the network.
set -eu
cd "$(dirname "$0")"
export AUDIOLAB_NO_DEVICES=1 AUDIOLAB_NO_GUI=1
.venv/bin/python -m audiolab selftest
.venv/bin/python -m pip install --disable-pip-version-check -q pytest >/dev/null 2>&1 || true
.venv/bin/python -m pytest -q ../../tests/audio-lab
