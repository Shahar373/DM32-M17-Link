# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""M17Link SDR: the M17 receiver and monitor (with an optional private Telegram notification), and the SDR modem
layer used by the gateway (AFC receiver, telemetry, channel activity, voice framing, TX sample generation, Pluto
hardware abstraction, lab tools).

Transmission rules:

* The receiver, the monitor, the lab tools and every command of ``python -m m17link_sdr`` are RECEIVE ONLY. None
  of them opens a transmit stream, configures a transmitter, keys a radio or sends anything over the air.
* ``modem_tx`` only computes IQ samples. ``hw.pluto.PlutoRadio.transmit`` is the one function that can hand samples
  to a transmitter: it refuses unless its owner constructed it with ``allow_tx=True`` *and* armed it, and the
  gateway's TX gate (authorisation, scheduling, limits) stays in charge of when that happens.
* A decoded message can only leave the computer as a Telegram notification of the monitor, and only when the
  operator has configured and enabled that.
"""
from __future__ import annotations

import pathlib
import sys

__version__ = "0.5.0"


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


def provenance() -> dict:
    """Where this copy of m17link_sdr was imported from, and every other copy visible on sys.path (an installed
    wheel, a vendored release copy and a source checkout can all exist on one machine; the first on sys.path wins
    silently, so ``doctor`` reports the others)."""
    here = pathlib.Path(__file__).resolve().parent
    others = []
    for p in sys.path:
        try:
            c = (pathlib.Path(p or ".") / "m17link_sdr").resolve()
        except OSError:
            continue
        if c != here and (c / "__init__.py").exists() and str(c) not in others:
            others.append(str(c))
    return {"version": __version__, "path": str(here), "other_copies_on_sys_path": others,
            "installed": "site-packages" in str(here) or "dist-packages" in str(here)}


_sdk_path()
