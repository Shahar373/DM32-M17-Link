#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 16H: WebSocket latency of the gateway dashboard. Software only: the gateway runs its offline demo
(simulated radio, no Telegram), on loopback, in its own process, exactly as `launch_demo.py` starts it.

For each of --n messages: POST /api/v1/messages (radio, to a simulated station; it waits for authorization, so
nothing is ever "transmitted") and time until the dashboard WebSocket delivers the matching `message.queued` event.
Reports the REST round trip and the REST-to-WebSocket delay (p50/p95/p99/max) and any error.

    python tools/phase16/ws_latency.py --n 400 --out docs/phase16/data/perf     # paced under the API rate limit
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "demo"))
import launch_demo  # noqa: E402


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))], 2)


def main() -> int:
    from websockets.sync.client import connect
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--out", default="")
    ap.add_argument("--rate", type=float, default=3.5,
                    help="requests per second; the gateway allows 240 per minute per token and answers 429 above "
                         "that (0 = as fast as possible, which shows the limit working)")
    a = ap.parse_args()
    a.n = max(1, min(a.n, 450))
    tmp = tempfile.mkdtemp(prefix="m17link-wslat-")
    port = free_port()
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(os.path.join(ROOT, p) for p in launch_demo.PATHS)
    env["M17LINK_RUN_DIR"] = os.path.join(tmp, "run")
    tokf = os.path.join(tmp, "gateway-admin.token")
    cmd = [sys.executable, "-m", "m17link_gateway", "demo", "--port", str(port), "--data-dir",
           os.path.join(tmp, "gateway"), "--token-file", tokf]
    log = open(os.path.join(tmp, "gateway.log"), "w")
    p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    res: dict = {"what": "Phase 16H gateway WebSocket latency (offline demo, loopback)",
                 "machine": {"platform": platform.platform(), "python": platform.python_version(),
                             "cpus": os.cpu_count(), "note": "development machine: NOT Raspberry Pi numbers"}}
    try:
        t_end = time.time() + 60
        while time.time() < t_end and not (os.path.exists(tokf) and launch_demo.answers(base + "/")):
            time.sleep(0.3)
        tok = open(tokf).read().strip()
        seen: dict[str, float] = {}
        errors: list[str] = []
        lock = threading.Lock()
        ws = connect(f"ws://127.0.0.1:{port}/api/v1/ws")
        ws.send(json.dumps({"type": "auth", "token": tok}))
        hello = json.loads(ws.recv(timeout=5))
        assert hello.get("type") == "hello", hello
        stop = threading.Event()

        def reader():
            while not stop.is_set():
                try:
                    m = json.loads(ws.recv(timeout=0.5))
                except TimeoutError:
                    continue
                except Exception as e:  # noqa: BLE001 - recorded, not hidden
                    if not stop.is_set():
                        errors.append(f"ws: {e}")
                    return
                if m.get("type") == "event" and m.get("event") == "message.queued":
                    mid = (m.get("data") or {}).get("id")
                    if mid:
                        with lock:
                            seen.setdefault(mid, time.perf_counter())
        th = threading.Thread(target=reader, daemon=True)
        th.start()
        rest_ms, ws_ms = [], []
        t_start = time.perf_counter()
        for i in range(a.n):
            if a.rate > 0:
                time.sleep(max(0.0, t_start + i / a.rate - time.perf_counter()))
            # a different destination each time keeps under the per-destination limit (50); --n stays under the
            # gateway's queue limit (500). Every message waits for an authorization that never comes.
            to = f"4X1{chr(65 + i % 26)}{chr(65 + (i // 26) % 26)}"
            body = json.dumps({"to": to, "text": f"latency probe {i}", "channel": "radio"}).encode()
            req = urllib.request.Request(base + "/api/v1/messages", data=body, method="POST",
                                         headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json",
                                                  "Idempotency-Key": f"lat-{i}"})
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    mid = json.loads(r.read())["id"]
            except Exception as e:  # noqa: BLE001
                errors.append(f"rest {i}: {e}")
                continue
            t1 = time.perf_counter()
            rest_ms.append((t1 - t0) * 1000)
            deadline = time.time() + 5
            while time.time() < deadline:
                with lock:
                    if mid in seen:
                        ws_ms.append((seen[mid] - t0) * 1000)
                        break
                time.sleep(0.0005)
            else:
                errors.append(f"ws event missing for {mid}")
        stop.set()
        ws.close()
        res.update({"n": a.n, "rate_per_s": a.rate, "rest_ok": len(rest_ms), "ws_events": len(ws_ms), "errors": errors[:20],
                    "error_count": len(errors),
                    "rest_ms": {"p50": pct(rest_ms, 50), "p95": pct(rest_ms, 95), "p99": pct(rest_ms, 99),
                                "max": round(max(rest_ms), 2) if rest_ms else None},
                    "rest_to_ws_ms": {"p50": pct(ws_ms, 50), "p95": pct(ws_ms, 95), "p99": pct(ws_ms, 99),
                                      "max": round(max(ws_ms), 2) if ws_ms else None}})
        print(json.dumps({k: res[k] for k in ("n", "rest_ok", "ws_events", "error_count", "rest_ms", "rest_to_ws_ms")}))
    finally:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
        log.close()
        shutil.rmtree(tmp, ignore_errors=True)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, "ws_latency.json"), "w") as f:
            json.dump(res, f, indent=1)
    return 0 if res.get("error_count", 1) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
