#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Simulated producer: stream synthetic ``m17link.location.v1`` reports to a running map over the WebSocket ingest.

This is what an SDR receiver, a gateway or Studio would do (see docs/station-map/INTEGRATION_CONTRACT.md), with
the built-in deterministic simulator standing in for real radios. Every report carries ``simulation: true`` and
``source: "simulator"``, so the map marks the stations SIMULATION. Nothing is transmitted on any radio.

    python -m m17link_station_map serve           # in one window (simulation must be allowed: it is by default)
    python tools/station_map/ws_producer.py --scenario demo --minutes 5

The ingest token is read from the map's data folder unless --token is given.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "station_map"))

from websockets.asyncio.client import connect  # noqa: E402

from m17link_station_map import config as cfgmod  # noqa: E402
from m17link_station_map.simulation.simulator import SCENARIOS, Simulator  # noqa: E402


async def produce(url: str, token: str, scenario: str, seed: int, minutes: float, tick: float, quiet: bool) -> dict:
    sim = Simulator(scenario, seed=seed)
    totals: dict[str, int] = {}
    sent = 0
    end = time.time() + minutes * 60
    async with connect(url, additional_headers={"Authorization": f"Bearer {token}"}) as ws:
        while time.time() < end:
            events = sim.step(time.time())
            if events:
                await ws.send(json.dumps(events))
                reply = json.loads(await ws.recv())
                if "error" in reply:
                    raise SystemExit(f"map refused the batch: {reply['error']}")
                sent += len(events)
                for k, v in reply.get("outcomes", {}).items():
                    totals[k] = totals.get(k, 0) + v
                if not quiet:
                    print(f"{time.strftime('%H:%M:%S')} sent {len(events):4d}  {reply.get('outcomes')}", flush=True)
            await asyncio.sleep(tick)
    return {"sent": sent, "outcomes": totals}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default="ws://127.0.0.1:8417/api/v1/ingest")
    ap.add_argument("--token", help="ingest token (default: from the data folder)")
    ap.add_argument("--data-dir", help="the map's data folder, to find the token")
    ap.add_argument("--scenario", default="demo", choices=sorted(SCENARIOS))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--minutes", type=float, default=5.0)
    ap.add_argument("--tick", type=float, default=0.5)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    token = a.token
    if not token:
        cfg = cfgmod.load(None, {"data_dir": a.data_dir})
        p = cfg.data_path / "ingest_token"
        if not p.is_file():
            print(f"no ingest token at {p}: start the map once, or pass --token", file=sys.stderr)
            return 2
        token = p.read_text(encoding="utf-8").strip()
    r = asyncio.run(produce(a.url, token, a.scenario, a.seed, a.minutes, a.tick, a.quiet))
    print(json.dumps(r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
