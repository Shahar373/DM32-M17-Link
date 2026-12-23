# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in ("sdr", "hddata", "host/sdk/python", "research/m17link-hd-voice-data", "research/m17link-hd-voice-data/tests"):
    if str(ROOT / p) not in sys.path:
        sys.path.insert(0, str(ROOT / p))
