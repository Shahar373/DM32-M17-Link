#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measure the Station Map server under a simulated load (and optionally run it for a long time).

It starts ``python -m m17link_station_map serve --demo --scenario <s>`` in a fresh data folder, then:

* keeps one live WebSocket client connected (the same feed the page uses);
* every ``--probe-every`` seconds, sends one probe event through the authenticated WebSocket ingest
  and measures the time until the live feed carries it (event-to-broadcast latency, server side);
* every ``--sample-every`` seconds, samples the server process CPU %, resident memory (Linux /proc only),
  database size (main file + WAL) and the server's own diagnostics.

The result is one JSON file; ``--summary`` prints a short text summary of it. Nothing leaves the machine:
the server listens on 127.0.0.1 and the probe station is synthetic (``PERF-PROBE``, a desert test point).

    python tools/station_map/perf_run.py --scenario hundred --minutes 2 --out perf.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import random
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from websockets.asyncio.client import connect

ROOT = Path(__file__).resolve().parents[2]
PKG_DIR = ROOT / "station_map"
PROBE_CALLSIGN = "PERF-PROBE"
PROBE_ID = "M17:" + PROBE_CALLSIGN


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def proc_cpu_s(pid: int) -> float | None:
    try:
        f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
    except (OSError, IndexError, ValueError):
        return None


def proc_rss_mb(pid: int) -> float | None:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


def db_size_mb(data: Path) -> float:
    return sum(p.stat().st_size for p in data.glob("station_map.sqlite*") if p.is_file()) / 1e6


def environment() -> dict:
    cpu = platform.processor() or ""
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    mem = None
    try:
        mem = round(int(Path("/proc/meminfo").read_text().split()[1]) / 1024 / 1024, 1)
    except (OSError, IndexError, ValueError):
        pass
    return {"os": platform.platform(), "machine": platform.machine(), "cpu": cpu, "logical_cpus": os.cpu_count(),
            "ram_gb": mem, "python": platform.python_version()}


def pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return round(s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))], 2)


