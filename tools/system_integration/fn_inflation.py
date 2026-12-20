#!/usr/bin/env python3
"""G-6 measurement: how often does ONE short dropout (a deep, brief fade) inflate a voice call through a corrupted frame number?
SYNTHETIC / HOST. Gateway M17Demodulator + SDR modem receiver on a 2.0 s call (50 frames, 3200 mode), 22 dB, random CFO.
usage: fn_inflation.py --tree TREE [--trials 40] > docs/system-integration/data/fn_inflation.json"""
import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", required=True)
    ap.add_argument("--trials", type=int, default=40)
    a = ap.parse_args()
    os.environ["SI_TREE"] = a.tree
    from m17link_si import world
    world.setup_paths(a.tree)
    import numpy as np
    from m17link_dv.e2e import SimDM32
    from m17link_dv.harness import fixture_pcm
    from m17link_sdr import channel
    from m17link_si.world import OFF, RATE
    from m17link_vgw.radio.modem import M17Demodulator, M17Modulator
    dm = SimDM32(3200)
    dm.key_up()
    dm.mic(fixture_pcm(2.0, 3))
    sent = b"".join(dm.key_down())
    n = len(sent) // 16
    pad = np.zeros(int(0.2 * RATE), np.complex64)
    base = np.concatenate([pad, M17Modulator(RATE, OFF).voice_iq("4X5DEF", "GW1TST", sent, 3200), pad])
    rnd = random.Random(5)
    cases = {"one 60 ms dropout": lambda: dict(dropouts=[(rnd.uniform(0.1, 1.9), 0.06)]),
             "one 120 ms dropout": lambda: dict(dropouts=[(rnd.uniform(0.1, 1.8), 0.12)]),
             "no dropout, 14 dB": lambda: dict(cnr_db=14.0),
             "no dropout, 22 dB": lambda: dict()}
    out = {"tree": a.tree, "call_frames": n, "trials_per_case": a.trials, "label": "SYNTHETIC", "cases": {}}
    for name, f in cases.items():
        spans = []
        for s in range(a.trials):
            kw = f()
            kw.setdefault("cnr_db", 22.0)
            z = channel.apply(base, RATE, channel.Impairments(cfo_hz=rnd.uniform(-3000, 3000), **kw), seed=s, signal_power=0.09)
            got = []
            dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True)
            for c in channel.chunks(z, "variable", seed=s):
                dem.feed(c)
            dem.flush()
            spans.append(len(got[0].voice_frames) // 16 if got else 0)
        infl = [x for x in spans if x > n + 10]
        out["cases"][name] = {"calls_inflated": len(infl), "fraction": round(len(infl) / a.trials, 3), "max_frames": max(spans),
                              "max_duration_s": round(max(spans) * 0.04, 1), "median_inflated_frames": sorted(infl)[len(infl) // 2] if infl else None,
                              "calls_not_delivered": spans.count(0)}
    json.dump(out, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
