# SPDX-License-Identifier: MIT
"""Offline QA command: SDR path vs DM32 host path, same corpus, same Gateway RxFrame (SYNTHETIC / SIMULATION; no hardware, no RF,
no Telegram).

For every corpus case the SDR modem decodes the synthetic IQ (``ModemSession`` -> ``to_rx_frame_kwargs`` -> the REAL Gateway
``RxFrame``). The same wire facts are then handed to the REAL Gateway DM32 backend (``Dm32SerialBackend._on_vd_in`` /
``_on_vd_ack`` of ``m17link_vgw``) as the observer dictionaries ``hostmsg._handle_vd`` builds (shapes copied from Gateway
``m17link_gateway/hostmsg.py``; the SDK parse of wire bytes from a real DM32 is NOT exercised: that is firmware/SDK ground).
Both resulting frames are compared field by field. A difference passes only if it is listed in ``EXPECTED_DIFFERENCES``
(each with its reason); anything else, or an expected difference that disappears, FAILS (exit 1).

    M17LINK_VGW_DIR=<gateway/ of feature/gateway, 03efe8f or newer> PYTHONPATH=sdr:host/sdk/python python sdr/corpus/compare_backends.py

``--json FILE`` writes the full table; ``--cases a,b`` limits the cases. A missing Gateway checkout is an ERROR (exit 2), never a skip."""
import argparse
import asyncio
import json
import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_corpus as mc  # noqa: E402

VGW = os.environ.get("M17LINK_VGW_DIR", "")
if not VGW or not os.path.isdir(os.path.join(VGW, "vgw", "m17link_vgw")):
    sys.exit("ERROR: M17LINK_VGW_DIR must point at the gateway/ folder of feature/gateway (03efe8f or newer). Nothing is skipped.")
sys.path.append(os.path.join(VGW, "vgw"))
sys.path.append(os.path.join(VGW, "tests", "fixtures"))

from m17link_vgw.config import load  # noqa: E402
from m17link_vgw.radio.base import RxFrame  # noqa: E402
from m17link_vgw.radio.dm32 import Dm32SerialBackend  # noqa: E402

from m17link_sdr import modem  # noqa: E402

FIELDS = ("kind", "src", "dst", "text", "vd_id", "ackreq", "text_crc", "vd_repeat", "ack_for", "ack_result", "location", "signal",
          "rx_time", "raw_id", "payload", "can", "simulated")
# (case kind, field) -> why the two backends legitimately differ. Provenance classes: docs/GATEWAY_FACING_SEMANTICS.md.
EXPECTED_DIFFERENCES = {
    "signal": "SDR: MEASURED snr/level from IQ; DM32 host path: empty SignalReport (RX_META is not mapped to RxFrame.signal yet)",
    "rx_time": "SDR: event time on the IQ stream clock (host-assigned); DM32: host wall clock at delivery. Neither is a radio time stamp",
    "raw_id": "backend-specific identifier format",
    "payload": "SDR keeps the raw VD payload bytes; the DM32 host path delivers the parsed text only",
    "can": "SDR: channel access number from the LSF; DM32 host path does not forward it",
    "location.fix_valid": "DM32 host path keeps fix_valid True for a VD v1 position (legacy map contract; v1 carries no fix flag); the SDR frame has none (GATEWAY_FACING_SEMANTICS.md, topic 1)",
    "ack:vd_id": "SDR: the wire id of the ACK message itself; the DM32 host path does not set it (only ack_for)",
    "ack:text_crc": "SDR: CRC of the acknowledging VD message; the DM32 host path does not set it",
    "location:vd_id": "SDR: VD message id of the position; the DM32 host path does not set it",
}
# the Gateway reads either spelling (m17link_vgw/location: loc.get("lat", loc.get("latitude")))
ALIASES = {"latitude": "lat", "longitude": "lon", "altitude_m": "alt_m"}


def sdr_frames(case, index):
    out, y = mc.run_case(case, index)
    evs = mc.decode(case, y, 100 + index)
    return [(e, modem.to_rx_frame_kwargs(e)) for e in evs if e["type"] in ("packet", "ack", "location", "voice")]


def dm32_dict(ev, own, peer):
    """The observer dict the Gateway's hostmsg builds for the same wire message."""
    if ev["type"] == "ack":
        return "ack", {"peer": peer, "acked": ev["acked_id"], "result": ev["result"], "dup": False, "for_us": True, "matched": True,
                       "via": "p", "id": ev["wire_id"]}
    if ev["type"] == "location":
        return "in", {"peer": peer, "id": ev.get("vd_id") or 0, "type": 2, "ackreq": False, "for_us": False, "broadcast": True,
                      "dup": False, "crc": 0, "text": "", "body": ev.get("body_hex") or _loc_body(ev), "via": "p"}
    return "in", {"peer": peer, "id": ev.get("vd_id") or 0, "type": 1, "ackreq": bool(ev.get("vd_ack_requested")),
                  "for_us": ev["dst"].upper() == own or bool(ev.get("vd_dst")), "broadcast": ev["dst"] in ("@ALL", ""),
                  "dup": bool(ev.get("vd_repeat")), "crc": int(ev.get("vd_crc") or 0), "text": ev.get("text") or "", "body": "", "via": "p"}


def _loc_body(ev):
    from m17link import vdata
    loc = ev["location"]
    return bytes(vdata.Message.location(loc["latitude"], loc["longitude"], id=ev.get("vd_id") or 1).body).hex()


