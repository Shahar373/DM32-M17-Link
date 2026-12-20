#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Reproducible offline replay corpus for the next physical validation phase (SYNTHETIC; no private recordings, no hardware).

Every case is generated from this file alone (fixed seeds, the repository's own M17 encoder, the channel model in
``m17link_sdr.channel``), decoded with ``ModemSession`` and summarised into the ``observed`` record that is compared with
``expected.json``. Nothing here is a measurement of a radio. Voice payloads are a fixed byte pattern, not speech.

usage (from the repository root):
  PYTHONPATH=sdr:host/sdk/python python sdr/corpus/make_corpus.py --check            # decode every case, compare with expected.json
  PYTHONPATH=sdr:host/sdk/python python sdr/corpus/make_corpus.py --write-expected   # regenerate expected.json (review the diff!)
  PYTHONPATH=sdr:host/sdk/python python sdr/corpus/make_corpus.py --write-iq DIR     # also write <id>.cs16 + manifest.json
IQ format of --write-iq: interleaved little-endian int16 I,Q at 250 kS/s, wanted carrier at +50 kHz, peak scaled to 0.5 full scale."""
import argparse
import hashlib
import json
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
RATE, OFF = 250_000.0, 50_000.0
SRC, DST = "4X1ABC", "GW1TST"
PAT = lambda n: bytes((i * 7 + 3) & 255 for i in range(n))      # noqa: E731  fixed, non-audio voice payload
SIG_POWER = 0.09


def _tx():
    from m17link_sdr import modem_tx
    return modem_tx.M17Transmitter(RATE, OFF)


def _voice(nfr, mode=3200):
    from m17link_sdr import voice
    z, n = voice.stream_iq(PAT(nfr * (16 if mode == 3200 else 8)), mode, src=SRC, dst=DST, rate=RATE, offset_hz=OFF)
    return z, {"frames_sent": n, "mode": mode, "duration_s": round(n * 0.04, 3)}


def _location(text):
    from m17link_sdr import synth, modem_tx
    from m17link import vdata  # noqa: F401
    msg = synth.location_message(text, 0x0A0A)
    return _tx().packet(SRC, "@ALL", b"\x00" + msg.encode()).iq


def _cw(sec, off_hz=OFF + 1_000.0):
    t = np.arange(int(sec * RATE)) / RATE
    return (0.3 * np.exp(2j * np.pi * off_hz * t)).astype(np.complex64)


def build(case):
    k = case["kind"]
    if k == "text":
        return _tx().vd_text(SRC, DST, case["text"], case["wire_id"], ackreq=True).iq, {"text": case["text"], "wire_id": case["wire_id"]}
    if k == "text_twice":
        b = _tx().vd_text(SRC, DST, case["text"], case["wire_id"], ackreq=True).iq
        return np.concatenate([b, np.zeros(int(0.4 * RATE), np.complex64), b]), {"text": case["text"], "wire_id": case["wire_id"], "copies": 2}
    if k == "ack":
        return _tx().vd_ack(SRC, DST, case["acked"], case["result"], wire_id=case["wire_id"]).iq, {"acked_id": case["acked"], "result": case["result"]}
    if k == "location":
        return _location(case["text"]), {"location": case["text"]}
    if k == "sms":
        return _tx().sms(SRC, "@ALL", case["text"]).iq, {"text": case["text"]}
    if k == "voice":
        z, t = _voice(case["frames"], case.get("mode", 3200))
        z = z[int(case.get("cut_head_s", 0) * RATE): len(z) - int(case.get("cut_tail_s", 0) * RATE)]
        return z, t
    if k == "silence":
        return np.zeros(int(0.6 * RATE), np.complex64), {}
    if k == "cw":
        return _cw(1.2), {"carrier_offset_hz": OFF + 1_000.0, "note": "unmodulated carrier, not M17"}
    raise ValueError(k)


CASES = [
    {"id": "text_clean", "kind": "text", "text": "hello from the corpus", "wire_id": 0x1001, "cnr_db": 30.0},
    {"id": "text_impaired", "kind": "text", "text": "hello from the corpus", "wire_id": 0x1002, "cnr_db": 14.0, "cfo_hz": 2500.0},
    {"id": "text_hebrew_clean", "kind": "text", "text": "\u05e9\u05dc\u05d5\u05dd 73", "wire_id": 0x1003, "cnr_db": 30.0},
    {"id": "text_retry_pair", "kind": "text_twice", "text": "retry me", "wire_id": 0x1004, "cnr_db": 30.0},
    {"id": "ack_ok", "kind": "ack", "acked": 0x2001, "result": 0, "wire_id": 0x3001, "cnr_db": 30.0},
    {"id": "ack_duplicate", "kind": "ack", "acked": 0x2001, "result": 1, "wire_id": 0x3002, "cnr_db": 30.0},
    {"id": "ack_rejected", "kind": "ack", "acked": 0x2001, "result": 2, "wire_id": 0x3003, "cnr_db": 30.0},
    {"id": "ack_impaired", "kind": "ack", "acked": 0x2002, "result": 0, "wire_id": 0x3004, "cnr_db": 14.0, "cfo_hz": -2000.0},
    {"id": "position_v1_clean", "kind": "location", "text": "31.5,34.5", "cnr_db": 30.0},
    {"id": "position_v1_impaired", "kind": "location", "text": "31.5,34.5", "cnr_db": 14.0, "cfo_hz": 1500.0},
    {"id": "sms_broadcast", "kind": "sms", "text": "CQ all", "cnr_db": 30.0},
    {"id": "voice_clean_2s", "kind": "voice", "frames": 50, "cnr_db": 30.0},
    {"id": "voice_dropout_120ms", "kind": "voice", "frames": 75, "cnr_db": 25.0, "dropouts": [[1.0, 0.12]]},
    {"id": "voice_no_eos", "kind": "voice", "frames": 50, "cnr_db": 30.0, "cut_tail_s": 0.5},
    {"id": "voice_late_entry", "kind": "voice", "frames": 50, "cnr_db": 30.0, "cut_head_s": 0.3},
    {"id": "voice_1600_clean", "kind": "voice", "frames": 50, "mode": 1600, "cnr_db": 30.0},
    {"id": "silence", "kind": "silence", "cnr_db": 30.0},
    {"id": "non_m17_carrier", "kind": "cw", "cnr_db": 30.0},
]


def impair(case, z, seed):
    from m17link_sdr import channel
    imp = channel.Impairments(cnr_db=case.get("cnr_db"), cfo_hz=case.get("cfo_hz", 0.0),
                              dropouts=[tuple(d) for d in case.get("dropouts", [])])
    pad = np.zeros(int(0.3 * RATE), np.complex64)
    return channel.apply(np.concatenate([pad, z, pad]), RATE, imp, seed=seed, signal_power=SIG_POWER)


def decode(case, y, seed):
    from m17link_sdr import channel, modem
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC", vd_repeats="report")
    for c in channel.chunks(y, "fixed", size=16384):
        s.feed(c)
    s.close()
    return evs


def summarise(evs):
    out = {"events": []}
    for e in evs:
        t = e["type"]
        if t == "packet":
            out["events"].append({"type": "packet", "kind": e.get("kind"), "src": e["src"], "dst": e["dst"], "text": e.get("text"),
                                  "vd_id": e.get("vd_id"), "vd_crc": e.get("vd_crc"), "ackreq": e.get("vd_ack_requested"),
                                  "vd_repeat": bool(e.get("vd_repeat", False)), "snr_db": (e.get("signal") or {}).get("snr_db")})
        elif t == "ack":
            out["events"].append({"type": "ack", "src": e["src"], "dst": e["dst"], "acked_id": e["acked_id"], "result": e["result"],
                                  "wire_id": e["wire_id"], "snr_db": (e.get("signal") or {}).get("snr_db")})
        elif t == "location":
            loc = e["location"]
            out["events"].append({"type": "location", "src": e["src"], "protocol": e["protocol"], "latitude": loc.get("latitude"),
                                  "longitude": loc.get("longitude"), "fix_time": loc.get("fix_time"),
                                  "position_source": loc.get("position_source"), "snr_db": (e.get("signal") or {}).get("snr_db")})
        elif t == "voice":
            st = e["stats"]
            out["events"].append({"type": "voice", "src": e["src"], "dst": e["dst"], "mode": e["mode"],
                                  "codec_sha256": hashlib.sha256(bytes.fromhex(e["codec_hex"])).hexdigest()[:16],
                                  "duration_s": st["duration_s"], "units": e["units"],
                                  "codec_bytes": len(e["codec_hex"]) // 2,
                                  "stats": {k: st[k] for k in ("frames_span", "frames_ok", "frames_untrusted", "frames_missing",
                                                               "frames_lead_missing", "lead_unknown", "frames_lost_min", "frames_implausible",
                                                               "tail_unknown", "eos_seen", "end_reason") if k in st},
                                  "snr_db": (e.get("signal") or {}).get("snr_db")})
        elif t == "activity":
            out["events"].append({"type": "activity", "state": e.get("state")})
    return out


def same(a, b, snr_tol=2.5):
    """Exact comparison except ``snr_db`` (a measured estimate: platform float differences) which may differ by ``snr_tol`` dB."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k], snr_tol) if k != "snr_db" else
                                            (a[k] is None and b[k] is None) or (a[k] is not None and b[k] is not None
                                                                                 and abs(a[k] - b[k]) <= snr_tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y, snr_tol) for x, y in zip(a, b))
    return a == b


