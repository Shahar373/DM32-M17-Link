#!/bin/sh
# SPDX-License-Identifier: MIT
# FP2.1: compare the candidates on your own recordings. Runs only on this computer.
#   tools/audio-lab/fp21/fp21_oldsdr.sh [--kind received|source] [--out DIR] FILES_OR_FOLDERS...
# The first run makes tools/audio-lab/.venv-fp21 and builds the codecs (needs network, git, cmake, a C compiler,
# python3-venv; ffmpeg for .ogg). Later runs need no network. Recordings never leave the computer.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
LAB=$(cd "$HERE/.." && pwd)
V=$LAB/.venv-fp21
if [ ! -x "$V/bin/python" ] || [ ! -f "$V/.ready" ]; then
	python3 -m venv "$V"
	"$V/bin/pip" install -q -r "$HERE/requirements.txt"
	"$V/bin/pip" install -q pyrnnoise || echo "pyrnnoise did not install: the RNNoise candidate is left out"
	touch "$V/.ready"
fi
[ -f "$LAB/build/fp21/libfp21mbe.so" ] && [ -f "$LAB/build/native/libaudiolab_native.so" ] || "$HERE/build.sh"
PYTHONPATH=$LAB AUDIOLAB_NO_DEVICES=1 exec "$V/bin/python" -m fp21 process "$@"
