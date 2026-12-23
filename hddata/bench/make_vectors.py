#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Golden vectors of HD DATA: objects, messages as coded frames, HDRAW messages and one whole transfer -> hddata/vectors/hddata_v1.json.
The frames below them are in research/m17link-hd-voice-data/vectors/hd_v1.json. A changed value is a new version of that format."""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "hddata"), str(ROOT / "host/sdk/python")]
from m17link.telemetry import devtel  # noqa: E402
from m17link_hd import arq, objects, rawif, voice  # noqa: E402
from m17link_hd import wire as W  # noqa: E402

A, B = 0x0000012F34AB, 0x00001E8C2D1A                                       # arbitrary, nobody's callsign
OUT = ROOT / "hddata/vectors/hddata_v1.json"


def show(m):
    d = {k: v for k, v in vars(m).items()}
    if "frames" in d:
        d["frames"] = {i: p.hex() for i, p in sorted(m.frames.items())}
    if "got" in d:
        d["got"] = sorted(m.got)
    f = W.encode(m)
    return {"type": type(m).__name__, "fields": d, "air_s": round(W.air_s(len(f)), 3), "frames": [[x.kind, x.coded.hex()] for x in f] if len(f) <= 6 else len(f),
            "sha256": hashlib.sha256(b"".join(bytes([x.kind]) + x.coded for x in f)).hexdigest()}


def build():
    t, i = 1700000000, 0x01020304
    objs = {"text": objects.text("שלום, HD DATA ✓", t, i), "position": objects.position(32.0853, 34.7818, alt_m=20, fix_time=t, created=t, object_id=i),
            "telemetry": objects.telemetry(devtel.DT1(battery_pct=77), t, i), "file": objects.file("notes.txt", b"small binary file\0\xff", t, i),
            "voice IMBE": objects.voice_message(voice.Recording(voice.IMBE, tuple(bytes((7 * k + j) & 255 for j in range(11)) for k in range(5)), True), t, i),
            "voice Opus 8k": objects.voice_message(voice.Recording(voice.OPUS_8, tuple(bytes((5 * k + j) & 255 for j in range(20)) for k in range(5)), True), t, i)}
    v = {"envelope_version": 1, "wire_version": W.VERSION, "hdraw_version": rawif.VERSION,
         "objects": {k: o.pack().hex() for k, o in objs.items()}}
    # one transfer: the header of the first burst is lost, then two frames, then an answer
    data = objs["file"].pack() + bytes(range(256)) * 13                      # not a valid object: only the transport is shown
    tx, got = arq.Sender(A, B, data, 0xBEEF, 2), []
    rx = arq.Receiver(B, lambda k, b: got.append(b) or True, now=0.)
    lost_burst, lost_frames, lost_answer, now, log, n = {1}, {3: {5, 80}}, {5}, 1000., [], 0
    while (m := tx.next(now)) is not None:
        n += 1
        now += 10
        e = {"burst": show(m), "lost": n in lost_burst, "lost_frames": sorted(lost_frames.get(n, ()))}
        a = None if n in lost_burst else rx.on(arq.with_frames(m, m.frames.keys() - lost_frames.get(n, set())) if isinstance(m, W.Data) else m, now)
        if a:
            e |= {"answer": show(a), "answer_lost": n in lost_answer}
            if n not in lost_answer:
                tx.on_ack(a)
        log.append(e | {"sender_state": tx.state})
    assert got == [data] and tx.state == arq.DELIVERED
    v["transfer"] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "mcs": 2, "steps": log, "stats": tx.stats}
    frames = W.encode(W.Control(A, B, 0xBEEF, W.QUERY, 0, 0x12345678))

    class Tape:
        simulated, log = True, b""

        def write(self, b):
            self.log += b
    tape = Tape()
    h = rawif.RawHost(tape, first_burst=0)
    h.open()
    h.info = {"flags": rawif.CAP_SIMULATED | rawif.CAP_TX, "max_frames": 90}
    h.transmit(frames)
    v["hdraw"] = {"host_opens_and_sends_a_question": tape.log.hex(),
                  "tx_state_done": rawif.pack(rawif.TX_STATE, bytes.fromhex("0001 03 00 0001e240")).hex(),
                  "soft_values": [[-9, -7, -1, 0, 1, 7, 9, 3], rawif.soft_pack(np.array([-9, -7, -1, 0, 1, 7, 9, 3])).hex()]}
    return json.loads(json.dumps(v))


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n")
    print(OUT, OUT.stat().st_size, "bytes")
