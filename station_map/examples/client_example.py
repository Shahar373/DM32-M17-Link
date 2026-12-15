#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""How another program sends reports to a running Station Map (standard library only).

    python -m m17link_station_map serve
    python station_map/examples/client_example.py

The source used here, "file-replay", is on the default allow-list. A real producer uses its own source name
(for example "sdr-rsp1a"), which the operator adds to "allowed_sources" in config.json. The coordinates below
are a synthetic desert test point, not anyone's position.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from m17link_station_map import config  # noqa: E402
from m17link_station_map.client import StationMapClient, make_event  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://127.0.0.1:8417")
ap.add_argument("--data-dir", help="the map's data folder (to read the ingest token)")
a = ap.parse_args()
token = (config.load(None, {"data_dir": a.data_dir}).data_path / "ingest_token").read_text(encoding="utf-8").strip()
client = StationMapClient(a.url, token)
print("map:", client.health())

events = [
    # a station with a valid fix (consent "shared" because the radio sent its position deliberately)
    make_event("SIM-X01", 30.6250, 34.7900, source="file-replay", simulation=True, receiver_id="rx-example",
               fix_time=time.time() - 1, speed_kmh=12.0, heading_deg=270.0),
    # the same station heard again, now without a fix: the map keeps the last position and shows "No GPS fix"
    make_event("SIM-X01", None, None, source="file-replay", simulation=True, receiver_id="rx-example"),
]
for result in client.send(events):
    print(result["outcome"], result["station_id"], result["warnings"] or "")

for st in client.stations():
    if st["station_id"] == "M17:SIM-X01":
        print("status:", st["status"], "| position:", st["position"] and (st["position"]["lat"], st["position"]["lon"]))
