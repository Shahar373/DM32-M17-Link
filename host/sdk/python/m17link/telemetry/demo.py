# SPDX-License-Identifier: MIT
"""Offline demonstration (SYNTHETIC, SIMULATION): ``python -m m17link.telemetry.demo --out DIR``.

An artificial route of the operator's handheld ("N0FIELD") is reported to a stationary vehicle Gateway ("N0GATE")
with the smart policy. The demo injects a duplicate report, a delayed (out-of-order) report, reports without reception
metadata, a GPS loss (declared ``fix_valid = False``, no coordinates) and a falling synthetic battery. Reception
metadata is a deterministic distance model labelled SIMULATION, not a measurement. Nothing is transmitted.
Outputs: telemetry CSV/GeoJSON/GPX, Station Map JSONL, link quality GeoJSON, alerts, Location v2 comparison,
reporting study and a summary, all deterministic for a given seed.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib

from . import export, locv2, sim
from .alerts import AlertConfig, AlertEngine, MockSink
from .geo import position_age, relative, track_summary
from .linkq import LinkQualityHistory
from .model import TelemetryStore, make

GATEWAY, FIELD = "N0GATE", "N0FIELD"


def _sim_rssi(d_m: float) -> float:
    return round(-60.0 - 20.0 * math.log10(max(d_m, 10.0) / 10.0), 1)      # SIMULATION model, not a measurement


def build(seed: int = 7, origin: tuple = sim.ORIGIN):
    pts = sim.route(seed, origin=origin)
    res = sim.simulate(sim.Policy("smart"), pts, budget_per_hour=60)
    times = set(res["report_times"])
    gw = pts[0]
    recs = [make(GATEWAY, pts[0].t, simulation=True, protocol="sim", latitude=gw.lat, longitude=gw.lon,
                 altitude_m=gw.alt, fix_time=pts[0].t, fix_valid=True, satellites=9)]
    loss_marked = False
    for i, pt in enumerate(pts):
        if not pt.fix and not loss_marked:      # one declared "no fix" report during the GPS loss
            recs.append(make(FIELD, pt.t + 1.2, simulation=True, protocol="sim", fix_valid=False,
                             message_id=f"sim:{FIELD}:loss", battery_pct=None))
            loss_marked = True
        if pt.t not in times:
            continue
        n = len(recs)
        d = math.hypot((pt.lat - gw.lat) * 111_320, (pt.lon - gw.lon) * 94_400)
        meta = n % 5 != 0                      # every fifth report arrives without RX_META
        rx_delay = 1.5 if n != 9 else 400.0    # report 9 is delayed (arrives after later ones)
        recs.append(make(
            FIELD, pt.t + rx_delay, simulation=True, protocol="sim", message_id=f"sim:{FIELD}:{n}",
            latitude=round(pt.jitter_lat, 7), longitude=round(pt.jitter_lon, 7), altitude_m=round(pt.alt, 1),
            speed_mps=pt.speed, course_deg=pt.course, fix_time=pt.t, fix_valid=True, accuracy_m=5.0, satellites=8,
            battery_pct=max(0.0, round(100 - (pt.t - pts[0].t) / 45.0, 1)),
            rssi_dbm=_sim_rssi(d) if meta else None, reception_source="local_rx_meta" if meta else None))
        if n == 4:
            recs.append(recs[-1])              # an exact duplicate
    recs.sort(key=lambda r: r.received_time)   # the order the Gateway receives them
    return pts, recs


def run(out: pathlib.Path, seed: int = 7) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    pts, recs = build(seed)
    store = TelemetryStore()
    lq = LinkQualityHistory()
    sink = MockSink()
    eng = AlertEngine(AlertConfig(stale_after_s=240, low_battery_pct=20, distance_pair=(GATEWAY, FIELD),
                                  distance_m=5000), sinks=[sink])
    ticks = [float(t) for t in range(int(pts[0].t), int(pts[-1].t) + 1, 30)]
    events = sorted([(r.received_time, 1, i) for i, r in enumerate(recs)] + [(t, 0, -1) for t in ticks])
    for t, kind, i in events:                  # arrivals and clock ticks in time order
        if kind == 0:
            eng.tick(t)
            continue
        r = recs[i]
        if store.add(r):
            lq.add_record(r)
        eng.observe(r)
    field_recs = store.records(FIELD)
    ts = track_summary(field_recs)
    rel = relative(store.latest(GATEWAY), [r for r in field_recs if r.usable_position][-1])
    age = position_age(store.latest(FIELD), pts[-1].t)
    allr = store.all()
    (out / "telemetry.csv").write_text(export.to_csv(allr))
    (out / "telemetry.geojson").write_text(export.to_geojson(allr))
    (out / "telemetry.gpx").write_text(export.to_gpx(allr))
    (out / "station_map_events.jsonl").write_text(export.to_location_jsonl(allr))
    (out / "link_quality.geojson").write_text(json.dumps(lq.map_points("local", FIELD), indent=1))
    (out / "alerts.json").write_text(json.dumps([a.__dict__ for a in sink.alerts], indent=1))
    (out / "location_v2_comparison.json").write_text(json.dumps(locv2.comparison(), indent=1))
    study = sim.study(seed)
    (out / "reporting_study.json").write_text(json.dumps(study, indent=1))
    summary = {
        "label": "SYNTHETIC / SIMULATION", "seed": seed, "records_received": len(recs),
        "store": store.stats.__dict__, "track": ts.to_dict(),
        "gateway_to_field_last": None if rel is None else {**rel.__dict__, "distance_m": round(rel.distance_m, 1)},
        "field_position_age": age.__dict__,
        "link_quality": {"local_samples": len(lq.local), "remote_samples": len(lq.remote), "refused": lq.refused,
                         "map_points": len(lq.map_points("local", FIELD)["features"])},
        "alerts": [f"{a.kind}:{a.station}" for a in sink.alerts], "alerts_suppressed": eng.suppressed,
        "reporting_study": study,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="telemetry_demo_out")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    s = run(pathlib.Path(a.out), a.seed)
    print(json.dumps({k: s[k] for k in ("label", "records_received", "store", "track", "alerts")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
