# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SYNTHETIC / FILE_REPLAY / HOST study: one common RX+TX sample rate, 1.0 versus 1.2 MS/s.

The laboratory uses RX 1.0 MS/s and TX 1.2 MS/s. A common rate would remove the sample-rate write between RX and TX.
What this study can say (no hardware): receive performance of the modem receiver at both rates on the same channel
model (decode, false busy, detection, reference bins, CPU, memory, replay from SigMF), and the TX waveform length.
What it cannot say: whether the AD936x FIR chain locks and settles at either rate in either direction, how long the
sample-rate write takes, or whether TX at 1.0 MS/s is clean: those are physical questions (see the Hebrew procedure).
    python -m m17link_sdr.rate_study --out results/rate_study
"""
from __future__ import annotations

import argparse
import json
import pathlib
import resource
import tempfile
import time

import numpy as np

from . import activity, replay, rxfilter, testsig
from .modem_rx import ModemReceiver

OFFSET, SIGMA, BW = 50_000.0, 0.01, 200_000.0


def scenario(rate: float, cnr_db: float, seed: int, texts=("HELLO FROM PLUTO", "בדיקה")):
    tr = testsig.build(list(texts), rate=rate, offset_hz=OFFSET, seed=seed, lead_s=0.4, gap_s=0.5, tail_s=0.5)
    noise = rxfilter.filtered_noise(len(tr.z), rate, BW, lo_offset_hz=OFFSET, sigma=SIGMA, seed=seed + 100)
    ref = 2 * SIGMA ** 2 * 12_500.0 / rate
    z = (noise + tr.z * np.sqrt(ref * 10 ** (cnr_db / 10) / tr.signal_power)).astype(np.complex64)
    return tr, z


def decode(z, rate, floor="passband"):
    got = []
    rx = ModemReceiver(rate, OFFSET, label="SYNTHETIC", floor_estimator=floor, on_message=got.append)
    det = activity.ActivityDetector(rate, clock=lambda: 0.0).attach(rx)
    st = []
    rx.segment_listeners.append(lambda e, en, m: st.append((en, det.state)))
    t0 = time.process_time()
    for i in range(0, len(z), 32768):
        rx.feed(z[i:i + 32768])
    rx.flush()
    cpu = time.process_time() - t0
    info = {"nfft": rx.fe.nfft, "bin_hz": round(rx.fe.bin_hz, 1), "ref_bins": rx.m.get("floor_reference_bins"),
            "reliable": rx.m["floor_reliable"], "afc_max_cfo_hz": rx.max_cfo}
    rx.close()
    return [m.text for m in got], st, cpu, info


def study(cnrs=(6, 8, 12), seeds=range(1, 31)):
    out = {}
    for rate in (1_000_000.0, 1_200_000.0):
        r = {"rate": rate, "decode": {}, "tx_samples_for_one_short_message": None}
        for cnr in cnrs:
            ok = tot = 0
            cpus = []
            for sd in seeds:
                tr, z = scenario(rate, cnr, sd, texts=("HELLO FROM PLUTO",))
                texts, st, cpu, info = decode(z, rate)
                tot += len(tr.texts)
                ok += sum(t in texts for t in tr.texts)
                cpus.append(cpu / (len(z) / rate))
            r["decode"][f"cnr{cnr}"] = f"{ok}/{tot}"
            r["cpu_s_per_signal_s"] = round(float(np.median(cpus)), 4)
        z = rxfilter.filtered_noise(int(6 * rate), rate, BW, lo_offset_hz=OFFSET, sigma=SIGMA, seed=3)
        _, st, cpu, info = decode(z, rate)
        r["idle_noise"] = {"busy_segments": round(float(np.mean([e for e, _ in st[24:]])), 4),
                           "idle_share": round(float(np.mean([s == activity.IDLE for _, s in st[24:]])), 4), **info}
        tr, zz = scenario(rate, 15, 1, texts=("HELLO FROM PLUTO",))
        r["burst_samples_one_message"] = int(tr.ends[0] - tr.starts[0])
        r["burst_seconds"] = round((tr.ends[0] - tr.starts[0]) / rate, 4)
        with tempfile.TemporaryDirectory() as d:                       # FILE_REPLAY: the same IQ through a SigMF recording
            p = replay.write_sigmf(pathlib.Path(d) / "r", zz, rate, 431_850_000.0, label="SYNTHETIC", offset_hz=OFFSET, overwrite=True)
            res = replay.replay_decode(p, "modem")
            r["replay_modem_messages"] = len(res["messages"])
        out[f"{rate / 1e6:.1f}MSps"] = r
    out["rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="results/rate_study")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    res = {"label": "SYNTHETIC + FILE_REPLAY + HOST timing (x86_64, not a Pi); no hardware",
           "results": study((10,), range(1, 3)) if a.quick else study()}
    p = pathlib.Path(a.out)
    p.mkdir(parents=True, exist_ok=True)
    (p / "rate_study.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res["results"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
