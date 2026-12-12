#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Accelerated soak, fuzz and performance runs on the host. SIMULATION only: no radio, no RF, no hardware.

Every figure this prints is a host or simulation figure. None of it is a measurement of the DM-32UV.

  soak.py [--hours 24] [--iq-minutes 60] [--fuzz 200000] [--json report.json] [--quick]

Phases
  apl        the application-layer protocol over a simulated M17 packet channel (loss, duplicates, corruption),
             time-compressed: --hours of simulated channel time. Every delivered message is compared with what was
             sent. Each simulated hour the link is torn down and re-opened (reconnection). Memory (RSS, Python
             heap via tracemalloc), threads and partial-message storage are sampled every hour to look for leaks.
             Reports packet goodput (packet payload bytes per second of air time) and application goodput
             (application bytes per second of air time, after headers, ACKs and retransmissions).
  saturate   floods a small bearer queue; it must refuse with "queue full" and keep working afterwards.
  fuzz       random and mutated input to the APL datagram parser, the IPv4/UDP parser and reassembler, the KISS
             decoder and the receiver (noise): no exception escapes, no trusted output from noise.
  iq         --iq-minutes of synthetic IQ (48 kS/s) streamed through the receiver in blocks, never stored: every
             packet decoded, CPU time and RSS sampled.
  voice      a long Codec 2 3200 voice stream: no frame-number gaps, every frame trusted; Codec 2 decode time per
             frame against the 40 ms frame period (when Codec 2 loads).
  modes      packet, data stream, voice, voice+data, BERT and packet again, back to back in one capture: each
             transmission classified correctly.
