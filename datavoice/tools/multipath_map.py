#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Two-ray multipath map of the M17 receiver (SYNTHETIC IQ): delay x amplitude x echo phase -> frames received exactly.
Writes JSON on stdout. Reproduces the KNOWN_ISSUES 14 investigation (docs/data-only-voice/data/multipath_map.json)."""
import cmath
import json
import math
import os
import pathlib
import sys

R = pathlib.Path(__file__).resolve().parents[2]
for p in (R / "host/sdk/python", R / "sdr", R / "datavoice"):
    sys.path.insert(0, str(p))
os.environ.setdefault("M17LINK_LIB", str(R / "build/core/libm17link.so"))
from m17link_dv import e2e  # noqa: E402
from m17link_sdr import channel  # noqa: E402


def main() -> int:
    clip = e2e.clip_payloads(2.0)
    rows = []
    for d_us in (50, 100, 150, 200, 208, 250, 300, 416):
        for amp in (0.3, 0.5, 0.7):
            for ph in (0, 90, 180, 270):
                imp = channel.Impairments(cnr_db=35.0, multipath=[(d_us * 1e-6, amp * cmath.exp(1j * math.radians(ph)))])
                r = e2e.impaired(clip, 3200, imp)
                rows.append({"delay_us": d_us, "amp": amp, "phase_deg": ph, "exact": r["exact"], "sent": r["sent"],
                             "wrong": r["wrong"], "streams": r["streams"]})
    print(json.dumps({"label": "SYNTHETIC", "symbol_us": round(1e6 / 4800, 1), "cnr_db": 35.0, "rows": rows}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
