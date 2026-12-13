#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""CR-001: host stream pacing, before (relative sleep) and after (absolute deadlines + lead), against the
firmware-faithful two-peer model (m17link.peer_sim). PROTOCOL SIMULATION on a manual clock; the pacer code under
test is the SDK's own (m17link.pacing). Deterministic: every row is reproducible from its seeds.

    PYTHONPATH=host/sdk/python python3 tools/benchmark/pacing_sweep.py [--quick] [--seeds N] [--out FILE.md]
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link.peer_sim import ProtocolHarness  # noqa: E402

WIN = 0.015625
# name -> scheduler model (see ProtocolHarness.send_paced); stalls are drawn per seed below
SCENARIOS = {
    "ideal": {},
    "overshoot 1 ms/sleep": {"overshoot_s": 0.001},
    "jitter 0-10 ms": {"jitter_s": 0.010},
    "jitter 0-30 ms": {"jitter_s": 0.030},
    "Windows 15.6 ms timer": {"granularity_s": WIN},
    "Windows timer + 0-10 ms load": {"granularity_s": WIN, "jitter_s": 0.010},
    "serial latency 5 ms": {"_radio": {"serial_latency_s": 0.005}, "jitter_s": 0.005},
    "one 30 ms stall": {"_stall": 0.030},
    "one 50 ms stall": {"_stall": 0.050},
    "one 100 ms stall": {"_stall": 0.100},
}
PACERS = [("legacy", 0)] + [("sdk", n) for n in (0, 1, 2, 3, 4, 5)]


def run(sizes, seeds, scenarios=SCENARIOS, pacers=PACERS):
    rows = []
    for name, sc in scenarios.items():
        for pacer, lead in pacers:
            for size in sizes:
                acc = []
                for seed in range(1, seeds + 1):
                    kw = {k: v for k, v in sc.items() if not k.startswith("_")}
                    if "_stall" in sc:
                        n = -(-(size + 4) // 16)
                        kw["stalls"] = {random.Random(seed).randrange(1, max(2, n)): sc["_stall"]}
                    h = ProtocolHarness(seed=seed, **sc.get("_radio", {}))
                    data = bytes(random.Random(seed * 7 + size).randrange(256) for _ in range(size))
                    _, m = h.send_paced(data, pacer=pacer, lead=lead, **kw)
                    acc.append(m)
                ok = [m for m in acc if m["ok"]]
                rows.append({
                    "scenario": name, "pacer": "relative (before)" if pacer == "legacy" else f"absolute lead {lead}",
                    "size": size, "runs": len(acc), "ok": len(ok),
                    "zero_fill": sum(m["radio_zero_fill"] for m in acc),
                    "dropped": sum(m["radio_dropped"] for m in acc),
                    "watchdog": sum(m["radio_underruns"] for m in acc),
                    "ring_min": min((m["radio_ring_min"] for m in acc if m["radio_ring_min"] is not None),
                                    default=None),
                    "ring_max": max(m["radio_ring_max"] for m in acc),
                    "max_late_ms": round(1000 * max(m["max_lateness_s"] for m in acc), 1),
                    "drift_ms": round(1000 * max(m["final_drift_s"] for m in acc), 1),
                    "catchup": max(m["max_catchup"] for m in acc),
                    "done_s": round(statistics.mean(m["completion_s"] for m in acc), 3),
                    "goodput": round(statistics.mean(m["goodput_bps"] for m in ok), 1) if ok else 0.0,
                })
    return rows


def table(rows) -> str:
    cols = ["scenario", "pacer", "size", "ok", "zero_fill", "dropped", "watchdog", "ring_min", "ring_max",
            "max_late_ms", "drift_ms", "catchup", "done_s", "goodput"]
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        r = dict(r, ok=f"{r['ok']}/{r['runs']}")
        out.append("| " + " | ".join("—" if r[c] is None else str(r[c]) for c in cols) + " |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quick", action="store_true", help="3836 B only, 3 seeds")
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    sizes = [3836] if a.quick else [100, 1000, 3836]
    seeds = 3 if a.quick else a.seeds
    t0 = time.monotonic()
    rows = run(sizes, seeds)
    md = (f"Seeds 1..{seeds}; sizes {sizes}; wall time {time.monotonic() - t0:.1f} s. PROTOCOL SIMULATION.\n\n"
          "ok = byte-exact delivery; zero_fill/dropped/watchdog = radio model counters (firmware hs_underruns, "
          "dropped_host_frames, underruns); ring_min/max = true ring depth seen by the modelled modem; max_late/drift "
          "= host write lateness against the pacer's own schedule (relative pacer: against i x 40 ms); done_s = LSF "
          "write to end of the radio's transmission (simulated time); goodput = payload bits / done_s.\n\n" + table(rows))
    print(md)
    if a.out:
        a.out.write_text(md + "\n")
    if a.json:
        a.json.write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
