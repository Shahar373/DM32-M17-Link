# SPDX-License-Identifier: MIT
"""Fault-injection campaign: N deterministic DATA ONLY transfers (PROTOCOL SIMULATION, manual clock), each with one
fault from a fixed matrix, through the SDK's real pacer (m17link.pacing.StreamPacer), the firmware-faithful virtual
radio (m17link.peer_sim) and the SDK's real KISS parser and DataOnly receiver.

Every transfer ends in exactly one class:
  successful         the receiver delivered the exact bytes
  rejected           the sending radio refused the transmission (TX inhibit, refusal, busy channel)
  detected_corrupt   frames arrived but the receiver's integrity check (CRC-16 / framing) threw the datagram away
  undetected_corrupt the receiver delivered bytes that differ from what was sent (must be 0)
  timeout            nothing was delivered and nothing was flagged (LSF lost, stream cut by the watchdog, ...)
  cancelled          the host cancelled the transfer (CR-002); nothing must be delivered
and the radio counters are summed over the campaign: zero_fill (modem slot with an empty ring), queue overflows
(host frames dropped by a full ring, RX frames dropped by a full TNC queue), watchdog stops.

Run: python3 tools/benchmark/fault_campaign.py --n 1000 --seed 20261213
Replay one transfer: the report lists (index, fault, size); the same --seed reproduces it exactly.
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import random
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link.bearer import STREAM_MTU
from m17link.peer_sim import ChannelModel, ProtocolHarness

CLASSES = ("successful", "rejected", "detected_corrupt", "undetected_corrupt", "timeout", "cancelled")

# name: (channel overrides, send_paced overrides, radio action)
FAULTS = {
    "clean": ({}, {}, None),
    "loss 0.5%": ({"loss": 0.005}, {}, None),
    "burst loss 5 frames": ({"burst_start": 0.01, "burst_len": 5}, {}, None),
    "corrupt 1%": ({"corrupt": 0.01}, {}, None),
    "corrupt 10% (multi-bit)": ({"corrupt": 0.10}, {}, None),
    "duplicate 3%": ({"duplicate": 0.03}, {}, None),
    "reorder (jitter 60 ms)": ({"jitter_s": 0.060}, {}, None),
    "LSF lost 20%": ({"lose_lsf": 0.20}, {}, None),
    "Windows timer + 5 ms jitter": ({}, {"granularity_s": 0.015625, "jitter_s": 0.005}, None),
    "host stall 60 ms": ({}, {"stalls": {12: 0.060}}, None),
    "host stall 150 ms": ({}, {"stalls": {12: 0.150}}, None),
    "1 ms overshoot every sleep": ({}, {"overshoot_s": 0.001}, None),
    "cancel mid-transfer": ({}, {"cancel_at": 20}, None),
    "TX inhibit": ({}, {}, "inhibit"),
    "radio refuses TX": ({}, {}, "refuse"),
    "channel busy": ({}, {}, "busy"),
}


def run(n: int = 1000, seed: int = 20261213, step_s: float = 0.01) -> dict:
    rng = random.Random(seed)
    h = ProtocolHarness(seed=seed, channel=ChannelModel(), step_s=step_s)
    ch = h.medium.ch
    base = dict(ch.__dict__)
    counts = collections.Counter()
    per_fault: dict = {f: collections.Counter() for f in FAULTS}
    totals = collections.Counter()
    bad = []
    names = list(FAULTS)
    t0 = time.monotonic()
    sim0 = h.clock()
    for i in range(n):
        fault = names[i % len(names)]
        chan, send_kw, action = FAULTS[fault]
        size = rng.choice([rng.randint(1, 64), rng.randint(65, 600), rng.randint(601, STREAM_MTU)])
        if "cancel_at" in send_kw:
            size = max(size, 600)                   # long enough to still be on air at frame 20
        data = bytes(rng.randrange(256) for _ in range(size))
        ch.__dict__.update(base)
        ch.__dict__.update(chan)
        h.a.inhibit = action == "inhibit"
        h.a.refuse_tx = action == "refuse"
        if action == "busy":
            h.medium.occupy(30.0)
        a, b = h.a.c, h.b.c
        snap = (a.tx_refused, h.rx.stats.rx_rejected, a.zero_fill, a.dropped_host_frames, b.dropped_rx_frames,
                a.underruns)
        got, _m = h.send_paced(data, settle_s=0.3, **send_kw)
        refused = a.tx_refused - snap[0]
        rejected_rx = h.rx.stats.rx_rejected - snap[1]
        if got is not None and got != data:
            cls = "undetected_corrupt"
            bad.append({"index": i, "fault": fault, "size": size})
        elif got is not None:
            cls = "cancelled" if "cancel_at" in send_kw else "successful"
            if cls == "cancelled":                   # a cancelled transfer must never be delivered
                bad.append({"index": i, "fault": fault, "size": size, "why": "delivered after cancel"})
        elif "cancel_at" in send_kw:
            cls = "cancelled"
        elif refused:
            cls = "rejected"
        elif rejected_rx:
            cls = "detected_corrupt"
        else:
            cls = "timeout"
        counts[cls] += 1
        per_fault[fault][cls] += 1
        totals["zero_fill"] += a.zero_fill - snap[2]
        totals["queue_overflow_host_frames"] += a.dropped_host_frames - snap[3]
        totals["queue_overflow_rx_frames"] += b.dropped_rx_frames - snap[4]
        totals["watchdog_stops"] += a.underruns - snap[5]
        if action == "busy":
            h.medium.busy_until = 0.0
        # let the channel clear before the next transfer
        h.run(h.clock() + 0.5)
    h.a.inhibit = h.a.refuse_tx = False
    return {"n": n, "seed": seed, "classes": {c: counts[c] for c in CLASSES}, "radio": dict(totals),
            "per_fault": {f: {c: v[c] for c in CLASSES if v[c]} for f, v in per_fault.items()},
            "violations": bad, "simulated_s": round(h.clock() - sim0, 1), "real_s": round(time.monotonic() - t0, 1)}


def markdown(r: dict) -> str:
    md = [f"# Fault campaign: {r['n']} DATA ONLY transfers (seed {r['seed']})", "",
          ("PROTOCOL SIMULATION (manual clock), not a radio measurement. Generated by "
           "`tools/benchmark/fault_campaign.py`."), "",
          f"Simulated time {r['simulated_s']} s, real time {r['real_s']} s.", "",
          "| Class | Transfers |", "|---|---|"]
    md += [f"| {c} | {v} |" for c, v in r["classes"].items()]
    md += ["", "| Radio counter (summed) | Value |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in r["radio"].items()]
    md += ["", "## Per fault", "", "| Fault | " + " | ".join(CLASSES) + " |", "|---" * (len(CLASSES) + 1) + "|"]
    for f, v in r["per_fault"].items():
        md.append(f"| {f} | " + " | ".join(str(v.get(c, 0)) for c in CLASSES) + " |")
    md += ["", f"Violations (undetected corruption, delivery after cancel): {len(r['violations'])}"]
    md += [f"* {v}" for v in r["violations"]]
    return "\n".join(md) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261213)
    ap.add_argument("--out")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    r = run(a.n, a.seed)
    md = markdown(r)
    if a.out:
        pathlib.Path(a.out).write_text(md, encoding="utf-8")
    else:
        print(md)
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(r, indent=1), encoding="utf-8")
    return 1 if r["violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
