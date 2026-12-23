# SPDX-License-Identifier: MIT
"""The receiver moved to the SDR package: sdr/m17link_sdr/hd_rx.py (this folder keeps the name the research's scripts and tests use). There is one copy."""
import sys
from pathlib import Path

_SDR = str(Path(__file__).resolve().parents[3] / "sdr")
if _SDR not in sys.path:
    sys.path.append(_SDR)
from m17link_sdr.hd_rx import FRAME, FS, SPS, WORDS, HdReceiver, _whitening, crc16, encode, viterbi  # noqa: E402, F401
