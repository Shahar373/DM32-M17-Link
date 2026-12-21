#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""RC2.3 C3: deterministic replay of the C2 FIRMWARE endurance log through the production Gateway receiver.

Input: the JSONL written by the C2 firmware transmit stage in its host harness
(``tests/unit/test_m17l_rtx --endurance FILE HOURS``; the 24 h log is docs/rc2-3/data/c2_endurance_24h.jsonl.gz).
Every line is one packet the firmware handed to the radio: its bytes, its LSF destination and the firmware's own
inputs (GPS, battery, ...). Each packet becomes an ``RxFrame("rc23")`` received at ``t0 + t_ms`` (no transmission
delay in this replay) by ``m17link_vgw.rc23.Rc23Receiver`` on a real Gateway with a temporary SQLite database.

Impairments (seeded): a share of packets is lost, a share is heard twice, and the Gateway is restarted (database kept)
in the middle. Output: accepted / rejected by reason, missing and duplicate records, position history and field
accuracy against the firmware inputs, database growth, Python memory and HOST processing latency.

SIMULATION / HOST only: no radio, no RF, no Telegram.
    python tools/rc23/replay_c3.py docs/rc2-3/data/c2_endurance_24h.jsonl.gz [--out docs/rc2-3/data/c3_replay_24h.json]
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import random
import resource
import sys
import tempfile
import time
import tracemalloc

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
for p in ("host/sdk/python", "gateway/vgw", "gateway"):
    sys.path.insert(0, os.path.join(ROOT, p))

from m17link.bearer import decode_callsign  # noqa: E402
from m17link.telemetry import rc23rx  # noqa: E402
from m17link_vgw.config import load  # noqa: E402
from m17link_vgw.core.gateway import Gateway  # noqa: E402
from m17link_vgw.radio.base import RxFrame  # noqa: E402

GW, FIELD = "4X1ABC", "4X1XYZ"
T0 = 1_750_000_000.0          # fixed epoch for a deterministic replay (2025-06-15)


def lines(path):
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt") as f:
        for ln in f:
            if ln.strip():
                yield json.loads(ln)


def gateway(data_dir):
    cfg = load(None, {"gateway": {"callsign": GW, "data_dir": data_dir, "latitude": 32.0790, "longitude": 34.7700},
                      "field": {"station": FIELD}, "telegram": {"enabled": False},
                      "telemetry": {"alerts_enabled": True, "distance_m": 2000.0},
                      "location": {"max_fix_age_s": 86400 * 10, "max_future_s": 86400 * 10}})
    g = Gateway(cfg)
    g.backend.auto_traffic = False
    return g