async def run(a) -> dict:
    data = Path(a.data_dir) if a.data_dir else Path(tempfile.mkdtemp(prefix="m17map-perf-"))
    data.mkdir(parents=True, exist_ok=True)
    (data / "config.json").write_text(json.dumps({
        "allowed_sources": ["file-replay", "perf-probe"],
        "history": {"real_enabled": True, "simulation_enabled": True, "retention_hours": a.retention_hours},
    }), encoding="utf-8")
    port = a.port or free_port()
    env = dict(os.environ, PYTHONPATH=str(PKG_DIR) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    log = open(data / "server.log", "w", encoding="utf-8")
    cmd = [sys.executable, "-m", "m17link_station_map", "serve", "--demo", "--scenario", a.scenario,
           "--data-dir", str(data), "--port", str(port)]
    srv = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/v1/health", timeout=1).read()
                break
            except OSError:
                await asyncio.sleep(0.1)
        else:
            raise RuntimeError("the server did not start; see " + str(data / "server.log"))
        token = (data / "ingest_token").read_text(encoding="utf-8").strip()
        result = await measure(a, base, port, token, srv.pid, data)
        result["command"] = " ".join(cmd[1:])
        return result
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
        log.close()
        if not a.data_dir and not a.keep:
            shutil.rmtree(data, ignore_errors=True)


async def measure(a, base: str, port: int, token: str, pid: int, data: Path) -> dict:
    ws_url = f"ws://127.0.0.1:{port}/api/v1"
    pending: dict[float, float] = {}       # probe latitude -> send time (perf_counter)
    latencies: list[float] = []
    deltas = {"n": 0, "bytes": 0, "max_bytes": 0, "stations_max": 0, "snapshot_bytes": 0, "snapshot_ms": None}
    samples: list[dict] = []
    stop = asyncio.Event()
    t_start = time.perf_counter()

    async def live():
        t0 = time.perf_counter()
        async with connect(ws_url + "/live", origin=f"http://127.0.0.1:{port}", max_size=64 * 2**20) as ws:
            async for msg in ws:
                n = len(msg)
                m = json.loads(msg)
                if m.get("type") == "snapshot":
                    deltas["snapshot_bytes"] = n
                    deltas["snapshot_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                    continue
                if m.get("type") != "delta":
                    continue
                deltas["n"] += 1
                deltas["bytes"] += n
                deltas["max_bytes"] = max(deltas["max_bytes"], n)
                deltas["stations_max"] = max(deltas["stations_max"], len(m.get("stations", [])))
                for v in m.get("stations", []):
                    if v.get("station_id") == PROBE_ID and v.get("position"):
                        sent = pending.pop(round(v["position"]["lat"], 6), None)
                        if sent is not None:
                            latencies.append((time.perf_counter() - sent) * 1000)
                if stop.is_set():
                    return

    async def probe():
        k = 0
        rng = random.Random(1)  # jitter, so probes do not lock to the 0.25 s broadcast tick
        async with connect(ws_url + "/ingest", additional_headers={"Authorization": f"Bearer {token}"}) as ws:
            while not stop.is_set():
                k += 1
                lat = round(30.50 + (k % 5000) * 1e-5, 6)
                now = time.time()
                iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)) + f".{int(now % 1 * 1000):03d}Z"
                ev = {"schema_version": "m17link.location.v1", "callsign": PROBE_CALLSIGN, "source": "perf-probe",
                      "event_id": f"probe-{os.getpid()}-{k}", "received_time_utc": iso, "fix_time_utc": iso,
                      "fix_valid": True, "latitude": lat, "longitude": 34.70, "consent_state": "shared"}
                pending[lat] = time.perf_counter()
                await ws.send(json.dumps(ev))
                await ws.recv()
                try:
                    await asyncio.wait_for(stop.wait(), a.probe_every * rng.uniform(0.5, 1.5))
                except asyncio.TimeoutError:
                    pass

    async def sampler():
        last_cpu, last_t = proc_cpu_s(pid), time.perf_counter()
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), a.sample_every)
            except asyncio.TimeoutError:
                pass
            cpu, t = proc_cpu_s(pid), time.perf_counter()
            cpu_pct = None if cpu is None or last_cpu is None else round(100 * (cpu - last_cpu) / (t - last_t), 1)
            last_cpu, last_t = cpu, t
            try:
                diag = json.loads(urllib.request.urlopen(base + "/api/v1/diagnostics", timeout=5).read())
            except OSError:
                diag = {}
            srv = diag.get("server", {})
            samples.append({"t_s": round(t - t_start, 1), "cpu_pct": cpu_pct, "rss_mb": proc_rss_mb(pid),
                            "db_mb": round(db_size_mb(data), 3),
                            "stations": diag.get("summary", {}).get("stations"),
                            "history_points": diag.get("database", {}).get("positions"),
                            "broadcast_ms_max": srv.get("broadcast_ms_max"),
                            "sim_tick_ms_max": srv.get("sim_tick_ms_max")})
            if a.verbose:
                print(json.dumps(samples[-1]), flush=True)

    tasks = [asyncio.create_task(live()), asyncio.create_task(probe()), asyncio.create_task(sampler())]
    await asyncio.wait(tasks, timeout=a.minutes * 60)
    stop.set()
    await asyncio.wait(tasks, timeout=a.sample_every + 5)
    for t in tasks:
        if t.done() and not t.cancelled() and t.exception():
            raise t.exception()
        t.cancel()
    try:
        diag = json.loads(urllib.request.urlopen(base + "/api/v1/diagnostics", timeout=5).read())
    except OSError:
        diag = {}
    dur = time.perf_counter() - t_start
    cpu = [s["cpu_pct"] for s in samples if s["cpu_pct"] is not None]
    rss = [s["rss_mb"] for s in samples if s["rss_mb"] is not None]
    first_half = [s["rss_mb"] for s in samples[: len(samples) // 2] if s["rss_mb"]]
    second_half = [s["rss_mb"] for s in samples[len(samples) // 2:] if s["rss_mb"]]
    return {
        "tool": "tools/station_map/perf_run.py", "scenario": a.scenario, "duration_s": round(dur, 1),
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - dur)),
        "environment": environment(),
        "server": {
            "cpu_pct_mean": round(statistics.mean(cpu), 1) if cpu else None, "cpu_pct_p95": pct(cpu, 95),
            "cpu_pct_max": max(cpu) if cpu else None,
            "rss_mb_start": rss[0] if rss else None, "rss_mb_end": rss[-1] if rss else None,
            "rss_mb_max": max(rss) if rss else None,
            "rss_mb_mean_first_half": round(statistics.mean(first_half), 1) if first_half else None,
            "rss_mb_mean_second_half": round(statistics.mean(second_half), 1) if second_half else None,
            "db_mb_end": samples[-1]["db_mb"] if samples else None,
            "history_points_end": samples[-1]["history_points"] if samples else None,
            "stations": samples[-1]["stations"] if samples else None,
            "broadcast_ms_max": diag.get("server", {}).get("broadcast_ms_max"),
            "sim_tick_ms_max": diag.get("server", {}).get("sim_tick_ms_max"),
            "events_accepted": diag.get("summary", {}).get("counters", {}).get("accepted"),
            "events_per_s": round((diag.get("summary", {}).get("counters", {}).get("accepted") or 0) / dur, 1),
            "clients_dropped": diag.get("server", {}).get("clients_dropped"),
        },
        "latency_ms_ingest_to_live": {"n": len(latencies), "p50": pct(latencies, 50), "p95": pct(latencies, 95),
                                      "p99": pct(latencies, 99), "max": round(max(latencies), 1) if latencies else None,
                                      "lost": len(pending)},
        "live_feed": {"deltas": deltas["n"], "mean_bytes": round(deltas["bytes"] / deltas["n"]) if deltas["n"] else None,
                      "max_bytes": deltas["max_bytes"], "max_stations_in_delta": deltas["stations_max"],
                      "snapshot_bytes": deltas["snapshot_bytes"], "snapshot_ms": deltas["snapshot_ms"]},
        "samples": samples,
    }


def summary(r: dict) -> str:
    s, l = r["server"], r["latency_ms_ingest_to_live"]
    return (f"{r['scenario']}: {r['duration_s']:.0f} s, {s['stations']} stations, {s['events_per_s']} events/s | "
            f"CPU mean {s['cpu_pct_mean']}% p95 {s['cpu_pct_p95']}% | RSS {s['rss_mb_start']}->{s['rss_mb_end']} MB "
            f"(max {s['rss_mb_max']}) | DB {s['db_mb_end']} MB, {s['history_points_end']} points | "
            f"latency p50 {l['p50']} p95 {l['p95']} max {l['max']} ms (n={l['n']}, lost {l['lost']}) | "
            f"broadcast max {s['broadcast_ms_max']} ms, sim tick max {s['sim_tick_ms_max']} ms")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scenario", default="demo")
    ap.add_argument("--minutes", type=float, default=1.0)
    ap.add_argument("--probe-every", type=float, default=1.0)
    ap.add_argument("--sample-every", type=float, default=5.0)
    ap.add_argument("--retention-hours", type=float, default=24)
    ap.add_argument("--port", type=int)
    ap.add_argument("--data-dir")
    ap.add_argument("--keep", action="store_true", help="keep the temporary data folder")
    ap.add_argument("--out")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--summary", metavar="JSON", help="print the summary of an earlier result and exit")
    a = ap.parse_args()
    if a.summary:
        print(summary(json.loads(Path(a.summary).read_text(encoding="utf-8"))))
        return 0
    r = asyncio.run(run(a))
    if a.out:
        Path(a.out).write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    print(summary(r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