"""
from __future__ import annotations

import argparse
import array
import ctypes as C
import gc
import json
import os
import pathlib
import random
import resource
import sys
import threading
import time
import tracemalloc
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "tools/analyzer")]

import numpy as np  # noqa: E402

from m17link import apl as A  # noqa: E402
from m17link import bearer as B  # noqa: E402
from m17link import core  # noqa: E402
from m17link import ipnet as IP  # noqa: E402
from m17link import kiss as K  # noqa: E402


def rss_kb() -> int:
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return 0


def cpu_s() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


# ---- APL soak ---------------------------------------------------------------------------------------------------
def phase_apl(hours: float, seed: int = 1, scale: float = 4000.0) -> dict:
    rng = random.Random(seed)
    ch = B.SimChannel(loss=0.05, duplicate=0.02, corrupt=0.02, bps=4800.0, overhead_s=0.12, seed=seed)
    sim_s_target = hours * 3600.0
    air_s = 0.0
    hour_samples = []
    sent = delivered = failed = resumed = mismatches = unconfirmed = reconnects = lost_after_ack = 0
    app_bytes = pkt_payload = 0
    tracemalloc.start()
    t0, c0 = time.monotonic(), cpu_s()
    rss0 = None
    next_hour = 3600.0
    threads0 = threading.active_count()

    def make():
        x, y = B.SimBearer.pair("N0CALL", "AB1CD", ch, time_scale=scale, tx_queue=64)
        x.open(), y.open()
        ea = A.Endpoint(x, "N0CALL", ack_timeout=0.05, max_retries=6, seed=rng.randrange(1 << 30))
        eb = A.Endpoint(y, "AB1CD", ack_timeout=0.05, max_retries=6, seed=rng.randrange(1 << 30))
        return x, y, ea, eb

    def air(e: A.Endpoint) -> float:
        return e.stats.wire_packets_sent * ch.overhead_s + 8 * e.stats.wire_bytes_sent / ch.bps

    x, y, ea, eb = make()
    acc_air = 0.0
    try:
        while acc_air + air(ea) + air(eb) < sim_s_target:
            n = rng.choice([0, 1, 20, 200, 821, 822, 823, 2000, 5000, 20000])
            data = rng.randbytes(n)
            confirmed = rng.random() < 0.8
            m = ea.send("AB1CD", data, confirmed=confirmed, repeats=1 if confirmed else 2)
            sent += 1
            m.wait(30)
            if m.state == A.MsgState.FAILED:
                r = ea.resume(m)
                resumed += 1
                r.wait(30)
                m = r
            if m.state == A.MsgState.DELIVERED:
                delivered += 1
                app_bytes += n
            elif m.state == A.MsgState.SENT_UNCONFIRMED:
                unconfirmed += 1
            else:
                failed += 1
            # collect what arrived: wait for this message (it may trail its ACK by a moment), then drain
            want = m.state in (A.MsgState.DELIVERED, A.MsgState.SENT_UNCONFIRMED)
            deadline = time.monotonic() + (1.0 if want else 0.0)
            seen_it = False
            while True:
                got = eb.receive(0.05 if want and not seen_it else 0)
                if got is None:
                    if seen_it or not want or time.monotonic() > deadline:
                        break
                    continue
                if got.msg_id == m.id:
                    seen_it = True
                    if zlib.crc32(got.data) != m.crc:
                        mismatches += 1
                    if m.state == A.MsgState.SENT_UNCONFIRMED:
                        app_bytes += len(got.data)
            if m.state == A.MsgState.DELIVERED and not seen_it:
                lost_after_ack += 1
            now_sim = acc_air + air(ea) + air(eb)
            if now_sim >= next_hour:
                # reconnection: tear the link down and bring it back, as after a cable or TNC restart
                acc_air += air(ea) + air(eb)
                pkt_payload += ea.stats.wire_bytes_sent + eb.stats.wire_bytes_sent
                for o in (ea, eb, x, y):
                    o.close()
                reconnects += 1
                x, y, ea, eb = make()
                gc.collect()
                cur, peak = tracemalloc.get_traced_memory()
                if rss0 is None:
                    rss0 = rss_kb()
                hour_samples.append({"sim_hour": round(next_hour / 3600), "rss_kb": rss_kb(), "py_heap_kb": cur // 1024,
                                     "threads": threading.active_count(), "sent": sent})
                next_hour += 3600.0
    finally:
        acc_air += air(ea) + air(eb)
        pkt_payload += ea.stats.wire_bytes_sent + eb.stats.wire_bytes_sent
        storage = eb.storage()
        for o in (ea, eb, x, y):
            o.close()
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    wall, cpu = time.monotonic() - t0, cpu_s() - c0
    heap = [h["py_heap_kb"] for h in hour_samples]
    rss = [h["rss_kb"] for h in hour_samples]
    later = heap[len(heap) // 2:] if len(heap) >= 4 else heap
    return {
        "simulated_air_hours": round(acc_air / 3600, 2), "wall_s": round(wall, 1), "cpu_s": round(cpu, 1),
        "channel": {"loss": ch.loss, "duplicate": ch.duplicate, "corrupt": ch.corrupt, "bps": ch.bps,
                    "overhead_s": ch.overhead_s},
        "messages": {"sent": sent, "delivered": delivered, "sent_unconfirmed": unconfirmed, "failed": failed,
                     "resumed": resumed, "content_mismatches": mismatches,
                     "acked_but_not_delivered": lost_after_ack},
        "reconnects": reconnects,
        "wire_bytes_both_directions": pkt_payload,
        "packet_goodput_bps": round(8 * pkt_payload / acc_air, 1) if acc_air else None,
        "application_goodput_bps": round(8 * app_bytes / acc_air, 1) if acc_air else None,
        "memory": {"rss_first_hour_kb": rss0, "rss_last_kb": rss[-1] if rss else None,
                   "py_heap_kb_per_hour": heap, "py_heap_growth_second_half_kb": (max(later) - min(later)) if later else 0,
                   "py_heap_peak_kb": peak // 1024, "threads_start": threads0,
                   "threads_max": max([h["threads"] for h in hour_samples], default=threading.active_count()),
                   "partials_left": storage},
        "hourly": hour_samples,
        "pass": mismatches == 0 and failed == 0 and lost_after_ack == 0 and (not later or max(later) - min(later) < 2048)
                and max([h["threads"] for h in hour_samples], default=0) <= threads0 + 8,
    }


# ---- queue saturation ---------------------------------------------------------------------------------------------
def phase_saturate() -> dict:
    x, y = B.SimBearer.pair("N0CALL", "AB1CD", B.SimChannel(bps=4800, overhead_s=0.12), time_scale=50, tx_queue=4)
    x.open(), y.open()
    refused = accepted = 0
    try:
        for _ in range(200):
            try:
                x.submit("AB1CD", bytes(800))
                accepted += 1
            except B.BearerError as e:
                if "full" in str(e).lower():
                    refused += 1
                else:
                    raise
        time.sleep(0.2)
        deadline = time.monotonic() + 30
        while x.stats.depth and time.monotonic() < deadline:
            time.sleep(0.05)
        # still works afterwards
        time.sleep(1.0)
        t = None
        for _ in range(100):
            try:
                t = x.submit("AB1CD", b"after")
                break
            except B.BearerError:
                time.sleep(0.1)
        ok_after = t is not None and t.wait(20) and t.state == B.TransferState.SENT
        got = []
        while (d := y.receive(0.5)) is not None:
            got.append(d.payload)
        return {"queue_limit": 4, "accepted": accepted, "refused_queue_full": refused,
                "works_afterwards": bool(ok_after), "after_delivered": b"after" in got,
                "pass": refused > 0 and bool(ok_after) and b"after" in got}
    finally:
        x.close(), y.close()


# ---- fuzz ---------------------------------------------------------------------------------------------------------
def phase_fuzz(n: int, seed: int = 2) -> dict:
    rng = random.Random(seed)
    out = {}
    # APL datagram parser: random and mutated valid datagrams
    x, y = B.SimBearer.pair("N0CALL", "AB1CD")
    x.open(), y.open()
    ea, eb = A.Endpoint(x, "N0CALL", seed=1), A.Endpoint(y, "AB1CD", seed=2)
    good = []
    cap = []
    y.on_receive(lambda d: cap.append(d.payload))
    m = ea.send("AB1CD", rng.randbytes(3000))
    m.wait(5)
    good = cap[:] or [b"\x10"]
    errors = 0
    t0 = time.monotonic()
    for i in range(n):
        if i % 2:
            p = bytearray(rng.choice(good))
            for _ in range(rng.randint(1, 6)):
                if p:
                    p[rng.randrange(len(p))] = rng.randrange(256)
            if rng.random() < 0.2:
                p = p[: rng.randrange(len(p) + 1)]
            p = bytes(p)
        else:
            p = rng.randbytes(rng.randint(0, 900))
        try:
            eb._on_datagram(B.Datagram("FUZZ", "AB1CD", p, B.Protocol.SIMULATION, time.time(), {}))
        except Exception:  # noqa: BLE001 - counting escapes is the point
            errors += 1
    st = eb.storage()
    out["apl"] = {"inputs": n, "exceptions": errors, "malformed_counted": eb.stats.malformed,
                  "partials_after": st, "s": round(time.monotonic() - t0, 1),
                  "pass": errors == 0 and st["partials"] <= eb.max_partials and st["partial_bytes"] <= eb.max_partial_bytes}
    for o in (ea, eb, x, y):
        o.close()
    # IPv4/UDP parse and reassembly
    errors = parsed = 0
    r = IP.Reassembler()
    base = IP.IPv4("10.1.2.3", "10.4.5.6", IP.PROTO_UDP, IP.udp_pack("10.1.2.3", "10.4.5.6", 1, 2, bytes(3000)), 7)
    frags = [f.pack() for f in IP.fragment(base, 822)]
    for i in range(n):
        p = bytearray(rng.choice(frags)) if i % 2 else bytearray(rng.randbytes(rng.randint(0, 900)))
        for _ in range(rng.randint(0, 4)):
            if p:
                p[rng.randrange(len(p))] = rng.randrange(256)
        try:
            pkt = IP.IPv4.parse(bytes(p))
        except ValueError:
            continue
        except Exception:  # noqa: BLE001
            errors += 1
            continue
        parsed += 1
        try:
            done = r.add(pkt)
            if done is not None and done.proto == IP.PROTO_UDP:
                try:
                    IP.udp_parse(done.src, done.dst, done.payload)
                except ValueError:
                    pass
        except Exception:  # noqa: BLE001
            errors += 1
    out["ipv4"] = {"inputs": n, "parsed": parsed, "exceptions": errors, "pending_after": len(r._p), "pending_bytes": r.bytes, "pass": errors == 0 and len(r._p) <= r.max_pending and r.bytes <= r.max_bytes}
    # KISS decoder
    dec = K.Decoder()
    errors = frames = 0
    valid = K.encode(1, 0, rng.randbytes(300)) + K.encode(0, 0x06, b"")
    for i in range(n // 10):
        chunk = bytearray(valid if i % 2 else rng.randbytes(rng.randint(0, 600)))
        for _ in range(rng.randint(0, 3)):
            if chunk:
                chunk[rng.randrange(len(chunk))] = rng.choice([0xC0, 0xDB, 0xDC, 0xDD, rng.randrange(256)])
        try:
            frames += len(dec.feed(bytes(chunk)))
        except Exception:  # noqa: BLE001
            errors += 1
    out["kiss"] = {"inputs": n // 10, "frames": frames, "exceptions": errors, "pass": errors == 0}
    # receiver on noise: nothing trusted, no packet CRC pass
    ev = {"trusted": 0, "packets_ok": 0}

    def on(d, _e):
        if d.get("event") == "stream" and d.get("trusted"):
            ev["trusted"] += 1
        if d.get("event") == "packet" and d.get("crc_ok"):
            ev["packets_ok"] += 1
    rx = core.Receiver(48000.0, on_event=on)
    g = np.random.default_rng(seed)
    secs = 600
    for _ in range(secs):
        rx.feed(array.array("f", (g.normal(0, 1500, 48000)).astype(np.float32).tobytes()))
    rx.flush()
    c = rx.counters()
    out["noise"] = {"seconds": secs, "syncs": c["syncs_acquired"], "trusted_stream_frames": ev["trusted"],
                    "packets_crc_ok": ev["packets_ok"], "pass": ev["trusted"] == 0 and ev["packets_ok"] == 0}
    out["pass"] = all(v["pass"] for v in out.values() if isinstance(v, dict))
    return out


# ---- long IQ replay ----------------------------------------------------------------------------------------------
def phase_iq(minutes: float, seed: int = 3) -> dict:
    fs = 48000.0
    g = np.random.default_rng(seed)
    lsf = core.lsf_bytes(core.addr_encode("@ALL"), core.addr_encode("N0CALL"), 0x02)
    bursts = []
    for i in range(8):
        bb = core.synth_packet_baseband(lsf, b"\x05" + f"soak {i}".encode() + b"\x00")
        n = len(bb)
        iq = (C.c_float * (2 * n))()
        ph = C.c_double(0)
        core.lib.m17_fm_iq((C.c_float * n)(*bb), n, fs, 0.0, C.byref(ph), iq)
        bursts.append(np.frombuffer(iq, np.float32).copy())
    got = []
    rx = core.IqReceiver(fs, 0.0, on_event=lambda d, _e: got.append(d["data"]) if d.get("event") == "packet"
                         and d.get("crc_ok") else None)
    total = int(minutes * 60 * fs)
    done = expected = 0
    t0, c0, rss_start = time.monotonic(), cpu_s(), rss_kb()
    rss_samples = []
    k = 0
    while done < total:
        b = bursts[k % len(bursts)]
        gap = np.zeros(2 * int(fs * 2.0), np.float32)            # 2 s between bursts
        block = np.concatenate([b, gap])
        block += g.normal(0, 0.05, len(block)).astype(np.float32)  # CNR well above threshold
        rx.feed(array.array("f", block.tobytes()))
        done += len(block) // 2
        expected += 1
        k += 1
        if k % 200 == 0:
            rss_samples.append(rss_kb())
    rx.flush()
    wall, cpu = time.monotonic() - t0, cpu_s() - c0
    ok = len(got) == expected
    return {"input": f"{minutes:.0f} min synthetic FM IQ at 48 kS/s (+noise), streamed, never stored",
            "packets_expected": expected, "packets_decoded": len(got), "cpu_s": round(cpu, 1),
            "real_time_factor": round(minutes * 60 / cpu, 1) if cpu else None, "wall_s": round(wall, 1),
            "rss_start_kb": rss_start, "rss_max_kb": max(rss_samples + [rss_kb()]), "rss_end_kb": rss_kb(),
            "pass": ok and (max(rss_samples + [rss_kb()]) - rss_start) < 32 * 1024}


# ---- voice continuity ----------------------------------------------------------------------------------------------
def phase_voice(seconds: float = 600, seed: int = 4) -> dict:
    import m17analyze as AZ
    frames = int(seconds / 0.04)
    lsf = core.lsf_bytes(core.addr_encode("@ALL"), core.addr_encode("N0CALL"), 0x05)   # stream, voice 3200
    rng = np.random.default_rng(seed)
    pay = bytes(rng.integers(0, 256, 16 * frames, dtype=np.uint8))
    bb = core.synth_stream_baseband(lsf, pay, frames)
    ev = []
    rx = core.Receiver(48000.0, on_event=lambda d, _e: ev.append(d) if d.get("event") == "stream" else None)
    c0 = cpu_s()
    rx.feed(bb)
    rx.flush()
    dec_cpu = cpu_s() - c0
    fns = [d["fn"] & 0x7FFF for d in ev]
    gaps = sum(1 for a, b in zip(fns, fns[1:]) if b != (a + 1) & 0x7FFF)
    trusted = sum(1 for d in ev if d.get("trusted"))
    payload_ok = b"".join(bytes.fromhex(d["payload"]) for d in ev) == pay
    v = AZ.Voice()
    codec = None
    if v.ok:
        sample = [bytes.fromhex(d["payload"]) for d in ev[:1500]]
        c1 = cpu_s()
        pcm = v.decode(sample, 3200)
        dt = cpu_s() - c1
        codec = {"frames": len(sample), "pcm_bytes": len(pcm), "ms_per_40ms_frame": round(1000 * dt / len(sample), 3),
                 "budget_ms": 40.0}
    return {"seconds": seconds, "frames_sent": frames, "frames_received": len(ev), "fn_gaps": gaps,
            "trusted": trusted, "payload_identical": payload_ok, "decode_cpu_s": round(dec_cpu, 2),
            "codec2_3200_host": codec or "Codec 2 not loadable here: audio decode not timed",
            "pass": len(ev) == frames and gaps == 0 and trusted == frames and payload_ok}


# ---- mode transitions ----------------------------------------------------------------------------------------------
def phase_modes(tmp: pathlib.Path) -> dict:
    import m17analyze as AZ
    src, dst = core.addr_encode("N0CALL"), core.addr_encode("@ALL")
    rng = np.random.default_rng(5)
    gap = array.array("f", bytes(4 * 48000))
    seq = []
    parts = []

    def stream(dtype, n=25):
        lsf = core.lsf_bytes(dst, src, dtype)
        return core.synth_stream_baseband(lsf, bytes(rng.integers(0, 256, 16 * n, dtype=np.uint8)), n)
    plan = [("packet", lambda: core.synth_packet_baseband(core.lsf_bytes(dst, src, 0x02), b"\x05one\x00")),
            ("data stream", lambda: stream(0x03)), ("voice 3200", lambda: stream(0x05)),
            ("voice+data 1600", lambda: stream(0x07)), ("packet", lambda: core.synth_packet_baseband(
                core.lsf_bytes(dst, src, 0x02), b"\x05two\x00")), ("data stream", lambda: stream(0x03, 5))]
    for name, fn in plan:
        parts += [fn(), gap]
        seq.append(name)
    path = tmp / "modes.f32"
    with open(path, "wb") as f:
        for p in parts:
            f.write(p.tobytes())
    r = AZ.analyze(path, datatype="rf32_le", rate=48000.0)
    got = [t["mode"] for t in r["transmissions"]]
    return {"sequence": seq, "classified": got, "pass": got == seq}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=float, default=24.0, help="simulated channel hours for the APL soak")
    ap.add_argument("--iq-minutes", type=float, default=60.0)
    ap.add_argument("--voice-seconds", type=float, default=600.0)
    ap.add_argument("--fuzz", type=int, default=200_000)
    ap.add_argument("--json")
    ap.add_argument("--quick", action="store_true", help="small sizes, for CI")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args(argv)
    if a.quick:
        a.hours, a.iq_minutes, a.voice_seconds, a.fuzz = 1.0, 2.0, 30.0, 5000
    import tempfile
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="m17soak-"))
    phases = {"apl": lambda: phase_apl(a.hours), "saturate": phase_saturate, "fuzz": lambda: phase_fuzz(a.fuzz),
              "iq": lambda: phase_iq(a.iq_minutes), "voice": lambda: phase_voice(a.voice_seconds),
              "modes": lambda: phase_modes(tmp)}
    rep = {"label": "SIMULATION / host only: no radio, no RF. Not hardware measurements.",
           "host": {"python": sys.version.split()[0], "cpus": os.cpu_count()}, "phases": {}}
    for name, fn in phases.items():
        if a.only and name not in a.only:
            continue
        t = time.monotonic()
        try:
            res = fn()
        except Exception as e:  # noqa: BLE001 - reported as a failure
            res = {"pass": False, "error": f"{type(e).__name__}: {e}"}
        res["phase_wall_s"] = round(time.monotonic() - t, 1)
        rep["phases"][name] = res
        print(f"{name}: {'PASS' if res.get('pass') else 'FAIL'}  ({res['phase_wall_s']} s)", flush=True)
    rep["pass"] = all(p.get("pass") for p in rep["phases"].values())
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps(rep, indent=1, default=str) if not a.json else f"report: {a.json}")
    return 0 if rep["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
