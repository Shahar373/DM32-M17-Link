#!/bin/sh
# SPDX-License-Identifier: MIT
# On a computer WITH Internet: download the wheels an offline Windows 11 x64 + Python 3.12 install needs into
# ./wheelhouse. Copy the whole tools/audio-lab folder to the offline PC and run INSTALL_AUDIO_LAB.bat there.
# (Local use only: do not publish the wheelhouse.)
set -eu
cd "$(dirname "$0")"
PLAT=${PLAT:-win_amd64}; PYV=${PYV:-3.12}
python3 -m pip download --only-binary=:all: --platform "$PLAT" --python-version "$PYV" -d wheelhouse \
  -r requirements.txt -r requirements-optional.txt pytest pip setuptools
echo "wheelhouse ready for $PLAT / Python $PYV: $(ls wheelhouse | wc -l) files"
