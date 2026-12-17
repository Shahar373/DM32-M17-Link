# SPDX-License-Identifier: MIT
"""SYNTHETIC TX waveform comparison (ramp 0/1/2/5 ms) -> sdr/results/waveform/tx_ramp_comparison.json.

    PYTHONPATH=sdr:host/sdk/python python sdr/benchmarks/tx_waveform.py

Samples only: nothing is transmitted. Not a regulatory measurement (no RF power, no PA non-linearity, no instrument).
"""
import json
import pathlib

import numpy as np

from m17link_sdr import channel, modem_tx, waveform
from m17link_sdr.modem_rx import ModemReceiver

RATE, TEXT = 1_000_000.0, "שלום מהטלגרם"


def main() -> None:
    syms = waveform.sms_symbols(TEXT)
    rows = []
    for ramp in (0.0, 1.0, 2.0, 5.0):
        b = modem_tx.M17Transmitter(RATE, 0.0, ramp_ms=ramp).sms("4Z5ABC", "@ALL", TEXT)
        r = waveform.analyze_iq(b.iq, RATE, 0.0, syms)
        got = []
        rx = ModemReceiver(RATE, 0.0, on_message=got.append)
        pad = np.zeros(int(0.2 * RATE), np.complex64)
        z = channel.apply(np.concatenate([pad, b.iq, pad]), RATE, channel.Impairments(cnr_db=30), seed=1,
                          signal_power=0.8)
        for c in channel.chunks(z, 65536):
            rx.feed(c)
        rx.close()
        sp, ed = r["spectrum"], r["edges"]
        rows.append({"ramp_ms": ramp, "airtime_s": round(b.airtime_s, 4), "peak_abs": round(float(np.max(np.abs(b.iq))), 4),
                     "decoded_exact": [m.text for m in got] == [TEXT], "hard_on_step": ed["hard_on_step"],
                     "rise_samples_to_90pct": ed["rise_samples_to_90pct"],
                     "oob_beyond_12k5_dbc_whole_burst": sp["whole_input"]["oob_beyond_12k5_dbc"],
                     "oob_beyond_12k5_dbc_steady": sp["oob_beyond_12k5_dbc"],
                     "acpr_upper_dbc": sp["whole_input"]["acpr_upper_dbc"],
                     "acpr_lower_dbc": sp["whole_input"]["acpr_lower_dbc"],
                     "obw99_hz": sp["obw99_hz"], "bw_26db_hz": sp["bw_26db_hz"],
                     "levels_after_rx_rrc_hz": {k: v["mean_hz"] for k, v in
                                                r["symbol_levels"]["after_rx_rrc"]["levels"].items()},
                     "deviation_peak_hz": r["deviation"]["peak_hz"]})
    doc = {"label": "SYNTHETIC", "note": waveform.analyze_iq.__doc__.split(".")[0], "rate_hz": RATE, "text": TEXT,
           "rows": rows}
    out = pathlib.Path("sdr/results/waveform")
    out.mkdir(parents=True, exist_ok=True)
    (out / "tx_ramp_comparison.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for r in rows:
        print(r["ramp_ms"], r["oob_beyond_12k5_dbc_whole_burst"], r["acpr_upper_dbc"], r["decoded_exact"])


if __name__ == "__main__":
    main()
