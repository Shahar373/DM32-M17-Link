#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""M17 recording analyzer: one report per transmission, from SigMF or raw IQ (RSP1B, PLUTO, OnAir exports) or baseband.

Receive and decode only. Nothing here can transmit. It uses the same C core as the CLI, Studio and the OnAir plugin
(through adapters/replay/m17_replay.py).

Per transmission: source and destination callsigns, mode (voice 3200, voice+data 1600, data stream, packet, BERT),
CAN, encryption and signature bits (reported, never decrypted), frames, first and last frame number, end of stream,
LICH failures, untrusted frames, FEC-corrected bits, packets and CRC results, payload bytes, SMS text. Outputs:

  --jsonl FILE       every decoder event and every transmission record, one JSON object per line
  --csv FILE         one row per transmission
  --payload-dir DIR  each transmission's payload: data streams and voice+data data as .bin, packets as .bin,
                     Codec 2 frames as .c2 (raw bitstream), and decoded audio as .wav when Codec 2 is available
  --rate-scan        when nothing decodes, try the usual SDR rates in case the declared sample rate is wrong

A recording labelled "m17link:synthetic" in its SigMF metadata is reported as SYNTHETIC everywhere.

    python tools/analyzer/m17analyze.py capture.sigmf-meta --freq 433475000 --csv tx.csv --jsonl events.jsonl
