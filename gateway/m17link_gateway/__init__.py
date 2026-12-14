# SPDX-License-Identifier: MIT
"""M17Link Gateway: a headless service between a DM32 running M17Link firmware and other channels (a web dashboard,
Telegram, Studio). See docs/phase10/ARCHITECTURE.md.

Rules the whole package keeps:
* the radio's operator arms TX on the radio itself; the gateway never arms it and never bypasses it;
* every transmission also needs an authorization recorded in the gateway (manual by default);
* nothing queued before a restart is transmitted after it without a new authorization;
* simulated data is labelled as such everywhere it is shown.
"""
from __future__ import annotations

import os
import sys

__version__ = "0.1.0"

# Running from the repository (tests, the offline demo): use the SDK next to us when it is not installed.
try:  # pragma: no cover - depends on the environment
    import m17link  # noqa: F401
except ImportError:  # pragma: no cover
    _sdk = os.path.join(os.path.dirname(__file__), "..", "..", "host", "sdk", "python")
    if os.path.isdir(_sdk):
        sys.path.insert(0, os.path.abspath(_sdk))