def run_case(case, index):
    seed = 100 + index
    z, truth = build(case)
    y = impair(case, z, seed)
    return {"truth": truth, "iq_duration_s": round(len(y) / RATE, 3), "observed": summarise(decode(case, y, seed))}, y


def to_cs16(y):
    peak = float(np.max(np.abs(y))) or 1.0
    s = y / peak * 0.5 * 32767
    a = np.empty(2 * len(s), "<i2")
    a[0::2], a[1::2] = np.round(s.real), np.round(s.imag)
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--write-expected", action="store_true")
    ap.add_argument("--write-iq")
    a = ap.parse_args()
    sys.path.insert(0, str(HERE.parents[1] / "sdr"))
    res, manifest = {}, {"rate_hz": RATE, "carrier_offset_hz": OFF, "format": "cs16 interleaved little-endian", "files": {}}
    outdir = pathlib.Path(a.write_iq) if a.write_iq else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)
    for i, c in enumerate(CASES):
        r, y = run_case(c, i)
        res[c["id"]] = {"case": {k: v for k, v in c.items() if k != "id"}} | r
        if outdir:
            raw = to_cs16(y).tobytes()
            (outdir / f"{c['id']}.cs16").write_bytes(raw)
            manifest["files"][c["id"]] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "duration_s": r["iq_duration_s"]}
    if outdir:
        (outdir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    if a.write_expected:
        (HERE / "expected.json").write_text(json.dumps(res, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
        print("expected.json written:", len(res), "cases")
    if a.check or not (a.write_expected or outdir):
        exp = json.loads((HERE / "expected.json").read_text())
        bad = [k for k in res if not same(json.loads(json.dumps(res[k])), exp.get(k))]
        print("corpus:", len(res), "cases,", "MISMATCH " + ", ".join(bad) if bad else "all match expected.json")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
