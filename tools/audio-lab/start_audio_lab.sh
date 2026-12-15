#!/bin/sh
# SPDX-License-Identifier: MIT
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { echo "Run ./install_audio_lab.sh first"; exit 1; }
exec .venv/bin/python -m audiolab serve "$@"
