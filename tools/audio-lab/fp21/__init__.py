# SPDX-License-Identifier: MIT
"""FP2.1 audio quality research (research/fp21-audio-quality). Offline, host only: nothing here opens a radio, an SDR,
a serial port or a network connection, and nothing here is in any firmware image."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/audio-lab: audiolab
os.environ.setdefault("AUDIOLAB_NO_DEVICES", "1")
FS = 8000
