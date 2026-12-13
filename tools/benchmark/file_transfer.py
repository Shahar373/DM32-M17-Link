#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""File-transfer benchmark: M17 packet mode vs DATA ONLY stream, single datagram vs fragmented (m17link.apl).

SIMULATION MODEL, not a measurement of a radio. Each bearer airs a payload for exactly the time the M17 framing needs
(packet: preamble + LSF + EOT 120 ms + 25-byte frames; stream: preamble + LSF 80 ms + 16-byte frames after our 4-byte
length/CRC framing), loses whole datagrams with probability 1-(1-p)^frames for a per-frame loss p, and waits a
half-duplex turnaround before every change of direction. Time is scaled (default 200x) so the table runs in about a
minute; every figure is reported in simulated seconds. Radio key-up time, the real turnaround and real loss patterns
are hardware properties and must be measured on the DM32 (docs/architecture/FILE_TRANSFER.md, requests for Shahar).

    python3 tools/benchmark/file_transfer.py [--quick] [--out docs/development/FILE_TRANSFER_BENCHMARK.md]
"""
from __future__ import annotations

import argparse
import math
import pathlib
import random
import sys
import time
import tracemalloc

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host" / "sdk" / "python"))

from m17link import apl as A  # noqa: E402
from m17link import bearer as B  # noqa: E402


def packet_air(n: int) -> tuple[float, int]:
    frames = (1 + n + 2 + 24) // 25
    return 0.120 + frames * 0.040, frames


def stream_air(n: int) -> tuple[float, int]:
    frames = math.ceil((n + 4) / 16)
    return 0.080 + frames * 0.040, frames


class FrameBearer(B.SimBearer):
    """A SimBearer with exact M17 air time and per-frame loss. SIMULATION."""

    def __init__(self, name, air, mtu, p_frame, scale, seed, turnaround):
        super().__init__(name, B.SimChannel(seed=seed), mtu=mtu, time_scale=scale)
        self.air, self.p, self.turn = air, p_frame, turnaround
        self.air_total = 0.0

    def _transmit(self, t):
        air, frames = self.air(len(t.payload))
        self.air_total += air
        self._sleep(air + self.turn, t)
        if t._cancel.is_set():
            return
        t.bytes_sent = t.size
        peer = self.peer
        if peer is None or peer.state == B.LinkState.CLOSED:
            return
        if self.rng.random() < 1 - (1 - self.p) ** frames:
            self.lost += 1
            return
        peer._deliver(B.Datagram(self.name, t.dst.upper(), t.payload, B.Protocol.SIMULATION, time.time(),
                                 {"simulated": True}))


MODES = {
    # name: (air function, MTU, fragmented)
    "packet (1 datagram)": (packet_air, 822, False),
    "DATA ONLY stream (1 datagram)": (stream_air, B.STREAM_MTU, False),
    "packet + APL fragments": (packet_air, 822, True),
    "stream + APL fragments (1 KB)": (stream_air, 1024, True),
    "stream + APL fragments (3836 B)": (stream_air, B.STREAM_MTU, True),
}


def run(mode: str, size: int, p_frame: float, seed: int, scale: float, turnaround: float) -> dict:
    air, mtu, frag = MODES[mode]
    a = FrameBearer("N0AAA", air, mtu, p_frame, scale, seed, turnaround)
    b = FrameBearer("N0BBB", air, mtu, p_frame, scale, seed + 1, turnaround)
    a.peer, b.peer = b, a
    a.open(), b.open()
    data = bytes(random.Random(seed).randrange(256) for _ in range(size))
    tracemalloc.start()
    cpu0, t0 = time.process_time(), time.monotonic()
    out = {"mode": mode, "size": size, "loss": p_frame, "seed": seed}
    try:
        if not frag:
            if size > mtu:
                out.update(ok=None, note=f"over the {mtu} B datagram limit")
                return out
            t = a.submit("N0BBB", data)
            t.wait(600)
            got = b.receive(1.0 / scale + 0.05)
            ok = got is not None and got.payload == data
            sim_s = (time.monotonic() - t0) * scale
            out.update(ok=ok, sim_s=sim_s, retrans=0, air_s=a.air_total, overhead=a.air_total / max(1e-9,
                       air(size)[0]) - 1 if ok else None, note="no ACK: success is only known at the receiver")
        else:
            gap = (turnaround + 0.05) / scale
            ack_to = (max(air(mtu)[0], air(64)[0]) + 2 * turnaround + 1.0) / scale
            ea = A.Endpoint(a, "N0AAA", ack_timeout=ack_to, max_retries=6, seed=seed, tx_gap=gap, tick=0.002)
            eb = A.Endpoint(b, "N0BBB", seed=seed + 7, tx_gap=gap, tick=0.002)
            try:
                m = ea.send("N0BBB", data, kind=A.KIND_FILE, name="f.bin")
                m.wait(600)
                sim_s = (time.monotonic() - t0) * scale
                got = eb.receive(0.5)
                ok = m.state == A.MsgState.DELIVERED and got is not None and got.data == data
                out.update(ok=ok, sim_s=sim_s, retrans=ea.stats.fragments_resent, fragments=m.count,
                           air_s=a.air_total + b.air_total, state=m.state.value)
            finally:
                ea.close()
                eb.close()
    finally:
        out["cpu_s"] = time.process_time() - cpu0
        out["peak_kib"] = tracemalloc.get_traced_memory()[1] / 1024
        tracemalloc.stop()
        a.close()
        b.close()
    if out.get("ok"):
        out["goodput_bps"] = 8 * size / out["sim_s"]
    return out


def table(rows: list[dict]) -> str:
    lines = ["| mode | size B | frame loss | result | sim. time s | goodput bit/s | fragments | resent | air s (both) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        res = {True: "OK", False: "FAIL", None: "n/a"}[r.get("ok")]
        lines.append(f"| {r['mode']} | {r['size']} | {r['loss']:.0%} | {res}"
                     f"{' (' + r['note'] + ')' if r.get('ok') is None else ''} | "
                     f"{r.get('sim_s', 0):.1f} | {r.get('goodput_bps', 0):.0f} | {r.get('fragments', 1)} | "
                     f"{r.get('retrans', 0)} | {r.get('air_s', 0):.1f} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="fewer sizes, for CI")
    ap.add_argument("--scale", type=float, default=200.0)
    ap.add_argument("--turnaround", type=float, default=0.3, help="assumed TX/RX switch time per direction, s")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    sizes = [100, 3000] if a.quick else [100, 1000, 3836, 10_000, 50_000]
    losses = [0.0, 0.01] if a.quick else [0.0, 0.005, 0.02]
    rows = []
    for size in sizes:
        for p in losses:
            for mode in MODES:
                r = run(mode, size, p, a.seed, a.scale, a.turnaround)
                rows.append(r)
                print(f"{mode:34s} {size:6d} B loss {p:.1%}: {r.get('ok')} {r.get('sim_s', 0):7.1f} s "
                      f"{r.get('goodput_bps', 0):6.0f} bit/s cpu {r['cpu_s']:.2f} s peak {r['peak_kib']:.0f} KiB",
                      flush=True)
    md = (f"# File transfer benchmark (SIMULATION MODEL)\n\nGenerated by `python3 tools/benchmark/file_transfer.py"
          f"{' --quick' if a.quick else ''}` with seed {a.seed}, time scale {a.scale:g}x, assumed turnaround "
          f"{a.turnaround} s per direction. Not a radio measurement: see the tool's docstring.\n\n" + table(rows) +
          "\n\nCPU and memory are the host's (Python), per run: max CPU "
          f"{max(r['cpu_s'] for r in rows):.2f} s, max traced peak {max(r['peak_kib'] for r in rows):.0f} KiB.\n")
    if a.out:
        pathlib.Path(a.out).write_text(md, encoding="utf-8")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
