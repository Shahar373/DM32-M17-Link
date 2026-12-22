#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Coexistence, both ways, with the repository's own M17 receiver (core C library behind sdr/m17link_sdr) (SIMULATION).
HD bursts into the M17 receiver, against the same receiver on random 4FSK; M17 calls and packets into the HD receiver. Output: results/coexist.json
Needs build/core/libm17link.so (cmake --build build --target m17link_core)."""
import json, sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
R = HERE.parents[1]
sys.path[:0] = [str(HERE), str(R / "sdr"), str(R / "host" / "sdk" / "python")]
from hdlab import hdproto as H, hdrx  # noqa: E402
from hdlab.wave import Wave, add_noise, modulate  # noqa: E402
from m17link_sdr import m17ref  # noqa: E402
from m17link_sdr.modem_rx import ModemReceiver  # noqa: E402

W = Wave("chip", 4800, 4, 2400, "rrc", .2, osr=10)
NF = 375                                                      # frames per run (15 s)
JOBS = ["random", "hd_voice_imbe", "hd_voice_amr", "hd_data1", "hd_data3", "hd_acks", "m17_stream", "m17_packets"]


def air(name, rng):
    if name == "random":
        return rng.choice([1., 3, -1, -3], NF * 192)
    if name.startswith("hd_voice"):
        c = 1 if name.endswith("imbe") else 2
        return H.voice_burst(0xAABBCC, 0x112233, c, rng.integers(0, 2, (NF, 176 if c == 1 else 190)).astype(np.uint8))
    if name.startswith("hd_data"):
        m = int(name[-1])
        return np.concatenate([H.data_burst(1, 2, 77 + b, m, b, {i: rng.bytes(H.MCS[m]) for i in range(88)}, {"block_frames": 88, "bytes": 88 * H.MCS[m]}, 2, 1)
                               for b in range(4)])
    if name == "hd_acks":
        return np.concatenate([H.ack_burst(1, 2, int(rng.integers(65536)), 1, b, set(rng.choice(88, 40, False).tolist())) for b in range(100)])
    lsf = m17ref.lsf(m17ref.callsign_encode("AB1CDE"), m17ref.callsign_encode("XY2Z"), 5 if name == "m17_stream" else 0)
    if name == "m17_stream":
        return m17ref.stream_transmission(lsf, rng.bytes(16 * NF), NF)
    return np.concatenate([m17ref.packet_transmission(lsf, b"\x05" + rng.bytes(200)) for _ in range(30)])


def m17_receive(z):
    ev, msg = [], []
    r = ModemReceiver(48000, 0.0, on_event=lambda d: ev.append(dict(d)), on_message=msg.append)
    for i in range(0, len(z), 4800):
        r.feed(z[i:i + 4800].astype(np.complex64))
    return ev, msg


def job(name):
    rng = np.random.default_rng(5)
    z = add_noise(np.concatenate([np.zeros(24000), modulate(air(name, rng), W), np.zeros(9600)]), 48000, 55, rng)
    ev, msg = m17_receive(z)
    hd = Counter(e["event"] for e in hdrx.Receiver().decode(z))
    return name, {"seconds": round(z.size / 48000, 1), "m17": {
        "sync_locks": sum(e["event"] == "sync" for e in ev), "lsf_crc_ok": sum(e["event"] == "lsf" and bool(e.get("crc_ok")) for e in ev),
        "voice_frames_trusted": sum(e["event"] == "stream" and bool(e.get("trusted")) for e in ev),
        "voice_frames_untrusted": sum(e["event"] == "stream" and not e.get("trusted") for e in ev),
        "packets_crc_ok": sum(e["event"] == "packet" and bool(e.get("crc_ok")) for e in ev), "messages": len(msg)}, "hd": dict(hd)}


if __name__ == "__main__":
    with Pool(4) as p:
        out = dict(p.imap(job, JOBS))
    (HERE / "results" / "coexist.json").write_text(json.dumps({"label": "SIMULATION", "cn0": 55, "runs": out}, indent=1))
    for k, v in out.items():
        print(k, v)