def run(path, loss=0.02, dup=0.03, seed=23):
    rng = random.Random(seed)
    pk = list(lines(path))
    tmp = tempfile.mkdtemp(prefix="c3replay-")
    db_file = os.path.join(tmp, "gateway.sqlite3")
    tracemalloc.start()
    gw = gateway(tmp)
    db0 = os.path.getsize(db_file)
    restart_at = len(pk) // 2
    sent = lost = heard = dups_sent = 0
    expect = []                 # packets the gateway heard at least once
    acc_err = {"d1_lat_max_e7": 0, "d1_lon_max_e7": 0, "v1_pos_max_e7": 0, "fix_bound_violations": 0,
               "bat_mv_max_err": 0, "bat_pct_mismatch": 0, "sats_mismatch": 0,
               "sats_compared": 0, "gps_state_mismatch": 0, "build_to_send_delay_s": []}
    totals = {"counters": {}, "rejected": {}, "latency": []}
    t_start = time.perf_counter()
    for i, e in enumerate(pk):
        if i == restart_at:
            _merge(totals, gw)
            gw.db.close()
            gw = gateway(tmp)                           # Gateway restart: same database, fresh process state
        sent += 1
        if rng.random() < loss:
            lost += 1
            continue
        dst = decode_callsign(e["dst"])
        rx = T0 + e["t_ms"] / 1000
        copies = 2 if rng.random() < dup else 1
        dups_sent += copies - 1
        for c in range(copies):
            heard += 1
            gw.rc23.ingest(RxFrame("rc23", FIELD, dst, payload=bytes.fromhex(e["hex"]), rx_time=rx + c * 0.5,
                                   simulated=True, raw_id=f"replay:{i}:{c}"))
        expect.append((e, dst, rx))
        _accuracy(e, dst, rx, acc_err)
    proc_s = time.perf_counter() - t_start
    _merge(totals, gw)
    d = sorted(acc_err.pop("build_to_send_delay_s"))
    acc_err["build_to_send_delay_s"] = {"n": len(d), "p50": d[len(d) // 2] if d else None,
                                        "max": d[-1] if d else None,
                                        "note": "first boot only (the firmware clock restarts with the device)"}
    _cur, peak = tracemalloc.get_traced_memory()
    st = gw.rc23.stats()
    db = gw.db
    stored = db.one("SELECT count(*) n FROM rc23_reports")["n"]
    for_us = [x for x in expect if x[1] == GW or (x[1] == "@ALL" and x[0]["hex"][2:4] == "02"
                                                   and len(x[0]["hex"]) == 38)]
    missing = [x for x in for_us if not db.one("SELECT id FROM rc23_reports WHERE vd_id=? AND raw=?",
                                                (int(x[0]["hex"][6:10], 16), x[0]["hex"]))]
    dup_rows = db.one("SELECT count(*) n FROM (SELECT raw FROM rc23_reports GROUP BY raw, vd_id "
                      "HAVING count(*) > 1)")["n"]
    pos = db.all("SELECT * FROM positions WHERE station_id=? ORDER BY id", (FIELD,))
    out = {
        "label": "SIMULATION / HOST replay of FIRMWARE-generated packets (C2 transmit stage, host harness)",
        "input": os.path.relpath(path, ROOT) if path.startswith(ROOT) else os.path.basename(path),
        "firmware_packets": len(pk), "impairments": {"loss": loss, "duplicate": dup, "seed": seed,
                                                     "gateway_restart_after_packet": restart_at},
        "sent": sent, "lost_in_channel": lost, "frames_heard": heard, "extra_copies_heard": dups_sent,
        "counters": totals["counters"], "rejected": totals["rejected"],
        "expected_for_this_gateway": len(for_us), "stored_reports": stored, "missing_records": len(missing),
        "duplicate_records": dup_rows, "positions_stored": len(pos),
        "positions_out_of_order": sum(p["out_of_order"] for p in pos),
        "positions_upper_bound_fix_time": sum(1 for p in pos if p["fix_time_kind"] == "d1_upper_bound"),
        "accuracy": acc_err,
        "acks_sent": st["acks_sent"], "backend_tx": gw.backend.counters.get("tx", 0),
        "db_bytes_before": db0, "db_bytes_after": os.path.getsize(db_file) + _wal(db_file),
        "db_bytes_per_stored_report": None,
        "python_heap_peak_mb": round(peak / 2**20, 2), "process_maxrss_mb": round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
        "host_latency_ms": _pct(totals["latency"]),
        "host_total_processing_s": round(proc_s, 2),
        "alerts": [{"kind": a["kind"], "t_rel_s": round(a["time"] - T0)} for a in gw.rc23.alert_list()["alerts"]],
    }
    out["db_bytes_per_stored_report"] = round((out["db_bytes_after"] - db0) / max(1, stored), 1)
    gw.db.close()
    return out


def _merge(t, gw):
    for k in ("counters", "rejected"):
        for n, v in getattr(gw.rc23, k).items():
            t[k][n] = t[k].get(n, 0) + v
    t["latency"] += list(gw.rc23.latency_ms)


def _pct(v):
    v = sorted(v)

    def q(x):
        return round(v[min(len(v) - 1, int(x * len(v)))], 3) if v else None
    return {"n": len(v), "p50": q(0.5), "p99": q(0.99), "max": round(v[-1], 3) if v else None,
            "label": "HOST (this machine, Python, SQLite on tmpfs/disk); not a Raspberry Pi measurement"}


def _wal(f):
    w = f + "-wal"
    return os.path.getsize(w) if os.path.exists(w) else 0


def _accuracy(e, dst, rx, a):
    """Decoded values against the firmware's OWN inputs for this packet (what the radio knew when it built it)."""
    i = e["in"]
    try:
        p = rc23rx.parse(bytes.fromhex(e["hex"]))
    except rc23rx.Rc23Reject:
        return
    r = p.report
    if p.kind == rc23rx.D1 and r.lat is not None:
        a["d1_lat_max_e7"] = max(a["d1_lat_max_e7"], abs(round(r.lat * 1e7) - i["lat_e7"]))
        a["d1_lon_max_e7"] = max(a["d1_lon_max_e7"], abs(round(r.lon * 1e7) - i["lon_e7"]))
        if r.age_s is not None and not r.age_older:
            # the firmware's own clock (it restarts with the device): true age at BUILD time
            true_age = (i["now_ms"] - i["fix_ms"]) / 1000
            if not r.age_s <= true_age < r.age_s + 1:
                a["fix_bound_violations"] += 1
            delay = (e["t_ms"] - i["now_ms"]) / 1000            # build -> hand-over; valid in the first boot only
            if 0 <= delay < 60:
                a["build_to_send_delay_s"].append(delay)
    elif p.kind == rc23rx.V1:
        a["v1_pos_max_e7"] = max(a["v1_pos_max_e7"], abs(round(r.lat * 1e7) - i["lat_e7"]),
                                 abs(round(r.lon * 1e7) - i["lon_e7"]))
    elif p.kind == rc23rx.DT1:
        if r.battery_mv is not None:
            a["bat_mv_max_err"] = max(a["bat_mv_max_err"], abs(r.battery_mv - i["bat_mv"]))
        if r.battery_pct is not None and r.battery_pct != i["bat_pct"]:
            a["bat_pct_mismatch"] += 1
        if i["gps_on"] and r.satellites is not None:
            a["sats_compared"] += 1
            a["sats_mismatch"] += int(r.satellites != i["sats"])
        if not i["gps_on"] and r.gps is not None:
            a["gps_state_mismatch"] += 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("jsonl")
    ap.add_argument("--out")
    ap.add_argument("--loss", type=float, default=0.02)
    ap.add_argument("--dup", type=float, default=0.03)
    a = ap.parse_args(argv)
    out = run(os.path.abspath(a.jsonl), a.loss, a.dup)
    s = json.dumps(out, indent=1, sort_keys=True)
    if a.out:
        with open(a.out, "w") as f:
            f.write(s + "\n")
    print(s)
    ok = out["missing_records"] == 0 and out["duplicate_records"] == 0 and out["acks_sent"] == 0 \
        and out["accuracy"]["fix_bound_violations"] == 0
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
