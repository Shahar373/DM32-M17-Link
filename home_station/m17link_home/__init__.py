# SPDX-License-Identifier: MIT
"""M17Link Home Station: a Raspberry Pi 5 home appliance around the existing M17Link components.

Profile A (receive-only, the default): the existing SDR receiver (sdr/m17link_sdr) runs as its own service; the home
station watches it, stores what it decoded, and shows it on a dashboard. Profile B (radio gateway): the existing
M17Link Gateway (gateway/m17link_gateway) runs as its own service; the home station reads its REST API with a
viewer token.

Rules the whole package keeps:
* it never transmits, never arms a radio and never authorizes a transmission: it holds no radio privilege at all;
* it never opens a receiver or a serial port itself (only the receiver worker does, under a device lock);
* it never contacts Telegram: forwarding is done by the existing receiver bridge or gateway, and only observed here;
* simulated, synthetic and replayed data is labelled as such everywhere it is shown;
* no secret is stored in its database, written to its logs, shown by its API or put in a backup.
"""
from __future__ import annotations

import os
import sys

__version__ = "0.1.0"

PRODUCT = "M17Link Home Station"


def _repo_paths() -> None:
    """Running from a source checkout (tests, the demo): make the gateway, the SDR receiver and the SDK importable
    when they are not installed. An installed system has them in its virtual environment."""
    import importlib.util
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    for mod, sub in (("m17link_gateway", "gateway"), ("m17link_sdr", "sdr"), ("m17link", os.path.join("host", "sdk",
                                                                                                        "python"))):
        if importlib.util.find_spec(mod) is None:
            p = os.path.join(root, sub)
            if os.path.isdir(p) and p not in sys.path:
                sys.path.insert(0, p)


_repo_paths()
