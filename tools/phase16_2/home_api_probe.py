# SPDX-License-Identifier: MIT
"""Phase 16.2H: where does a Home Station API request spend its time? In-process (no network), SYNTHETIC data.

    python tools/phase16_2/home_api_probe.py --messages 0 10000 100000 --requests 300 --out probe.json [--profile]

For each database size: per-endpoint latency p50/p95/p99 through the full ASGI stack (auth, middleware, JSON), and
the same handler called directly, so the framework share and the SQL share can be told apart. With --profile, the
top functions of /api/v1/overview and /api/v1/messages by cumulative time.
"""
from __future__ import annotations

import argparse
import cProfile
import datetime as dt
import io
import json
import os
import pstats
import random
import statistics
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for p in ("home_station", "gateway", "station_map", "sdr", os.path.join("host", "sdk", "python")):
    sys.path.insert(0, os.path.join(ROOT, p))

ENDPOINTS = ["/api/v1/livez", "/api/v1/overview", "/api/v1/messages?limit=50", "/api/v1/messages?limit=50&q=CQ",
             "/api/v1/messages?limit=50&src=STN42", "/api/v1/conversations", "/api/v1/stations", "/api/v1/health",
             "/api/v1/events"]


def pct(xs, q):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))] * 1000, 2) if xs else None


def seed(hs, n: int) -> None:
    from m17link_home import store
    t0 = dt.datetime(2026, 1, 1)
    rnd = random.Random(7)
    batch = []
    for i in range(n):
        at = (t0 + dt.timedelta(seconds=i * 7)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        batch.append({"type": "message", "source": "probe", "ext_id": f"p{i}", "session": "s1", "receiver": "rx",
                      "src": f"STN{rnd.randrange(200)}", "dst": "ALL", "can": 0,
                      "text": rnd.choice(["CQ CQ", "hello", "test message", "qsl 73", "weather ok"]) + f" {i}",
                      "format": "text", "label": "", "validation": "ok", "received_at": at, "level_dbfs": -40.0,
                      "above_floor_db": 20.0, "frequency_hz": 433475000, "rssi_dbm": None, "fwd_state": "disabled",
                      "fwd_detail": ""})
        if len(batch) == 2000:
            with hs.db.tx() as c:
                store.apply(c, batch, events_ok=False)
            batch = []
    if batch:
        with hs.db.tx() as c:
            store.apply(c, batch, events_ok=False)


def run(n_msgs: int, requests: int, profile: bool) -> dict:
    from fastapi.testclient import TestClient
    from m17link_home.cli import demo_config
    from m17link_home.station import HomeStation
    from m17link_home.web.app import create_app
    d = tempfile.mkdtemp(prefix="m17-home-probe-")
    cfg = demo_config(d, 18999)
    cfg.dashboard.rate_limit_per_min = 10 ** 9            # the probe measures latency, not the limiter
    hs = HomeStation(cfg)
    t = time.perf_counter()
    seed(hs, n_msgs)
    seed_s = time.perf_counter() - t
    token, _ = hs.tokens.create("probe", "viewer", created_by="probe", ttl_hours=1)
    app = create_app(hs)
    out = {"messages": n_msgs, "seed_s": round(seed_s, 1), "db_bytes": os.path.getsize(os.path.join(d, "home.db"))
           if os.path.exists(os.path.join(d, "home.db")) else None, "endpoints": {}, "direct": {}}
    h = {"Authorization": f"Bearer {token}", "Host": "127.0.0.1"}
    with TestClient(app, base_url="http://127.0.0.1") as cl:
        for ep in ENDPOINTS:
            for _ in range(10):
                cl.get(ep, headers=h)
            lat = []
            for _ in range(requests):
                s = time.perf_counter()
                r = cl.get(ep, headers=h)
                lat.append(time.perf_counter() - s)
                assert r.status_code in (200, 503), (ep, r.status_code, r.text[:200])
            out["endpoints"][ep] = {"p50_ms": pct(lat, .5), "p95_ms": pct(lat, .95), "p99_ms": pct(lat, .99),
                                    "mean_ms": round(statistics.mean(lat) * 1000, 2)}
        direct = {"overview": hs.overview, "list_messages": lambda: hs.list_messages(limit=50),
                  "list_messages_q": lambda: hs.list_messages(q="CQ", limit=50),
                  "count_messages": lambda: hs.db.scalar("SELECT COUNT(*) FROM messages"),
                  "health": hs.health, "token_check": lambda: hs.tokens.check(token)}
        for k, fn in direct.items():
            lat = []
            for _ in range(requests):
                s = time.perf_counter()
                fn()
                lat.append(time.perf_counter() - s)
            out["direct"][k] = {"p50_ms": pct(lat, .5), "p95_ms": pct(lat, .95)}
        if profile:
            out["profile"] = {}
            for ep in ("/api/v1/overview", "/api/v1/messages?limit=50"):
                pr = cProfile.Profile()
                pr.enable()
                for _ in range(100):
                    cl.get(ep, headers=h)
                pr.disable()
                s = io.StringIO()
                pstats.Stats(pr, stream=s).sort_stats("tottime").print_stats(12)
                out["profile"][ep] = s.getvalue().splitlines()[:40]
    hs.close() if hasattr(hs, "close") else None
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--messages", type=int, nargs="+", default=[0, 10000, 100000])
    ap.add_argument("--requests", type=int, default=300)
    ap.add_argument("--profile", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    res = {"what": "Home Station API latency, in-process (HOST, SYNTHETIC data)", "python": sys.version.split()[0],
           "runs": [run(n, a.requests, a.profile) for n in a.messages]}
    txt = json.dumps(res, indent=1)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt)
    for r in res["runs"]:
        print(f"== {r['messages']} messages (seed {r['seed_s']} s)")
        for ep, v in r["endpoints"].items():
            print(f"  {ep:42} p50 {v['p50_ms']:7} p95 {v['p95_ms']:7} p99 {v['p99_ms']:7}")
        for k, v in r["direct"].items():
            print(f"  direct {k:35} p50 {v['p50_ms']:7} p95 {v['p95_ms']:7}")
        for ep, lines in (r.get("profile") or {}).items():
            print(f"-- profile {ep}")
            print("\n".join(lines[5:30]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
