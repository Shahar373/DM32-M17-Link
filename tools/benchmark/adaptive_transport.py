# SPDX-License-Identifier: MIT
"""Adaptive transport research (MODEL level, no radio): which bearer and which fragment size deliver a file fastest
for a given channel, and where the crossover points are.

Three tools, from cheapest to most faithful:
  expected_time()  closed form for independent frame loss (fast enough to run inside a policy)
  simulate()       Monte Carlo of APL's own round structure (every pending fragment, ACK request on the last one,
                   query after ack_timeout), for independent or Gilbert-Elliott burst loss, corruption and ACK delay
  validate()       the same cases through the real threaded APL stack (tools/benchmark/file_transfer.py, time-scaled)

Assumptions (stated so no number is quoted without them):
  * air time: DATA ONLY stream = 80 ms lead-in + 40 ms per 16-byte frame of (u16 length + data + CRC-16), padded;
    M17 packet = 120 ms (preamble, LSF, EOT) + 40 ms per 25-byte frame (m17link.bearer.packet_air_time)
  * a fragment is lost if any of its frames, or its LSF, is lost. Corrupted frames are caught by the transfer's
    CRC-16 (stream) or the packet CRC, so to the sender they are lost too; the undetected remainder is caught by APL's
    CRC-32 over the whole message (that path is exercised by tools/benchmark/fault_campaign.py, not here)
  * one turnaround (key-up, RX->TX switch, listen-before-talk) before every transmission, both directions
  * the receiver answers after ack_delay (0 for automatic acknowledgements; seconds when the operator confirms)
  * ack_timeout defaults to the APL rule used by the benchmark: longest fragment + 2 turnarounds + 1 s
  * Gilbert-Elliott: two states per frame time, loss probability loss_good / loss_bad, mean burst 1/p_bg frames
Nothing here is a radio measurement.

Run: python3 tools/benchmark/adaptive_transport.py --out docs/development/ADAPTIVE_TRANSPORT_DATA.md
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import random
import statistics
import sys
import time
from dataclasses import dataclass

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link.bearer import STREAM_MTU, K  # noqa: E402

from m17link.transport_model import (  # noqa: E402,F401
    ACK_BYTES, FRAME_S, PACKET_MTUS, QUERY_BYTES, STREAM_MTUS, LossEstimator, air, choose as _choose,
    expected_time as _expected_time, fragment_sizes, frames, max_mtu)


def expected_time(size, bearer, mtu, p, turnaround=0.15, ack_delay=0.0, ack_timeout=None):
    return _expected_time(size, bearer, mtu, p, turnaround, ack_delay, ack_timeout)


def choose(size, frame_loss, turnaround=0.15, ack_delay=0.0, bearers=("stream", "packet")):
    return _choose(size, frame_loss, turnaround, ack_delay, bearers)

# ---- channel ------------------------------------------------------------------------------------------------------
@dataclass
class Channel:
    """Per-frame loss. Independent when p_gb == 0; otherwise Gilbert-Elliott."""
    loss: float = 0.0              # independent loss, or loss in the good state
    corrupt: float = 0.0           # detected corruption (adds to loss: the CRC throws the fragment away)
    p_gb: float = 0.0              # good -> bad per frame
    p_bg: float = 1.0              # bad -> good per frame (mean burst 1/p_bg frames)
    loss_bad: float = 1.0

    @property
    def mean_loss(self) -> float:
        """Long-run frame loss probability (corruption included)."""
        if self.p_gb <= 0:
            return 1 - (1 - self.loss) * (1 - self.corrupt)
        pi_bad = self.p_gb / (self.p_gb + self.p_bg)
        lost = (1 - pi_bad) * self.loss + pi_bad * self.loss_bad
        return 1 - (1 - lost) * (1 - self.corrupt)

    def label(self) -> str:
        if self.p_gb <= 0:
            return f"iid {self.mean_loss:.2%}"
        return f"GE mean {self.mean_loss:.2%}, burst {1 / self.p_bg:.0f} frames"


class _FrameLoss:
    def __init__(self, ch: Channel, rng: random.Random):
        self.ch, self.rng, self.bad = ch, rng, False

    def fragment_ok(self, nframes: int) -> bool:
        """nframes consecutive frames (the LSF included) all arrive."""
        ch, r = self.ch, self.rng
        ok = True
        for _ in range(nframes):
            if ch.p_gb > 0:
                self.bad = (r.random() >= ch.p_bg) if self.bad else (r.random() < ch.p_gb)
            p = ch.loss_bad if self.bad else ch.loss
            if r.random() < p or r.random() < ch.corrupt:
                ok = False
        return ok

    def idle(self, seconds: float) -> None:
        """Let the burst state evolve over a gap with no frames."""
        if self.ch.p_gb > 0:
            for _ in range(min(500, int(seconds / FRAME_S))):
                self.bad = (self.rng.random() >= self.ch.p_bg) if self.bad else (self.rng.random() < self.ch.p_gb)


# ---- Monte Carlo of APL's round structure ---------------------------------------------------------------------------
def simulate(size: int, bearer: str, mtu: int, ch: Channel, turnaround: float = 0.15, ack_delay: float = 0.0,
             ack_timeout: float | None = None, max_retries: int = 6, seed: int = 1) -> dict:
    """One confirmed message. Returns simulated seconds, success and transmission counts."""
    rng = random.Random(seed)
    fl = _FrameLoss(ch, rng)
    sizes = fragment_sizes(size, bearer, mtu)
    n = len(sizes)
    if ack_timeout is None:
        ack_timeout = max(air(bearer, s) for s in sizes) + 2 * turnaround + 1.0
    have = [False] * n
    pending = list(range(n))
    t = 0.0
    sent = resent = timeouts = 0
    seen = set()
    retries = 0
    while True:
        last_ok = False
        for i in pending:
            t += turnaround + air(bearer, sizes[i])
            ok = fl.fragment_ok(frames(bearer, sizes[i]) + 1)
            sent += 1
            resent += i in seen
            seen.add(i)
            if ok:
                have[i] = True
            last_ok = ok
        # The last fragment carried the ACK request. Lost: the sender waits ack_timeout, then queries.
        asked = last_ok
        while True:
            if asked:
                fl.idle(ack_delay)
                t += ack_delay + turnaround + air(bearer, ACK_BYTES)
                if fl.fragment_ok(frames(bearer, ACK_BYTES) + 1):
                    break
            t += ack_timeout
            timeouts += 1
            retries += 1
            if retries > max_retries:
                return {"ok": False, "sim_s": t, "sent": sent, "resent": resent, "timeouts": timeouts, "fragments": n}
            t += turnaround + air(bearer, QUERY_BYTES)
            asked = fl.fragment_ok(frames(bearer, QUERY_BYTES) + 1)
        pending = [i for i in range(n) if not have[i]]
        if not pending:
            return {"ok": True, "sim_s": t, "sent": sent, "resent": resent, "timeouts": timeouts, "fragments": n}


def monte_carlo(size, bearer, mtu, ch, turnaround=0.15, ack_delay=0.0, runs=200, seed=1, **kw) -> dict:
    res = [simulate(size, bearer, mtu, ch, turnaround, ack_delay, seed=seed * 7919 + k, **kw) for k in range(runs)]
    ok = [r for r in res if r["ok"]]
    times = sorted(r["sim_s"] for r in ok)
    return {"runs": runs, "success": len(ok) / runs,
            "mean_s": statistics.fmean(times) if times else math.inf,
            "p90_s": times[int(0.9 * (len(times) - 1))] if times else math.inf,
            "goodput_bps": 8 * size / statistics.fmean(times) if times else 0.0,
            "resent_per_msg": statistics.fmean(r["resent"] for r in res)}


# ---- sweeps ---------------------------------------------------------------------------------------------------------
LOSSES = (0.0, 1e-4, 3e-4, 1e-3, 2e-3, 5e-3, 1e-2, 2e-2, 5e-2)
TURNAROUNDS = (0.05, 0.15, 0.3, 0.6, 1.0, 1.5, 2.0)


def candidates():
    for b in ("stream", "packet"):
        for m in (STREAM_MTUS if b == "stream" else PACKET_MTUS):
            yield b, m


def sweep_iid(size: int, turnaround: float, ack_delay: float) -> list[dict]:
    rows = []
    for p in LOSSES:
        best = choose(size, p, turnaround, ack_delay)
        fixed = {f"{b} {m}": expected_time(size, b, m, p, turnaround, ack_delay) for b, m in
                 (("stream", STREAM_MTU), ("stream", 1024), ("packet", K.BASIC_MAX))}
        rows.append({"size": size, "turnaround": turnaround, "ack_delay": ack_delay, "loss": p, **best,
                     "fixed": fixed})
    return rows


def crossover(size: int, turnaround: float, ack_delay: float, lo=1e-5, hi=0.1) -> dict:
    """Frame loss at which the best packet configuration starts to beat the best stream one, by bisection on
    log(p). None if one bearer wins over the whole range."""
    def margin(p):
        s = choose(size, p, turnaround, ack_delay, ("stream",))["expected_s"]
        k = choose(size, p, turnaround, ack_delay, ("packet",))["expected_s"]
        return s - k                      # > 0: packet faster

    a, b = math.log(lo), math.log(hi)
    ma, mb = margin(lo), margin(hi)
    if (ma > 0) == (mb > 0):
        return {"crossover_loss": None, "winner": "packet" if ma > 0 else "stream", "margin_at_lo_s": ma}
    for _ in range(40):
        m = (a + b) / 2
        if (margin(math.exp(m)) > 0) == (ma > 0):
            a = m
        else:
            b = m
    return {"crossover_loss": math.exp((a + b) / 2), "below": "packet" if ma > 0 else "stream",
            "above": "stream" if ma > 0 else "packet"}


def overhead_crossover(size: int, loss: float, ack_delay: float = 0.0, lo: float = 0.0, hi: float = 5.0) -> float | None:
    """Per-transmission overhead (turnaround, key-up, completion wait) above which the best stream configuration
    beats the best packet configuration at this loss. None if packet still wins at `hi` seconds."""
    def margin(ta):
        return (choose(size, loss, ta, ack_delay, ("stream",))["expected_s"]
                - choose(size, loss, ta, ack_delay, ("packet",))["expected_s"])      # > 0: packet faster
    if margin(hi) > 0:
        return None
    if margin(lo) <= 0:
        return lo
    for _ in range(30):
        m = (lo + hi) / 2
        if margin(m) > 0:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def best_mtu_crossovers(size: int, bearer: str, turnaround: float, ack_delay: float) -> list[tuple[float, int]]:
    """(loss, best MTU) at each change of the best fragment MTU for one bearer, scanning loss on a log grid."""
    out, last = [], None
    for k in range(0, 61):
        p = 10 ** (-5 + 4 * k / 60)
        m = choose(size, p, turnaround, ack_delay, (bearer,))["mtu"]
        if m != last:
            out.append((p, m))
            last = m
    return out


def validate(points, scale: float = 200.0, seeds=(1, 2, 3)) -> list[dict]:
    """Model vs the real APL stack on the time-scaled frame bearer (tools/benchmark/file_transfer.py)."""
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import file_transfer as FT
    rows = []
    for size, bearer, mtu, p in points:
        mode = {("stream", STREAM_MTU): "stream + APL fragments (3836 B)", ("stream", 1024):
                "stream + APL fragments (1 KB)", ("packet", K.BASIC_MAX): "packet + APL fragments"}[(bearer, mtu)]
        sims, real0 = [], time.monotonic()
        for s in seeds:
            r = FT.run(mode, size, p, s, scale, 0.15)
            if r.get("ok"):
                sims.append(r["sim_s"])
        real = time.monotonic() - real0
        # The benchmark adds a 0.05 s guard to the turnaround and its 2 ms scheduler tick is 0.4 simulated s at
        # scale 200: give the model the same turnaround so the comparison is like for like
        mc = monte_carlo(size, bearer, mtu, Channel(loss=p), turnaround=0.15 + 0.05 + 0.002 * scale, runs=300)
        an = expected_time(size, bearer, mtu, p, turnaround=0.15 + 0.05 + 0.002 * scale)
        rows.append({"size": size, "bearer": bearer, "mtu": mtu, "loss": p, "stack_runs": len(seeds),
                     "stack_ok": len(sims), "stack_mean_s": statistics.fmean(sims) if sims else None,
                     "mc_mean_s": mc["mean_s"], "analytic_s": an, "real_s": real})
    return rows


# ---- report ---------------------------------------------------------------------------------------------------------
def report(sizes=(4096, 25600, 102400), runs=200) -> tuple[str, dict]:
    t0 = time.monotonic()
    data: dict = {"iid": [], "crossover": [], "mtu_steps": [], "burst": [], "ack_delay": [], "mc_vs_analytic": []}
    md = ["# Adaptive transport: generated data", "",
          "Generated by `tools/benchmark/adaptive_transport.py`. MODEL level: no radio, no RF. Loss is per 40 ms "
          "frame. Times are simulated seconds.", ""]

    md += ["## Packet vs stream crossover (independent loss, automatic ACK)", "",
           "| File | Turnaround s | Below the crossover | Crossover frame loss | Above |", "|---|---|---|---|---|"]
    for size in sizes:
        for ta in TURNAROUNDS:
            c = crossover(size, ta, 0.0)
            data["crossover"].append({"size": size, "turnaround": ta, **c})
            if c["crossover_loss"] is None:
                md.append(f"| {size // 1024} KB | {ta} | {c['winner']} everywhere (1e-5..10 %) | none | - |")
            else:
                md.append(f"| {size // 1024} KB | {ta} | {c['below']} | {c['crossover_loss']:.3%} | {c['above']} |")

    md += ["", "## Per-transmission overhead above which DATA ONLY stream beats M17 packets", "",
           "Overhead = everything between two transmissions that is not air time: key-up, RX->TX switch, "
           "listen-before-talk, the host's completion wait. It is the number to measure on the radio.", "",
           "| File | " + " | ".join(f"loss {p:.2%}" for p in (0.0, 1e-3, 3e-3, 1e-2)) + " |", "|---|---|---|---|---|"]
    for size in sizes:
        cells = []
        for p in (0.0, 1e-3, 3e-3, 1e-2):
            x = overhead_crossover(size, p)
            data.setdefault("overhead_crossover", []).append({"size": size, "loss": p, "overhead_s": x})
            cells.append("packet up to 5 s" if x is None else f"{x:.2f} s")
        md.append(f"| {size // 1024} KB | " + " | ".join(cells) + " |")

    md += ["", "## Best fragment MTU as frame loss grows (turnaround 0.15 s)", "",
           "| File | Bearer | Loss where the best MTU changes -> new best MTU |", "|---|---|---|"]
    for size in sizes:
        for b in ("stream", "packet"):
            steps = best_mtu_crossovers(size, b, 0.15, 0.0)
            data["mtu_steps"].append({"size": size, "bearer": b, "steps": steps})
            md.append(f"| {size // 1024} KB | {b} | " + ", ".join(f"{p:.3%} -> {m}" for p, m in steps) + " |")

    md += ["", "## Expected time and the policy's choice (100 KB, turnaround 0.15 s)", "",
           "| Frame loss | stream 3836 s | stream 1024 s | packet 822 s | policy | policy s |", "|---|---|---|---|---|---|"]
    for r in sweep_iid(102400, 0.15, 0.0):
        data["iid"].append(r)
        f = r["fixed"]
        fmt = lambda v: "inf" if not math.isfinite(v) else f"{v:.0f}"  # noqa: E731
        md.append(f"| {r['loss']:.2%} | {fmt(f['stream 3836'])} | {fmt(f['stream 1024'])} | "
                  f"{fmt(f['packet 822'])} | {r['bearer']} {r['mtu']} | {fmt(r['expected_s'])} |")

    md += ["", "## Monte Carlo vs closed form (independent loss, 25 KB, turnaround 0.15 s)", "",
           "| Bearer MTU | Loss | Monte Carlo mean s | Closed form s | Difference | MC success |", "|---|---|---|---|---|---|"]
    for b, m in (("stream", STREAM_MTU), ("stream", 1024), ("packet", K.BASIC_MAX)):
        for p in (0.0, 1e-3, 5e-3, 2e-2):
            mc = monte_carlo(25600, b, m, Channel(loss=p), runs=runs, max_retries=50)
            an = expected_time(25600, b, m, p)
            data["mc_vs_analytic"].append({"bearer": b, "mtu": m, "loss": p, "mc": mc, "analytic": an})
            if mc["success"] < 1:
                md.append(f"| {b} {m} | {p:.1%} | {mc['success']:.0%} delivered within 50 retries | {an:.0f} | - | "
                          f"{mc['success']:.0%} |")
                continue
            d = (mc["mean_s"] - an) / an
            md.append(f"| {b} {m} | {p:.1%} | {mc['mean_s']:.1f} | {an:.1f} | {d:+.1%} | {mc['success']:.0%} |")

    md += ["", "## Burst loss (Gilbert-Elliott) at the same mean loss, 25 KB, Monte Carlo", "",
           "Mean loss 1 %: independent, and bursts of 5 and 25 frames (loss 50 % in the bad state).", "",
           "| Channel | stream 3836 | stream 1024 | stream 512 | packet 822 | packet 256 |", "|---|---|---|---|---|---|"]
    chans = [Channel(loss=0.01)]
    for burst in (5, 25):
        p_bg = 1 / burst
        # mean loss 1 % with loss_bad 0.5 and a clean good state: pi_bad = 0.02
        p_gb = 0.02 * p_bg / 0.98
        chans.append(Channel(loss=0.0, p_gb=p_gb, p_bg=p_bg, loss_bad=0.5))
    for ch in chans:
        cells = []
        for b, m in (("stream", STREAM_MTU), ("stream", 1024), ("stream", 512), ("packet", K.BASIC_MAX),
                     ("packet", 256)):
            mc = monte_carlo(25600, b, m, ch, runs=runs // 2, max_retries=20)
            data["burst"].append({"channel": ch.label(), "bearer": b, "mtu": m, **mc})
            cells.append(f"{mc['mean_s']:.0f} s ({mc['success']:.0%})" if mc["success"] else "fails")
        md.append(f"| {ch.label()} | " + " | ".join(cells) + " |")

    md += ["", "## ACK delay (operator confirms acknowledgements by hand), 25 KB, loss 0.3 %, turnaround 0.15 s", "",
           "| ACK delay s | Best | Expected s | stream 3836 s | packet 822 s |", "|---|---|---|---|---|"]
    for d in (0.0, 2.0, 5.0, 15.0):
        best = choose(25600, 0.003, 0.15, d)
        s = expected_time(25600, "stream", STREAM_MTU, 0.003, 0.15, d, ack_timeout=d + 12)
        k = expected_time(25600, "packet", K.BASIC_MAX, 0.003, 0.15, d, ack_timeout=d + 12)
        data["ack_delay"].append({"ack_delay": d, **best, "stream": s, "packet": k})
        md.append(f"| {d} | {best['bearer']} {best['mtu']} | {best['expected_s']:.0f} | {s:.0f} | {k:.0f} |")
    md += ["", f"Generated in {time.monotonic() - t0:.1f} s of real time."]
    return "\n".join(md) + "\n", data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", help="write the Markdown report here")
    ap.add_argument("--json", help="write the raw data here")
    ap.add_argument("--runs", type=int, default=200)
    ap.add_argument("--validate", action="store_true", help="also run the real APL stack (slower)")
    a = ap.parse_args(argv)
    md, data = report(runs=a.runs)
    if a.validate:
        rows = validate([(25600, "stream", STREAM_MTU, 0.0), (25600, "stream", STREAM_MTU, 0.001),
                         (25600, "stream", 1024, 0.003), (25600, "packet", K.BASIC_MAX, 0.0),
                         (25600, "packet", K.BASIC_MAX, 0.003)])
        data["validation"] = rows
        md += "\n## Model vs the real APL stack (time-scaled frame bearer, 3 seeds each)\n\n"
        md += ("| Case | Stack delivered | Stack mean s | Monte Carlo s | Closed form s | Real s |\n"
               "|---|---|---|---|---|---|\n")
        for r in rows:
            sm = f"{r['stack_mean_s']:.0f}" if r["stack_mean_s"] else "-"
            md += (f"| {r['size'] // 1024} KB {r['bearer']} {r['mtu']}, loss {r['loss']:.1%} | {r['stack_ok']}/"
                   f"{r['stack_runs']} | {sm} | {r['mc_mean_s']:.0f} | {r['analytic_s']:.0f} | {r['real_s']:.1f} |\n")
    if a.out:
        pathlib.Path(a.out).write_text(md, encoding="utf-8")
    else:
        print(md)
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
