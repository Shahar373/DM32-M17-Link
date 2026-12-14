# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""M17Link SDR receiver: receive-only M17 message monitor with an optional private Telegram notification.

RECEIVE ONLY. Nothing in this package opens a transmit stream, configures a transmitter, keys a radio or sends an
acknowledgement over the air. A decoded message can only ever leave the computer as a Telegram notification, and
only when the operator has configured and enabled that.
"""
from __future__ import annotations

import pathlib
import sys

__version__ = "0.4.0"


def _sdk_path() -> None:
    """Make the m17link SDK importable from a source checkout or the Windows package layout (unless PYTHONPATH
    already provides one, e.g. the Windows package's SDK with its DLL)."""
    import importlib.util
    if importlib.util.find_spec("m17link") is not None:
        return
    here = pathlib.Path(__file__).resolve().parent
    for cand in (here.parents[1] / "host" / "sdk" / "python",      # repository: sdr/m17link_sdr -> host/sdk/python
                 here.parents[1] / "sdk" / "python"):              # Windows package: sdr/m17link_sdr -> sdk/python
        if (cand / "m17link" / "core.py").exists() and str(cand) not in sys.path:
            sys.path.insert(0, str(cand))
            return


_sdk_path()
