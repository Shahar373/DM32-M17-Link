# SPDX-License-Identifier: MIT
"""M17Link Audio Lab: a local listening test with the codecs the radio firmware compiles. Nothing leaves this computer."""
import os
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parents[2]


def home():
    """Where the built codecs, the recordings and the answers live: outside the repository, so that nothing personal can be committed."""
    h = os.environ.get("M17LAB_HOME")
    if h:
        return Path(h)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "M17LinkAudioLab"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "m17link-audiolab"
