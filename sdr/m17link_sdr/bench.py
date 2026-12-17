# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Receiver performance on THIS machine (SYNTHETIC IQ). A result is labelled with the machine it ran on; a
number from a development PC or an ARM64 CI runner is never a Raspberry Pi 5 number.

Two modes:
  throughput  blocks as fast as possible: samples/s, real-time factor, CPU utilisation, peak RSS, per-block latency
              (mean, p95, p99)
  realtime    a producer thread delivers blocks at the real sample rate into a bounded queue (as a USB SDR would);
              the consumer runs the receiver. Reports the queue's maximum depth (backlog), blocks dropped because the
              queue was full (dropped samples), and the latency from a block's arrival to the end of its processing
"""
from __future__ import annotations

import os
import platform
import queue
import resource
import sys
import threading
import time

import numpy as np

from . import channel, testsig


def machine() -> dict:
    d = {"platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(),
         "numpy": np.__version__, "cpus": os.cpu_count()}
    try:
        with open("/proc/device-tree/model", "rb") as f:
            d["board"] = f.read().rstrip(b"\x00").decode(errors="replace")
    except OSError:
        d["board"] = None
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.lower().startswith(("model name", "cpu model")):
                    d["cpu"] = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    d["is_raspberry_pi"] = bool(d.get("board") and "raspberry pi" in d["board"].lower())
    d["label"] = "PI (this run)" if d["is_raspberry_pi"] else f"HOST {d['machine']} (not a Raspberry Pi)"
    return d


def peak_rss_mb() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(r / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)


def current_rss_mb() -> float | None:
    """Resident set size now (Linux /proc), unlike peak_rss_mb which never goes down."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 2 ** 20, 1)
    except Exception:  # noqa: BLE001
        return None


def signal(rate: float, offset: float, seconds: float, seed: int = 1, cnr_db: float = 15.0) -> np.ndarray:
    """Seconds of continuous IQ with an M17 SMS about every 1.2 s (about 30 % duty) in noise."""
    texts = [testsig.CORPUS[k] for k in ("he_short", "en_short", "mixed", "numbers")]
    tr = testsig.build(texts, rate=rate, offset_hz=offset, gap_s=0.6, seed=seed)
    z = channel.apply(tr.z, rate, channel.Impairments(cnr_db=cnr_db), seed=seed, signal_power=tr.signal_power)
    reps = int(np.ceil(seconds * rate / len(z)))
    return np.tile(z, reps)[: int(seconds * rate)], len(texts) * reps * len(tr.z) / len(tr.z)


def make_rx(kind: str, rate: float, offset: float):
    if kind == "baseline":
        from .decoder import Decoder
        return Decoder(rate, offset, label="SYNTHETIC")
    from .modem_rx import ModemReceiver
    return ModemReceiver(rate, offset, label="SYNTHETIC", afc=(kind != "modem-noafc"))


def throughput(rate: float, seconds: float = 20.0, block_s: float = 0.05, receiver: str = "modem",
               offset: float | None = None) -> dict:
    offset = offset if offset is not None else min(100_000.0, rate / 4)
    z, _ = signal(rate, offset, seconds)
    n = int(rate * block_s)
    rx = make_rx(receiver, rate, offset)
    lat = []
    c0, w0 = time.process_time(), time.perf_counter()
    for i in range(0, len(z), n):
        t = time.perf_counter()
        rx.feed(z[i:i + n])
        lat.append(time.perf_counter() - t)
    rx.flush()
    wall, cpu = time.perf_counter() - w0, time.process_time() - c0
    msgs = rx.stages.c["message_decoded"]
    rx.close()
    lat_ms = np.array(lat) * 1000
    return {"mode": "throughput", "receiver": receiver, "rate": rate, "seconds": seconds, "block_ms": block_s * 1000,
            "samples_per_s": round(len(z) / wall), "x_realtime": round(seconds / wall, 2),
            "cpu_utilisation_of_one_core": round(cpu / wall, 3),
            "cpu_share_at_realtime_percent": round(100 * cpu / seconds, 1),
            "latency_ms_mean": round(float(lat_ms.mean()), 3), "latency_ms_p95": round(float(np.percentile(lat_ms, 95)), 3),
            "latency_ms_p99": round(float(np.percentile(lat_ms, 99)), 3), "latency_ms_max": round(float(lat_ms.max()), 3),
            "peak_rss_mb": peak_rss_mb(), "messages": msgs}


def realtime(rate: float, seconds: float = 20.0, block_s: float = 0.05, receiver: str = "modem",
             queue_blocks: int = 40, offset: float | None = None) -> dict:
    """Paced producer -> bounded queue -> receiver. Takes ``seconds`` of wall time."""
    offset = offset if offset is not None else min(100_000.0, rate / 4)
    z, _ = signal(rate, offset, min(seconds, 30.0))
    n = int(rate * block_s)
    blocks = [z[i:i + n] for i in range(0, len(z) - n + 1, n)]
    q: queue.Queue = queue.Queue(maxsize=queue_blocks)
    stats = {"dropped_blocks": 0, "max_depth": 0, "produced": 0}
    stop = threading.Event()

    def producer():
        t0 = time.perf_counter()
        k = 0
        while not stop.is_set() and (time.perf_counter() - t0) < seconds:
            due = t0 + k * block_s
            d = due - time.perf_counter()
            if d > 0:
                time.sleep(d)
            try:
                q.put_nowait((blocks[k % len(blocks)], time.perf_counter()))
            except queue.Full:
                stats["dropped_blocks"] += 1
            stats["produced"] += 1
            stats["max_depth"] = max(stats["max_depth"], q.qsize())
            k += 1
        q.put(None)

    rx = make_rx(receiver, rate, offset)
    th = threading.Thread(target=producer, daemon=True)
    lat = []
    c0, w0 = time.process_time(), time.perf_counter()
    th.start()
    while True:
        item = q.get()
        if item is None:
            break
        b, arrived = item
        rx.feed(b)
        lat.append(time.perf_counter() - arrived)
    stop.set()
    rx.flush()
    wall, cpu = time.perf_counter() - w0, time.process_time() - c0
    msgs = rx.stages.c["message_decoded"]
    rx.close()
    lat_ms = np.array(lat) * 1000 if lat else np.zeros(1)
    return {"mode": "realtime", "receiver": receiver, "rate": rate, "seconds": round(wall, 1),
            "block_ms": block_s * 1000, "queue_blocks": queue_blocks, "blocks": stats["produced"],
            "max_backlog_blocks": stats["max_depth"], "dropped_blocks": stats["dropped_blocks"],
            "dropped_samples": stats["dropped_blocks"] * n, "cpu_utilisation_of_one_core": round(cpu / wall, 3),
            "arrival_to_done_ms_mean": round(float(lat_ms.mean()), 3),
            "arrival_to_done_ms_p95": round(float(np.percentile(lat_ms, 95)), 3),
            "arrival_to_done_ms_p99": round(float(np.percentile(lat_ms, 99)), 3),
            "peak_rss_mb": peak_rss_mb(), "messages": msgs}


def run(rates=(250_000.0, 1_000_000.0), seconds: float = 20.0, receivers=("baseline", "modem"),
        mode: str = "throughput") -> dict:
    rows = []
    for r in rates:
        for k in receivers:
            rows.append(throughput(r, seconds, receiver=k) if mode == "throughput" else realtime(r, seconds, receiver=k))
    return {"label": "SYNTHETIC IQ; " + machine()["label"], "machine": machine(), "results": rows}
