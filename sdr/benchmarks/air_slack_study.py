#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""How many frame slots of timing slack does a *legitimate* call need? (SYNTHETIC, HOST.)

``VoiceAssembler`` bounds the frame-number span by ``elapsed signal time / 40 ms + AIR_SLACK``. This script disables the bound
(AIR_SLACK = 10000), feeds a clean call through ``ModemSession`` with different block sizes at 250 kS/s and 1 MS/s, and prints the
slack each trusted frame would have needed (span minus whole frame periods elapsed since the first frame) as [min, max] over seeds.
Round 7 result: 2 for every fixed block size, up to 7 with the "variable" chunker (largest block 0.262 s, sliced at 0.25 s).
usage: PYTHONPATH=sdr:host/sdk/python python sdr/benchmarks/air_slack_study.py"""
import sys, json, numpy as np
sys.path.insert(0, "sdr")
from m17link_sdr import channel, modem, voice
voice.AIR_SLACK = 10_000
need=[]
orig = voice.VoiceAssembler._place
def spy(s, fn, trusted, now=None):
    if trusted and s.first_fn is not None and s.t_first is not None and now is not None:
        need.append(((fn - s.first_fn) & 0x7FFF) + 1 - int(max(now - s.t_first, 0.0)/voice.FRAME_S))
    return orig(s, fn, trusted, now)
voice.VoiceAssembler._place = staticmethod(spy)
out={}
for RATE in (250_000.0, 1_000_000.0):
    OFF = 50_000.0
    codec = bytes((i*7+3) & 255 for i in range(50*16))
    z, n = voice.stream_iq(codec, 3200, src="4X1ABC", dst="GW1TST", rate=RATE, offset_hz=OFF)
    pad = np.zeros(int(.3*RATE), np.complex64)
    def go(chunker, seed):
        need.clear()
        y = channel.apply(np.concatenate([pad, z, pad]), RATE, channel.Impairments(cnr_db=25.0), seed=seed, signal_power=0.09)
        s = modem.ModemSession(RATE, OFF, lambda e: None, label="SYNTHETIC")
        for c in chunker(y): s.feed(c)
        s.close(); return max(need) if need else 0
    for name, ch in [("fixed0.25", lambda y: (y[i:i+int(.25*RATE)] for i in range(0, len(y), int(.25*RATE)))),
                     ("fixed0.5(sliced)", lambda y: (y[i:i+int(.5*RATE)] for i in range(0, len(y), int(.5*RATE)))),
                     ("fixed0.02", lambda y: (y[i:i+int(.02*RATE)] for i in range(0, len(y), int(.02*RATE)))),
                     ("variable", None)]:
        vals=[]
        for sd in range(1, 9 if RATE==250_000.0 else 3):
            c = ch if ch else (lambda y, sd=sd: channel.chunks(y, "variable", seed=sd))
            vals.append(go(c, sd))
        out[f"{int(RATE/1000)}k/{name}"] = [min(vals), max(vals)]
print(json.dumps(out, indent=0))
