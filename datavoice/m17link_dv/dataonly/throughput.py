# SPDX-License-Identifier: MIT
"""Effective throughput of the bounded C application layer over a simulated half-duplex M17 link. SIMULATION only.

The sender and receiver are the real `m17l_aplmin` C code (via `cnode`), driven by a virtual clock. Air time follows
the frame structure (`m17link.transport_model.air`): packet = 120 ms + 40 ms per 25-byte frame, DATA ONLY stream =
80 ms + 40 ms per 16-byte frame. Independent frame loss p: a transmission is lost if any of its frames or its
header is lost. One turnaround before every transmission by either side. The sender asks for an answer on the last
fragment of each round, waits `ack_timeout` and then sends a QUERY. The numbers are a model, not a radio measurement,
and the loss process (independent frames) is optimistic about real bursty channels.
"""
from __future__ import annotations

import random
import statistics

from m17link import transport_model as TM

from .. import cnode

ACK_BYTES = 6
Q_BYTES = 4


def run_once(size: int, bearer: str, mtu: int, p: float, seed: int, turnaround: float = 0.15,
             max_rounds: int = 40) -> dict:
    rnd = random.Random(seed)
    data = rnd.randbytes(size)
    frag_payload = mtu - 8
    count_est = max(1, -(-(size + 10) // frag_payload))
    L = dict(max_msg=max(1024, -(-size // 256) * 256), max_frags=max(64, -(-count_est // 8) * 8))
    tx, rx = cnode.CTx(**L), cnode.CRx(**L)
    n = tx.begin(1, 2, data, frag_payload)
    t, wire, tx_count, delivered_msg = 0.0, 0, 0, None

    def lost(nbytes: int) -> bool:
        k = TM.frames(bearer, nbytes) + 1
        return rnd.random() > (1 - p) ** k

    def air(nbytes: int) -> float:
        nonlocal wire, tx_count
        wire += nbytes
        tx_count += 1
        return turnaround + TM.air(bearer, nbytes)

    first = True
    for _ in range(max_rounds):
        miss = tx.missing()
        ack_for_last = None
        for i, idx in enumerate(miss):
            pk = tx.fragment(idx, cnode.ACK_MODE | (cnode.ACK_REQ if i == len(miss) - 1 else 0))
            t += air(len(pk))
            if not lost(len(pk)):
                r, ack, msg = rx.packet(7, int(t * 1000), pk)
                if msg is not None:
                    delivered_msg = msg
                if ack:
                    ack_for_last = ack
        if ack_for_last is None:                       # last fragment (or its answer) lost: timeout, then QUERY
            t += max(TM.air(bearer, p_) for p_ in (frag_payload + 8,)) + 2 * turnaround + 1.0
            q = tx.query_packet()
            t += air(len(q))
            if lost(len(q)):
                continue
            _, ack_for_last, _ = rx.packet(7, int(t * 1000), q)
        if ack_for_last:
            t += air(len(ack_for_last))                # the receiver's answer
            if lost(len(ack_for_last)):
                t += 1.0                               # sender waits, then asks again next round
                continue
            tx.on_ack(ack_for_last)
            if tx.done:
                break
    ok = tx.done and delivered_msg == data
    return {"ok": ok, "seconds": t, "wire_bytes": wire, "transmissions": tx_count, "fragments": n}


def measure(size: int, bearer: str, mtu: int, p: float, runs: int = 60, turnaround: float = 0.15) -> dict:
    rs = [run_once(size, bearer, mtu, p, 1000 + i, turnaround) for i in range(runs)]
    good = [r for r in rs if r["ok"]]
    secs = sorted(r["seconds"] for r in good) or [float("nan")]
    mean = statistics.fmean(secs)
    return {"bytes": size, "bearer": bearer, "mtu": mtu, "frame_loss": p, "runs": runs,
            "delivered_pct": round(100 * len(good) / runs, 1), "mean_s": round(mean, 2),
            "p95_s": round(secs[min(len(secs) - 1, int(0.95 * len(secs)))], 2),
            "goodput_bps": round(8 * size / mean) if good else 0,
            "model_expected_s": round(TM.expected_time(size, bearer, mtu, p, turnaround), 2),
            "wire_overhead_pct": round(100 * (statistics.fmean(r["wire_bytes"] for r in good) / size - 1), 1) if good else None,
            "label": "SIMULATION"}


SIZES = (20, 100, 400, 800, 1000, 3000)


def campaign(losses=(0.0, 0.02, 0.05), sizes=SIZES, runs: int = 40) -> list[dict]:
    rows = []
    for p in losses:
        for n in sizes:
            for b, mtu in (("packet", 822 if n > 400 else 512), ("packet", 256), ("stream", 3836 if n > 1000 else 512),
                           ("stream", 256)):
                if mtu - 8 < 10 + 8:
                    continue
                rows.append(measure(n, b, mtu, p, runs))
    return rows
