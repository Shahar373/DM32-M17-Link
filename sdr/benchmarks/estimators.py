# SPDX-License-Identifier: MIT
"""SYNTHETIC accuracy of the modem's CNR and carrier-offset estimates -> sdr/results/estimators/estimators.json.

    PYTHONPATH=sdr:host/sdk/python python sdr/benchmarks/estimators.py
"""
import json
import pathlib

import numpy as np

from m17link_sdr import channel, testsig
from m17link_sdr.modem_rx import ModemReceiver

RATE, OFF = 250_000.0, 50_000.0


def one(cnr, cfo, seed):
    tr = testsig.build([testsig.CORPUS["mixed"]], rate=RATE, offset_hz=OFF, seed=seed, jitter_s=0.05)
    z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=cnr, cfo_hz=cfo), seed=seed, signal_power=tr.signal_power)
    got = []
    # read the estimates when the message is delivered (what an event consumer sees), not after the stream ends
    rx = ModemReceiver(RATE, OFF, on_message=lambda m: got.append(
        (m, rx.m["cfo_estimate_hz"], rx.m["cfo_total_hz"])))
    for c in channel.chunks(z, "variable", seed=seed):
        rx.feed(c)
    rx.flush()
    rx.close()
    if not got:
        return None
    m, afc, tot = got[0]
    return {"cnr_est": m.above_floor_db, "cfo_afc": afc, "cfo_total": tot}


def main():
    rows = []
    for cnr in (6, 8, 10, 15, 20, 30):
        for cfo in (0.0, 3600.0, -6000.0):
            r = [x for x in (one(cnr, cfo, 1000 * cnr + k) for k in range(30)) if x]
            e_cnr = [x["cnr_est"] - cnr for x in r if x["cnr_est"] is not None]
            e_afc = [x["cfo_afc"] - cfo for x in r if x["cfo_afc"] is not None]
            e_tot = [x["cfo_total"] - cfo for x in r if x["cfo_total"] is not None]

            def st(e):
                return None if not e else {"mean": round(float(np.mean(e)), 2), "std": round(float(np.std(e)), 2),
                                            "p95_abs": round(float(np.percentile(np.abs(e), 95)), 2), "n": len(e)}
            rows.append({"cnr_db": cnr, "cfo_hz": cfo, "decoded": len(r), "trials": 30, "cnr_error_db": st(e_cnr),
                         "cfo_afc_error_hz": st(e_afc), "cfo_total_error_hz": st(e_tot)})
            print(rows[-1])
    out = pathlib.Path("sdr/results/estimators")
    out.mkdir(parents=True, exist_ok=True)
    (out / "estimators.json").write_text(json.dumps({"label": "SYNTHETIC", "rate": RATE, "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
