# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SYNTHETIC / HOST study of IR-S4-8: two voice calls separated by a gap, for every kind of gap a receiver meets.

Gap kinds: ``zero`` (digital zero: a driver that zero-fills a lost buffer, a noiseless simulation), ``noise`` (channel noise at
a given CNR, the real thing), ``disc`` (a zero gap with ``discontinuity()`` called inside it: the source reported a loss),
``restart`` (a noisy gap with a discontinuity: buffer restart / source reopen) and ``halfduplex`` (a blanked own
transmission followed by ``discontinuity("tx")``, as ``HalfDuplexController`` does).

For each, the same IQ goes to ``ModemReceiver`` twice: ``gate=off`` (the receiver before the IR-S4-8 fix: a rising reference is
always a level step) and ``gate=on`` (a window clearly above its own reference is a signal). Metrics: streams, frames per
stream, wrong frames (a trusted frame that differs from what was sent), ``floor_resets``, and the two LBT safety numbers:
``false_idle_s`` (seconds the detector said IDLE while a call was on the air, after its first 0.15 s) and
``busy_after_gap_s`` (seconds BUSY after the gap before the second call, i.e. the cost of being careful).
    python -m m17link_sdr.gap_study --out results/gap_study
"""
from __future__ import annotations

import argparse
import json
import pathlib

import numpy as np

from . import activity, channel, voice
from .modem_rx import ModemReceiver

RATES = (250_000.0, 1_000_000.0)
OFFSET = 50_000.0
FRAMES = 25


def _call(seed: int, rate: float, mode=3200):
    rng = np.random.default_rng(seed)
    codec = bytes(rng.integers(0, 256, 16 * FRAMES, dtype=np.uint8))
    z, _ = voice.stream_iq(codec, mode, rate=rate, offset_hz=OFFSET)
    return codec, z


def scenario(kind: str, gap_s: float, rate: float, cnr_db: float | None = 25.0, seed: int = 1):
    """-> (iq, calls[(codec, start_sample, end_sample)], discontinuity_sample or None)"""
    ca, za = _call(1, rate)
    cb, zb = _call(2, rate)
    lead = np.zeros(int(0.2 * rate), np.complex64)
    gap = np.zeros(int(gap_s * rate), np.complex64)
    parts = [lead, za, gap, zb, lead]
    z = np.concatenate(parts)
    a0, a1 = len(lead), len(lead) + len(za)
    b0, b1 = a1 + len(gap), a1 + len(gap) + len(zb)
    noisy = kind in ("noise", "restart", "halfduplex")
    if noisy:
        z = channel.apply(z, rate, channel.Impairments(cnr_db=cnr_db), seed=seed, signal_power=0.09)
    disc = None
    if kind in ("disc", "restart", "halfduplex"):
        disc = a1 + len(gap) // 2
    return z.astype(np.complex64), [(ca, a0, a1), (cb, b0, b1)], disc


def run(kind: str, gap_s: float, rate: float, *, gate: bool, cnr_db: float | None = 25.0, seed: int = 1) -> dict:
    z, calls, disc = scenario(kind, gap_s, rate, cnr_db, seed)
    old = ModemReceiver.SIGNAL_OVER_REF
    ModemReceiver.SIGNAL_OVER_REF = old if gate else float("inf")
    try:
        asm = voice.VoiceAssembler()
        rx = ModemReceiver(rate, OFFSET, label="SYNTHETIC", on_event=asm.event)
        sig = {"t": 0.0}
        det = activity.ActivityDetector(rate, clock=lambda: sig["t"]).attach(rx)
        timeline = []                                       # (signal time, busy)

        def seg(end, en, m):
            sig["t"] = end / rate
            timeline.append((end, det.busy(), det.state))
        rx.segment_listeners.append(seg)
        pos = 0
        for c in channel.chunks(z, "variable", seed=seed):          # the chunking the receiver tests use everywhere
            if disc is not None and pos <= disc < pos + len(c):
                rx.discontinuity("tx" if kind == "halfduplex" else "gap")
                asm.flush()
            rx.feed(c)
            pos += len(c)
        rx.flush()
        asm.flush()
        rx.close()
    finally:
        ModemReceiver.SIGNAL_OVER_REF = old
    sent = {c: voice.frame_payloads(c, 3200) for c, _, _ in calls}
    streams = asm.done
    got = []
    for (c, a, b) in calls:
        got.append(max([sum(1 for i, p in enumerate(sent[c]) if s.frames.get(i) == p) for s in streams] or [0]))
    # a trusted frame that matches NO sent frame at its index (in the stream's best-matching call) is a false accept
    wrong = 0
    for s in streams:
        wrong += min(sum(1 for i, p in enumerate(sent[c]) if i in s.frames and s.frames[i] != p) for c, _, _ in calls)
    false_idle = 0.0
    for c, a, b in calls:
        lo, hi = a + 0.15 * rate, b - 0.05 * rate
        seg_t = [(e, bz) for e, bz, _ in timeline if lo <= e <= hi]
        if len(seg_t) > 1:
            dt = (seg_t[-1][0] - seg_t[0][0]) / (len(seg_t) - 1) / rate
            false_idle += dt * sum(1 for _, bz in seg_t if not bz)
    a1, b0 = calls[0][2], calls[1][1]
    after = [(e, bz) for e, bz, _ in timeline if a1 + 0.3 * rate <= e <= b0]
    busy_gap = 0.0
    if len(after) > 1:
        dt = (after[-1][0] - after[0][0]) / (len(after) - 1) / rate
        busy_gap = dt * sum(1 for _, bz in after if bz)
    return {"kind": kind, "gap_s": gap_s, "rate": rate, "cnr_db": cnr_db if kind in ("noise", "restart", "halfduplex")
            else None, "gate": "on" if gate else "off", "streams": len(streams),
            "frames_ok": got, "frames_sent": FRAMES, "wrong_frames": wrong, "floor_resets": rx.m["floor_resets"],
            "false_idle_s": round(false_idle, 3), "busy_in_gap_s": round(busy_gap, 3), "label": "SYNTHETIC"}


def matrix(rates=RATES, quick=False) -> list[dict]:
    out = []
    gaps = (0.02, 0.1, 0.3, 0.6, 1.0, 2.0) if not quick else (0.1, 0.3, 0.6)
    for rate in rates:
        for gate in (False, True):
            for g in gaps:
                out.append(run("zero", g, rate, gate=gate))
            for cnr in ((25.0, 40.0, 60.0, 70.0) if not quick else (25.0, 60.0)):
                for g in (0.3, 0.6):
                    out.append(run("noise", g, rate, gate=gate, cnr_db=cnr))
            out.append(run("disc", 0.3, rate, gate=gate))
            out.append(run("restart", 0.3, rate, gate=gate))
            out.append(run("halfduplex", 0.4, rate, gate=gate))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="results/gap_study")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    rows = matrix(quick=a.quick)
    d = pathlib.Path(a.out)
    d.mkdir(parents=True, exist_ok=True)
    (d / "gap_study.json").write_text(json.dumps({"label": "SYNTHETIC", "rows": rows}, indent=1))
    for r in rows:
        print(f"{r['kind']:<10} gap {r['gap_s']:<4} {r['rate']/1e3:>5.0f}k cnr {str(r['cnr_db']):<5} gate {r['gate']:<3} "
              f"streams {r['streams']} ok {r['frames_ok']} wrong {r['wrong_frames']} resets {r['floor_resets']} "
              f"false_idle {r['false_idle_s']} busy_gap {r['busy_in_gap_s']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
