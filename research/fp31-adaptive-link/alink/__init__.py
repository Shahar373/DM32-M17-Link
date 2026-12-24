# SPDX-License-Identifier: MIT
"""Adaptive link research for FP3.2 (session S5). HOST and SIMULATION only: nothing here reaches a radio, and nothing in production imports it.

It reads the earlier study's prototype (research/m17link-hd-voice-data/hdlab) and never changes it."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
HD = Path(os.environ.get("ALINK_HD", ROOT / "research" / "m17link-hd-voice-data"))   # a built copy may live elsewhere
sys.path.insert(0, str(HD))