def dm32_frame(ev, tmp):
    cfg = load(None, {"gateway": {"data_dir": tmp, "callsign": mc.DST, "latitude": 31.9, "longitude": 35.0},
                      "field": {"station": mc.SRC}, "telegram": {"enabled": False},
                      "messaging": {"reliable": {"enabled": True}}})
    b = Dm32SerialBackend(cfg, device_simulated=True)
    b._gateway_role = lambda: True
    got = []

    async def go():
        b._loop = asyncio.get_running_loop()

        async def cap(f):
            got.append(f)
        b.deliver = cap
        kind, d = dm32_dict(ev, mc.DST, mc.SRC)
        (b._on_vd_ack if kind == "ack" else b._on_vd_in)(d)
        await asyncio.sleep(0.05)
    asyncio.run(go())
    return got[0] if got else None


def view(f):
    g = (lambda k: getattr(f, k, None)) if not isinstance(f, dict) else f.get
    v = {k: g(k) for k in FIELDS if k not in ("location", "signal", "rx_time", "payload", "raw_id")}
    loc = g("location")
    v["location"] = None if not loc else {k: loc.get(k, loc.get(next((a for a, b in ALIASES.items() if b == k), k)))
                                          for k in ("lat", "lon", "alt_m", "fix_valid", "fix_time", "protocol")}
    sg = g("signal")
    sg = sg if isinstance(sg, dict) else (sg.__dict__ if sg is not None else {})
    v["signal"] = sorted(k for k, x in sg.items() if x is not None)          # which measurements are present, not their values
    dm32 = str(g("raw_id") or "").startswith("dm32")
    v["rx_time"] = "host_wall_clock" if dm32 else "stream_clock"
    v["payload"] = bool(g("payload"))
    v["raw_id"] = "dm32" if dm32 else "sdr"
    return v


def compare(a, b):
    diffs = []
    for k in FIELDS:
        if k == "location" and a[k] and b[k]:
            for lk in a[k]:
                if a[k][lk] != b[k].get(lk):
                    diffs.append((f"location.{lk}", a[k][lk], b[k].get(lk)))
        elif a[k] != b[k]:
            diffs.append((k, a[k], b[k]))
    return diffs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--cases")
    a = ap.parse_args()
    want = set(a.cases.split(",")) if a.cases else None
    rows, bad = [], []
    seen_diff = set()
    with tempfile.TemporaryDirectory() as tmp:
        for i, case in enumerate(mc.CASES):
            if want and case["id"] not in want:
                continue
            frames = sdr_frames(case, i)
            if case["kind"].startswith("voice"):
                ok = all(k and k["kind"] == "voice" for _, k in frames) and frames
                rows.append({"case": case["id"], "result": "DM32_UNSUPPORTED" if ok else "UNEXPECTED",
                             "note": "the DM32 host path has no voice (rx_voice False): the SDR frame has no counterpart"})
                if not ok:
                    bad.append(f"{case['id']}: expected one voice frame")
                continue
            if not frames:
                rows.append({"case": case["id"], "result": "NO_FRAME_BOTH", "note": "no message decoded (negative case)"})
                continue
            if case["kind"] == "sms":
                rows.append({"case": case["id"], "result": "OTHER_PATH",
                             "note": "a plain SMS reaches the DM32 backend through the radio's own text path (_on_in), not the VD observer"})
                continue
            for ev, kw in frames:
                s = view(RxFrame(**kw))
                f2 = dm32_frame(ev, tmp)
                if f2 is None:
                    # repeats are legitimately dropped by the DM32 path when it flags a duplicate position; text repeats pass
                    rows.append({"case": case["id"], "result": "DM32_NO_FRAME", "sdr": s})
                    bad.append(f"{case['id']}: the DM32 host path delivered nothing")
                    continue
                d = view(f2)
                diffs = compare(s, d)
                unexpected = [x for x in diffs if x[0] not in EXPECTED_DIFFERENCES
                              and f"{s['kind']}:{x[0]}" not in EXPECTED_DIFFERENCES]
                seen_diff |= {x[0] for x in diffs} | {f"{s['kind']}:{x[0]}" for x in diffs}
                rows.append({"case": case["id"], "result": "MATCH" if not diffs else ("EXPECTED_DIFF" if not unexpected else "DIFF"),
                             "differences": [{"field": f, "sdr": x, "dm32": y} for f, x, y in diffs], "sdr": s, "dm32": d})
                for f, x, y in unexpected:
                    bad.append(f"{case['id']}: {f}: sdr={x!r} dm32={y!r}")
    for k in EXPECTED_DIFFERENCES:
        if k not in seen_diff and not want:
            bad.append(f"expected difference {k!r} no longer occurs: remove it from EXPECTED_DIFFERENCES (and update the docs)")
    for r in rows:
        print(f"{r['case']:<24}{r['result']:<18}" + ", ".join(x["field"] for x in r.get("differences", [])))
    print("\nbackend differences that are expected, with reason (checked on every run):")
    for k, why in EXPECTED_DIFFERENCES.items():
        print(f"  {k:<20}{why}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(rows, indent=1, default=str))
    if bad:
        print("\nFAIL: unexpected differences:\n  " + "\n  ".join(bad))
        return 1
    print(f"\nOK: {len(rows)} cases, no unexpected difference between the SDR and DM32 host-path frames.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