"""
from __future__ import annotations

import argparse
import csv
import ctypes as C
import io
import json
import pathlib
import struct
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
# repository layout (host/sdk/python) or the Windows package layout (sdk/python)
sys.path[:0] = [str(ROOT / "adapters" / "replay"), str(ROOT / "host" / "sdk" / "python"), str(ROOT / "sdk" / "python")]
import m17_replay  # noqa: E402
from m17link import core  # noqa: E402

CS = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."
COMMON_RATES = [48000, 96000, 192000, 240000, 250000, 256000, 288000, 300000, 500000, 768000, 960000, 1000000,
                1024000, 1200000, 1536000, 1920000, 2000000, 2048000, 2400000, 2500000, 3000000, 6000000, 8000000]
MODES = {(1, 1): "data stream", (1, 2): "voice 3200", (1, 3): "voice+data 1600"}


def callsign(b: bytes) -> str:
    v = int.from_bytes(b, "big")
    if v == 0xFFFFFFFFFFFF:
        return "@ALL"
    if v == 0 or v >= 40 ** 9:
        return f"#{v:012X}"
    s = ""
    while v:
        v, r = divmod(v, 40)
        s += CS[r]
    return s


def lsf_fields(lsf: bytes) -> dict:
    t = int.from_bytes(lsf[12:14], "big")
    stream, dtype = t & 1, (t >> 1) & 3
    return {"dst": callsign(lsf[0:6]), "src": callsign(lsf[6:12]), "type": t, "stream": bool(stream),
            "data_type": dtype, "mode": "packet" if not stream else MODES.get((stream, dtype), f"stream type 0x{t:04x}"),
            "encryption": (t >> 3) & 3, "encryption_subtype": (t >> 5) & 3, "can": (t >> 7) & 0xF,
            "signed": bool(t & 0x0800), "meta": lsf[14:28].hex()}


class Voice:
    """Codec 2 through the core library (dynamically loaded; absent means no audio, nothing else changes)."""

    def __init__(self):
        lib = core.lib
        lib.m17_voice_load.restype = C.c_int
        lib.m17_voice_load.argtypes = [C.c_char_p]
        lib.m17_voice_new.restype = C.c_void_p
        lib.m17_voice_new.argtypes = [C.c_int]
        lib.m17_voice_free.argtypes = [C.c_void_p]
        lib.m17_voice_decode.restype = C.c_int
        lib.m17_voice_decode.argtypes = [C.c_void_p, C.POINTER(C.c_uint8), C.POINTER(C.c_int16)]
        lib.m17_voice_error.restype = C.c_char_p
        lib.m17_voice_error.argtypes = []
        self.lib = lib
        self.ok = lib.m17_voice_load(None) == 0
        # why there is no audio, in words an operator can act on (empty when Codec 2 loaded)
        self.error = "" if self.ok else (lib.m17_voice_error() or b"").decode(errors="replace")

    def decode(self, frames: list[bytes], bitrate: int) -> bytes:
        if not self.ok:
            return b""
        h = self.lib.m17_voice_new(bitrate)
        if not h:
            return b""
        out = bytearray()
        pcm = (C.c_int16 * 320)()
        try:
            for f in frames:
                n = self.lib.m17_voice_decode(h, (C.c_uint8 * 16).from_buffer_copy(f), pcm)
                out += bytes(pcm)[: 2 * max(n, 0)] if n > 0 else bytes(640)
        finally:
            self.lib.m17_voice_free(h)
        return bytes(out)


def wav_bytes(pcm: bytes, rate: int = 8000) -> bytes:
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate,
            rate * 2, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm)


class Analyzer:
    def __init__(self, label: str = "RECORDING"):
        self.label = label
        self.tx: list[dict] = []
        self.cur: dict | None = None
        self.events: list[dict] = []

    def _new(self, lsf: bytes | None, sample: int) -> dict:
        f = lsf_fields(lsf) if lsf else {"src": "?", "dst": "?", "mode": "unknown (no LSF)", "stream": None,
                                         "data_type": None, "can": None, "encryption": None, "signed": None}
        t = {"n": len(self.tx) + 1, "source": self.label, "start_sample": sample, "end_sample": sample, **f,
             "lsf_crc_ok": lsf is not None, "lsf_from_lich": False, "frames": 0, "first_fn": None, "last_fn": None,
             "eos": False, "lich_fail": 0, "untrusted": 0, "fn_gaps": 0, "fec_corrected": 0, "packets": 0,
             "packet_crc_fail": 0, "payload_bytes": 0, "text": "", "bert_bits": 0, "bert_errors": 0,
             "_payload": [], "_voice": [], "_data": bytearray(), "_packets": []}
        self.tx.append(t)
        return t

    def feed(self, d: dict) -> None:
        self.events.append(d)
        ev, smp = d.get("event"), d.get("sample", 0)
        if ev == "lsf" and d.get("crc_ok"):
            lsf = bytes.fromhex(d["lsf"])
            c = self.cur
            # a new transmission, unless it is the same call's LSF again (LICH reassembly, late entry)
            if c is None or c.get("eos") or c.get("_lsf") != lsf or smp - c["end_sample"] > 48000:
                c = self.cur = self._new(lsf, smp)
                c["_lsf"] = lsf
            c["lsf_from_lich"] |= bool(d.get("from_lich"))
            c["fec_corrected"] += d.get("fec_corrected", 0)
            c["end_sample"] = smp
            return
        if ev == "lsf":
            return
        if ev in ("stream", "packet_frame", "packet", "bert") and (self.cur is None or self.cur.get("eos")):
            self.cur = self._new(None, smp)
        c = self.cur
        if c is None:
            return
        c["end_sample"] = smp
        if ev == "stream":
            fn = d["fn"]
            if c["last_fn"] is not None and fn != (c["last_fn"] + 1) & 0x7FFF:
                c["fn_gaps"] += 1
            if c["first_fn"] is None:
                c["first_fn"] = fn
            c["last_fn"], c["frames"] = fn, c["frames"] + 1
            c["lich_fail"] += not d.get("lich_ok", True)
            c["untrusted"] += not d.get("trusted", True)
            c["fec_corrected"] += d.get("fec_corrected", 0)
            p = bytes.fromhex(d["payload"])
            if d.get("trusted", True):
                if c["data_type"] == 2:
                    c["_voice"].append(p)
                elif c["data_type"] == 3:
                    c["_voice"].append(p[:8] + bytes(8))
                    c["_data"] += p[8:]
                else:
                    c["_data"] += p
                c["payload_bytes"] += 16
            if d.get("eos"):
                c["eos"] = True
        elif ev == "packet_frame":
            c["frames"] += 1
            c["fec_corrected"] += d.get("fec_corrected", 0)
        elif ev == "packet":
            body = bytes.fromhex(d["data"])
            c["packets"] += 1
            if not d.get("crc_ok"):
                c["packet_crc_fail"] += 1
            else:
                c["_packets"].append(body)
                c["payload_bytes"] += max(0, len(body) - 1)
                if body[:1] == b"\x05":
                    c["text"] += body[1:].split(b"\0")[0].decode("utf-8", "replace")
            c["eos"] = True
        elif ev == "bert":
            c["frames"] += 1
            c["bert_bits"], c["bert_errors"] = d.get("bert_bits", 0), d.get("bert_errors", 0)
            if c["mode"] == "unknown (no LSF)":      # a BERT run has no LSF by design (spec 2.2.0)
                c["mode"] = "BERT"
        elif ev in ("eot", "lost"):
            c["eos"] = c["eos"] or ev == "eot"

    def records(self, rate: float) -> list[dict]:
        out = []
        for t in self.tx:
            r = {k: v for k, v in t.items() if not k.startswith("_")}
            r["duration_s"] = round((t["end_sample"] - t["start_sample"]) / rate, 3) if rate else None
            r["start_s"] = round(t["start_sample"] / rate, 3) if rate else None
            r["voice_frames"] = len(t["_voice"])
            out.append(r)
        return out


CSV_COLS = ["n", "source", "start_s", "duration_s", "src", "dst", "mode", "can", "encryption", "signed", "lsf_crc_ok",
            "lsf_from_lich", "frames", "first_fn", "last_fn", "fn_gaps", "eos", "lich_fail", "untrusted",
            "fec_corrected", "packets", "packet_crc_fail", "payload_bytes", "voice_frames", "bert_bits", "bert_errors",
            "text"]


def analyze(path, *, datatype=None, rate=None, tune=None, freq=None, invert=False, rate_scan=False) -> dict:
    buf = io.StringIO()
    try:
        summary = m17_replay.run(path, datatype, rate, tune, freq, invert, out=buf)
    except SystemExit as e:
        return {"error": str(e), "transmissions": [], "events": [], "summary": None}
    except (OSError, ValueError) as e:
        return {"error": f"unreadable capture: {e}", "transmissions": [], "events": [], "summary": None}
    lines = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]
    a = Analyzer(summary["source"])
    for d in lines:
        if not d.get("summary"):
            a.feed(d)
    # Event sample indices count the receiver's own samples: 48 kHz after an IQ front end's decimation
    ev_rate = 48000.0 if m17_replay.DTYPES[summary["datatype"]][1] else summary["sample_rate"]
    res = {"summary": summary, "analyzer": a, "transmissions": a.records(ev_rate),
           "events": a.events, "warnings": []}
    c = summary["counters"]
    item_bytes = {"cf32_le": 8, "ci16_le": 4, "ci8": 2, "cu8": 2, "rf32_le": 4}[summary["datatype"]]
    data, _meta = m17_replay.load_meta(pathlib.Path(path))
    size = data.stat().st_size
    if size % item_bytes:
        res["warnings"].append(f"capture ends inside a sample ({size % item_bytes} stray bytes): truncated file")
    if not res["transmissions"] and c["syncs_acquired"] == 0:
        res["warnings"].append("no M17 sync found: check the channel offset (--freq/--tune), the polarity (--invert) "
                               "and the sample rate")
        if rate_scan and summary["datatype"] != "rf32_le":
            for r in COMMON_RATES:
                if abs(r - summary["sample_rate"]) < 1 or r < 48000:
                    continue
                buf2 = io.StringIO()
                try:
                    s2 = m17_replay.run(path, datatype, r, tune, freq, invert, out=buf2)
                except SystemExit:
                    continue
                if s2["counters"]["syncs_acquired"] and (s2["counters"]["packets_ok"] or s2["counters"]["frames"][1]):
                    res["warnings"].append(f"decodes at {r} S/s instead of the declared {summary['sample_rate']:.0f}: "
                                           "the declared sample rate looks wrong")
                    res["rate_suggestion"] = r
                    break
    return res


def export(res: dict, jsonl=None, csv_path=None, payload_dir=None) -> None:
    if jsonl:
        with open(jsonl, "w", encoding="utf-8") as f:
            for d in res["events"]:
                f.write(json.dumps(d) + "\n")
            for t in res["transmissions"]:
                f.write(json.dumps({"transmission": True, **t}) + "\n")
            f.write(json.dumps({"summary": True, **(res["summary"] or {}), "warnings": res.get("warnings", [])}) + "\n")
    if csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, CSV_COLS, extrasaction="ignore")
            w.writeheader()
            for t in res["transmissions"]:
                w.writerow(t)
    if payload_dir and res.get("analyzer"):
        d = pathlib.Path(payload_dir)
        d.mkdir(parents=True, exist_ok=True)
        voice = Voice()
        for t in res["analyzer"].tx:
            stem = f"tx{t['n']:03d}_{t['src']}_{t['dst']}".replace("/", "-").replace("@", "").replace("#", "")
            if t["_data"]:
                (d / f"{stem}_data.bin").write_bytes(bytes(t["_data"]))
            for i, p in enumerate(t["_packets"]):
                (d / f"{stem}_packet{i}.bin").write_bytes(p)
            if t["_voice"]:
                rate = 1600 if t["data_type"] == 3 else 3200
                (d / f"{stem}_codec2_{rate}.c2").write_bytes(b"".join(v[:8] if rate == 1600 else v
                                                                      for v in t["_voice"]))
                pcm = voice.decode(t["_voice"], rate)
                if pcm:
                    (d / f"{stem}.wav").write_bytes(wav_bytes(pcm))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path")
    ap.add_argument("--datatype", choices=sorted(m17_replay.DTYPES))
    ap.add_argument("--rate", type=float)
    ap.add_argument("--tune", type=float)
    ap.add_argument("--freq", type=float)
    ap.add_argument("--invert", action="store_true")
    ap.add_argument("--jsonl")
    ap.add_argument("--csv")
    ap.add_argument("--payload-dir")
    ap.add_argument("--rate-scan", action="store_true")
    a = ap.parse_args(argv)
    res = analyze(a.path, datatype=a.datatype, rate=a.rate, tune=a.tune, freq=a.freq, invert=a.invert,
                  rate_scan=a.rate_scan)
    if res.get("error"):
        print(f"error: {res['error']}", file=sys.stderr)
        return 2
    export(res, a.jsonl, a.csv, a.payload_dir)
    s = res["summary"]
    print(f"{s['source']}: {s['file']}  {s['samples']} samples at {s['sample_rate']:.0f} S/s, "
          f"{len(res['transmissions'])} transmissions")
    for t in res["transmissions"]:
        extra = f" \"{t['text']}\"" if t["text"] else ""
        print(f"  #{t['n']:<3} {t['start_s']:>8}s {t['src']:>9} -> {t['dst']:<9} {t['mode']:<16} frames {t['frames']:<4}"
              f" lich_fail {t['lich_fail']} untrusted {t['untrusted']} packets {t['packets']}"
              f" (crc fail {t['packet_crc_fail']}){' EOS' if t['eos'] else ''}{extra}")
    for w in res.get("warnings", []):
        print(f"  warning: {w}")
    c = s["counters"]
    print(f"  counters: syncs {c['syncs_acquired']} lost {c['sync_lost']} lsf_crc_fail {c['lsf_crc_fail']} "
          f"lich_fail {c['lich_fail']} packets ok {c['packets_ok']} crc_fail {c['packets_crc_fail']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
