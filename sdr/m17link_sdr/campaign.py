# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Field-test campaign analysis (brief B7): the operator sends numbered messages "TEST 001" .. "TEST 100" from the DM32;
this reads the receiver's session logs and reports which numbers arrived, which are missing, repeats, order, CRC
and level per message, and what reached Telegram.

A reception percentage is printed only with ground truth: the operator states how many were sent (--sent N, meaning
TEST 001..N) or lists them (--sent-list). Without it, only what was received is reported."""
from __future__ import annotations

import csv
import json
import pathlib
import re
import statistics

PATTERN = re.compile(r"\bTEST\s*(\d{1,3})\b", re.IGNORECASE)


def load_session(d: pathlib.Path) -> tuple[list[dict], list[dict]]:
    msgs, events = [], []
    mp = d / "messages.csv"
    if mp.exists():
        with open(mp, encoding="utf-8-sig", newline="") as f:
            msgs = list(csv.DictReader(f))
    ep = d / "events.jsonl"
    if ep.exists():
        for ln in ep.read_text(encoding="utf-8").splitlines():
            try:
                events.append(json.loads(ln))
            except ValueError:
                continue
    return msgs, events


def analyse(dirs: list[pathlib.Path], sent: list[int] | None = None, source: str | None = None) -> dict:
    rx: dict[int, list[dict]] = {}
    labels, order = set(), []
    tg_ok: set[str] = set()
    sessions = []
    for d in dirs:
        msgs, events = load_session(d)
        sessions.append(d.name)
        for e in events:
            if e.get("event") == "TELEGRAM_API_ACCEPTED":
                tg_ok.add(str(e.get("msg_id")))
        for m in msgs:
            if source and m.get("src", "").upper() != source.upper():
                continue
            hit = PATTERN.search(m.get("text", ""))
            if not hit:
                continue
            n = int(hit.group(1))
            labels.add(m.get("label", ""))
            rx.setdefault(n, []).append(m)
            order.append(n)
    got = sorted(rx)
    levels = [float(v[0]["level_dbfs"]) for v in rx.values() if v[0].get("level_dbfs") not in (None, "")]
    lat = [float(v[0]["decode_latency_s"]) for v in rx.values() if v[0].get("decode_latency_s") not in (None, "")]
    out = {
        "sessions": sessions, "labels": sorted(labels), "received_numbers": got, "received_count": len(got),
        "repeats": {n: len(v) for n, v in rx.items() if len(v) > 1},
        "out_of_order": sum(1 for a, b in zip(order, order[1:]) if b < a),
        "forwarded_to_telegram": sorted(n for n, v in rx.items() if any(m.get("id") in tg_ok for m in v)),
        "level_dbfs": ({"min": min(levels), "median": statistics.median(levels), "max": max(levels)}
                       if levels else None),
        "decode_latency_s": ({"median": statistics.median(lat), "max": max(lat)} if lat else None),
    }
    if sent:
        s = sorted(set(sent))
        missing = [n for n in s if n not in rx]
        extra = [n for n in got if n not in s]
        out.update({"sent_count": len(s), "missing": missing, "not_in_sent_list": extra,
                    "reception_percent": round(100.0 * (len(s) - len(missing)) / len(s), 1),
                    "ground_truth": "operator-declared sent list"})
    else:
        out["reception_percent"] = None
        out["ground_truth"] = "none: give --sent N (TEST 001..N) to get a reception percentage"
    return out


def text_report(r: dict) -> str:
    L = [f"Sessions: {', '.join(r['sessions'])}   labels: {', '.join(r['labels']) or '-'}",
         f"Received TEST numbers: {r['received_count']}"]
    if r["reception_percent"] is not None:
        L.append(f"Sent (declared): {r['sent_count']}   received: {r['sent_count'] - len(r['missing'])}   "
                 f"reception {r['reception_percent']} %")
        L.append("Missing: " + (", ".join(f"{n:03d}" for n in r["missing"]) or "none"))
        if r["not_in_sent_list"]:
            L.append("Received but not in the sent list: " + ", ".join(f"{n:03d}" for n in r["not_in_sent_list"]))
    else:
        L.append("Reception percentage: not computed (" + r["ground_truth"] + ")")
    if r["repeats"]:
        L.append("Received more than once: " + ", ".join(f"{n:03d} x{k}" for n, k in sorted(r["repeats"].items())))
    L.append(f"Out of order: {r['out_of_order']}")
    L.append(f"Forwarded to Telegram (API accepted): {len(r['forwarded_to_telegram'])}")
    if r["level_dbfs"]:
        lv = r["level_dbfs"]
        L.append(f"Level (uncalibrated dBFS): min {lv['min']:.1f}  median {lv['median']:.1f}  max {lv['max']:.1f}")
    if r["decode_latency_s"]:
        L.append(f"Decode latency after the IQ block arrived: median {r['decode_latency_s']['median'] * 1000:.0f} ms, "
                 f"max {r['decode_latency_s']['max'] * 1000:.0f} ms")
    return "\n".join(L)
