# SPDX-License-Identifier: MIT
"""Model of the AD936x RX analog baseband low-pass at the gateway's tuning (channel 100 kHz from the LO, +-6 kHz).

    python sdr/benchmarks/rf_bw_model.py [--out sdr/results/rf_bw_model]

MODEL, not a measurement. Assumptions (see sdr/docs/RF_BANDWIDTH_REVIEW.md): the baseband corner is half the
``rf_bandwidth`` setting, the response is a 3rd-order Butterworth (the AD9361's BB LPF) times a 1st-order TIA pole at
2.5x the corner, and the driver's minimum and calibration scaling are unknown. The script reports, per setting and
per corner scale factor, the attenuation across the channel, its tilt and the group-delay variation, and how far out a
blocker reaches the ADC with less than 20 dB of analog rejection.
"""
from __future__ import annotations

import argparse
import json
import pathlib

import numpy as np


def response(f: np.ndarray, fc: float) -> np.ndarray:
    s = 1j * f / fc
    bw3 = 1.0 / (s ** 3 + 2 * s ** 2 + 2 * s + 1)          # 3rd-order Butterworth, normalised
    tia = 1.0 / (1 + 1j * f / (2.5 * fc))
    return bw3 * tia


def channel_metrics(fc: float, centre: float = 100e3, half: float = 6e3) -> dict:
    f = np.linspace(centre - half, centre + half, 241)
    h = response(f, fc)
    att = -20 * np.log10(np.abs(h))
    ph = np.unwrap(np.angle(h))
    gd = -np.gradient(ph, 2 * np.pi * f)
    ff = np.linspace(0, 2e6, 200001)
    rej = -20 * np.log10(np.abs(response(ff, fc)))
    reach = float(ff[np.argmax(rej >= 20.0)]) if (rej >= 20).any() else None
    return {"corner_hz": fc, "att_db_min": round(float(att.min()), 2), "att_db_max": round(float(att.max()), 2),
            "tilt_db": round(float(att.max() - att.min()), 2), "group_delay_us": round(float(gd.mean() * 1e6), 2),
            "group_delay_var_us": round(float((gd.max() - gd.min()) * 1e6), 3),
            "blocker_20db_rejection_from_hz": reach}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="sdr/results/rf_bw_model")
    a = ap.parse_args(argv)
    rows = []
    for rf_bw in (200e3, 250e3, 400e3):
        for scale in (0.8, 1.0, 1.4):
            fc = rf_bw / 2 * scale
            rows.append({"rf_bandwidth_hz": rf_bw, "corner_scale": scale, **channel_metrics(fc)})
            print(json.dumps(rows[-1]))
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "rf_bw_model.json").write_text(json.dumps({"label": "MODEL", "rows": rows}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
