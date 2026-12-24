# SPDX-License-Identifier: MIT
"""What the connected radio and this gateway can do (``GET /api/v1/features``; SHARED_CONTRACTS C1, C4).

Decided by GET_INFO capability bits only, never by the image's name. A bit that is not reported means "not available",
with the reason; unknown bits are ignored. FP3 (source 5ea1b0d) reports none of the FP3.1 bits, so the FP3.1 functions
of the radio are off with it and everything else works as before."""
from __future__ import annotations

CONTRACTS = {"fp31": 2}

# name -> capability bit (host/sdk/python/m17link/kiss.py; 16-19: host contract; 20-22: reserved for FP3.1 firmware)
RADIO_BITS = {"hd_data_rx": 16, "hd_data_tx": 17, "hd_live_rx": 18, "hd_live_tx": 19,
              "unit_id": 20, "role_auto": 21, "link_report": 22}


def radio_capabilities(backend) -> dict:
    a = getattr(backend, "adapter", None)
    connected = bool(a is not None and a.connected)
    bits = int(a.info.capabilities) if connected else 0
    why = "" if connected else ("no radio that reports capabilities" if a is None else "the radio is not connected")
    out = {"connected": connected, "why_unknown": why, "firmware": str(getattr(a.info, "firmware", "")) if connected else "",
           "control_version": getattr(a.info, "protocol_version", None) if connected else None}
    out["features"] = {name: bool(bits >> bit & 1) if connected else None for name, bit in RADIO_BITS.items()}
    return out


def features(gw, mounted: list) -> dict:
    return {"schema": "fp31.features", "version": 1, "contracts": dict(CONTRACTS),
            "modules": [{"name": n, "available": not problem, "problem": problem} for n, _, problem in mounted],
            "radio": radio_capabilities(gw.backend)}
