#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Range and throughput from the simulated thresholds (ESTIMATE: Egli's median path loss, assumed noise figure, antennas and margin).
Only the ratios between waveforms are robust; kilometres depend on the assumptions below. Output: results/link_budget.json"""
import json
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
A = {"tx_dbm": 37.0, "antenna_dbi_each": -3.0, "noise_figure_db": 8.0, "margin_db": 10.0, "height_m": 1.5, "f_mhz": 435.0}


def sensitivity(cn0, nf=A["noise_figure_db"]):
    return -174 + nf + cn0


def range_km(cn0, f=A["f_mhz"], tx=A["tx_dbm"]):
    loss = tx + 2 * A["antenna_dbi_each"] - A["margin_db"] - sensitivity(cn0)
    k = 20 * np.log10(f) - 20 * np.log10(A["height_m"]) + 76.3 - 10 * np.log10(A["height_m"])        # Egli, mobile height below 10 m
    return 10 ** ((loss - k) / 40)


def main():
    g = json.loads((HERE / "results/wave_grid.json").read_text())["rows"]
    d = json.loads((HERE / "results/data_fer.json").read_text())["rows"]
    rows = []
    for r in g:
        for rx, q in r["rx"].items():
            t = q.get("cn0_fer_10pct")
            rows.append({"waveform": r["name"], "receiver": rx, "gross_bps": r["gross_bps"], "info_bps": round(r["gross_bps"] * 178 / 384), "obw99_hz": r["obw99_hz"],
                         "threshold_cn0": t, "reliable": q["fer_noiseless"] <= .01, "sensitivity_dbm": None if t is None else round(sensitivity(t), 1),
                         "range_km": None if t is None else round(float(range_km(t)), 2)})
    ref = next(r for r in rows if r["waveform"].startswith("DM32 4FSK 4800 dev 0.5Rs") and r["receiver"] == "dm32_12.5")
    for r in rows:
        if r["range_km"]:
            r["range_vs_m17_waveform"] = round(r["range_km"] / ref["range_km"], 2)
    fr = {}
    for n in ("m17_packet", "mcs1", "mcs2", "mcs3", "header_x2"):
        x = [(r["cn0"], max(r["fer"], 1e-4)) for r in d if r["frame"] == n and not r["doppler"]]
        c, f = map(np.array, zip(*x))
        t = float(np.interp(np.log(.1), np.log(f)[::-1], c[::-1]))
        fr[n] = {"threshold_cn0": round(t, 2), "sensitivity_dbm": round(sensitivity(t), 1), "range_km": round(float(range_km(t)), 2)}
    (HERE / "results/link_budget.json").write_text(json.dumps({"label": "ESTIMATE", "assumptions": A, "reference": ref, "waveforms": rows, "frames": fr}, indent=1))
    print(ref, fr)
    for r in rows:
        if r["reliable"] and r["threshold_cn0"] and ("0.5Rs" in r["waveform"] or "h=0.5" in r["waveform"] or "DM32" in r["waveform"]):
            print(f"{r['waveform']:46}{r['receiver']:10}{r['info_bps']:6} {r['sensitivity_dbm']} {r['range_km']} x{r['range_vs_m17_waveform']}")


main()
