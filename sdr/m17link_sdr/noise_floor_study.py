# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SYNTHETIC / HOST study: original (wide reference) vs passband-aware noise-floor estimator on receiver-filtered noise.

For each scenario (RF bandwidth, interference) it feeds the same IQ to ModemReceiver with floor_estimator 'wide' (the
original), 'local' (the operator's temporary 18..35 kHz mask, runtime hack) and 'passband', and reports
  * false busy: share of idle-noise segments called energetic, and the ActivityDetector IDLE share;
  * missed activity: detection of an M17 burst / CW at a given in-channel CNR (state != IDLE during the burst);
  * decoding of the M17 bursts and the AFC estimate (must not change);
  * processing time per second of IQ.
Output is labelled SYNTHETIC (the passband is a model: rxfilter.py), not a hardware result.
    python -m m17link_sdr.noise_floor_study --out results/noise_floor
"""
from __future__ import annotations

import argparse
import json
import pathlib
import time

import numpy as np

from . import activity, rxfilter, testsig
from .modem_rx import ModemReceiver

RATE, OFFSET = 1_000_000.0, 50_000.0
SIGMA = 0.01


def make_rx(est: str, rate=RATE, offset=OFFSET, **kw):
    mode = "wide" if est == "local" else est
    rx = ModemReceiver(rate, offset, label="SYNTHETIC", floor_estimator=mode, **kw)
    if est == "local":
        fe = rx.fe
        freq = np.abs(fe.f)
        fe.legacy_mask = (freq > 18_000) & (freq <= 35_000) & (~fe.win_mask)
    return rx


def run(z: np.ndarray, est: str, chunk: int = 32768, rate=RATE, offset=OFFSET):
    got: list = []
    rx = make_rx(est, rate, offset, on_message=got.append)
    det = activity.ActivityDetector(rate, clock=lambda: 0.0).attach(rx)
    en, st = [], []
    rx.segment_listeners.append(lambda e, en_, m: (en.append(en_), st.append(det.state)))
    t0 = time.perf_counter()
    for i in range(0, len(z), chunk):
        rx.feed(z[i:i + chunk])
    rx.flush()
    dt = time.perf_counter() - t0
    return rx, got, np.array(en), np.array(st), dt


SCENARIOS = {
    "idle": {}, "lo_spike": dict(lo_spike_db=25), "cw_+60k": dict(tones=((60e3, 8),)),
    "adjacent_+25k": dict(adjacent=((25e3, 12e3, 12),)), "adjacent_-25k": dict(adjacent=((-25e3, 12e3, 12),)),
    "adjacent_both": dict(adjacent=((25e3, 12e3, 12), (-25e3, 12e3, 12))),
    "tilt_3dB/100k": dict(tilt_db_per_100k=3.0), "broadband_+6dB": dict(adjacent=((0, 400e3, 6),)),
}


def false_busy(seconds=4.0, seeds=(1, 2)):
    rows = []
    for bw in (200e3, 400e3, 1000e3):
        for name, kw in SCENARIOS.items():
            for est in ("wide", "local", "passband"):
                fb, idle, rel = [], [], []
                for sd in seeds:
                    z = rxfilter.filtered_noise(int(seconds * RATE), RATE, bw, lo_offset_hz=OFFSET, sigma=SIGMA, seed=sd, **kw)
                    rx, _, en, st, _ = run(z, est)
                    fb.append(float(en[24:].mean()))
                    idle.append(float((st[24:] == activity.IDLE).mean()))
                    rel.append(rx.m["floor_reliable"])
                rows.append({"bw_khz": bw / 1e3, "scenario": name, "estimator": est,
                             "false_busy_segments": round(float(np.mean(fb)), 4), "idle_share": round(float(np.mean(idle)), 4),
                             "reliable_at_end": bool(all(rel))})
    return rows


def burst_signal(bw, cnr_db, seed, texts=("HELLO FROM PLUTO",), kind="m17", **nk):
    tr = testsig.build(list(texts), rate=RATE, offset_hz=OFFSET, seed=seed, lead_s=0.4, gap_s=0.4, tail_s=0.4)
    noise = rxfilter.filtered_noise(len(tr.z), RATE, bw, lo_offset_hz=OFFSET, sigma=SIGMA, seed=seed + 100, **nk)
    ref_noise = 2 * SIGMA ** 2 * 12_500.0 / RATE                       # noise power in 12.5 kHz at the passband centre
    g = np.sqrt(ref_noise * 10 ** (cnr_db / 10) / tr.signal_power)
    return tr, (tr.z * g + noise).astype(np.complex64)


def detection(cnrs=(0, 3, 6, 10, 15), seeds=range(1, 5), bws=(200e3, 400e3, 1000e3)):
    rows = []
    for bw in bws:
        for cnr in cnrs:
            for est in ("wide", "local", "passband"):
                det_n = dec_n = n = 0
                cfo = []
                for sd in seeds:
                    tr, z = burst_signal(bw, cnr, sd)
                    rx, got, en, st, _ = run(z, est)
                    n += 1
                    seg_per_s = RATE / rx.fe.nfft
                    a, b = int(tr.starts[0] / RATE * seg_per_s), int(tr.ends[0] / RATE * seg_per_s)
                    det_n += int((st[a:b + 4] != activity.IDLE).any() and (en[a:b] .mean() > 0.3 or est == "wide"))
                    dec_n += int(any(m.text == tr.texts[0] for m in got))
                    if rx.m["cfo_estimate_hz"] is not None:
                        cfo.append(rx.m["cfo_estimate_hz"])
                rows.append({"bw_khz": bw / 1e3, "cnr_db": cnr, "estimator": est, "n": n, "burst_segments_energetic_ok": det_n,
                             "decoded": dec_n, "cfo_median_hz": round(float(np.median(cfo)), 1) if cfo else None})
    return rows


def interference_detection(cnrs=(3, 6, 10), seeds=range(1, 7), bw=400e3):
    """Missed activity with an adjacent channel in the reference: share of bursts the estimator calls busy at least
    half of the burst, original-local mask vs passband (the wide estimator is always busy here, so it is not shown)."""
    rows = []
    for name in ("adjacent_both", "cw_+60k"):
        for cnr in cnrs:
            for est in ("local", "passband"):
                hit = 0
                for sd in seeds:
                    tr, z = burst_signal(bw, cnr, sd, **SCENARIOS[name])
                    rx, got, en, st, _ = run(z, est)
                    a, b = int(tr.starts[0] / RATE * RATE / rx.fe.nfft), int(tr.ends[0] / RATE * RATE / rx.fe.nfft)
                    hit += int(en[a:b].mean() > 0.5)
                rows.append({"scenario": name, "cnr_db": cnr, "estimator": est, "bursts": len(list(seeds)), "detected": hit})
    return rows


def cost(seconds=6.0, bw=200e3):
    z = rxfilter.filtered_noise(int(seconds * RATE), RATE, bw, lo_offset_hz=OFFSET, sigma=SIGMA, seed=7)
    out = {}
    for est in ("wide", "passband"):
        ts = [run(z, est)[4] for _ in range(3)]
        out[est] = {"s_per_s_of_iq": round(min(ts) / seconds, 4)}
    return out


def gain_step(step_db=10.0, bw=200e3):
    """A gain step in the middle of idle noise: false busy / blind time, with and without notify_gain_change()."""
    res = {}
    for est in ("wide", "passband"):
        for notify in (False, True):
            a = rxfilter.filtered_noise(int(2 * RATE), RATE, bw, lo_offset_hz=OFFSET, sigma=SIGMA, seed=11)
            b = rxfilter.filtered_noise(int(2 * RATE), RATE, bw, lo_offset_hz=OFFSET, sigma=SIGMA * 10 ** (step_db / 20), seed=12)
            rx = make_rx(est)
            en = []
            rx.segment_listeners.append(lambda e, en_, m: en.append(en_))
            rx.feed(a)
            n0 = len(en)
            if notify:
                rx.notify_gain_change()
            rx.feed(b)
            seg_s = rx.fe.nfft / RATE
            tail = np.array(en[n0:])
            res[f"{est}{'+notify' if notify else ''}"] = {"busy_s_after_step": round(float(tail.sum() * seg_s), 3),
                                                          "busy_s_last_second": round(float(tail[-int(1 / seg_s):].sum() * seg_s), 3)}
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/noise_floor")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rep = {"label": "SYNTHETIC (receiver-filtered noise model, rxfilter.py); HOST timing; not a hardware result",
           "false_busy": false_busy(2.0 if a.quick else 4.0, (1,) if a.quick else (1, 2)),
           "detection": detection(seeds=range(1, 3) if a.quick else range(1, 5)),
           "interference_detection": interference_detection(), "cost": cost(3.0 if a.quick else 6.0),
           "gain_step": gain_step()}
    (out / "noise_floor_study.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: rep[k] for k in ("cost", "gain_step")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
