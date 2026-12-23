#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""HD DATA against M17 packet mode, plain and with APL, on the same channels. SIMULATION. -> hddata/results/compare.json

Every method sees the same C/N0 trace; each frame is lost with the probability the research measured for that frame type on IQ samples
(DM32 receiver model). Turnaround 0.15 s everywhere.
  m17      M17 packets, each fragment sent once, no answer: what packet mode alone does. "Delivered" = every fragment arrived.
  m17x3    the same, three times over
  apl      APL as the SDK runs it (822-byte packets, 3 s answer timeout, 4 retries)
  apl_best APL with the packet size that did best here in hindsight
  hd1..3   HD DATA with the prototype's own state machines
Also: how well "static curve on a fading trace" agrees with the research's directly measured fading rows, and the whole stack (raw interface,
real coding, simulated radios) against the message-level model used here."""
import json
import random
import statistics as st
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "hddata"), str(ROOT / "host/sdk/python")]
from m17link import transport_model as TM  # noqa: E402
from m17link_hd import arq, objects, sim, voice  # noqa: E402
from m17link_hd import wire as W  # noqa: E402

TURN = .15
SIZES = {"position": 26, "text 100 B": 110, "text 1000 B": 1010, "voice 5 s IMBE": voice.IMBE.size(5), "voice 10 s Opus 8k": voice.OPUS_8.size(10), "file 20 kB": 20000}
LINKS = {"60": (60, 0), "56": (56, 0), "50": (50, 0), "48": (48, 0), "47": (47, 0), "46": (46, 0), "45": (45, 0),
         "60 fading": (60, 4), "56 fading": (56, 4), "52 fading": (52, 4), "48 fading": (48, 4)}
RUNS = 60


def lost(kind, trace, t, g):
    return g.random() < sim.frame_loss(kind, trace.cn0(t))


def hd(n, mcs, trace, g):
    data = bytes(n)
    tx, got = arq.Sender(1, 2, data, 1, mcs), []
    rx = arq.Receiver(2, lambda k, b: got.append(b) or True, now=-1000.)
    t = air = 0.
    while (m := tx.next(t)) is not None:
        f = getattr(m, "frames", {})
        t0, t = t + TURN, t + TURN + W.air_s(2 + len(f))
        air += t - t0
        a = None
        if not lost("header_x2", trace, t0 + .08, g):
            ok = {i for k, i in enumerate(sorted(f)) if not lost(f"mcs{mcs}", trace, t0 + .12 + .04 * (k + 1), g)}
            a = rx.on(arq.with_frames(m, ok) if f else m, t)
        t0, t1 = t + TURN, t + TURN + W.air_s(2)
        if a is not None:
            air += t1 - t0
        if a is not None and not lost("header_x2", trace, t0 + .08, g):
            t = t1
            tx.on_ack(a, t0)
        else:
            t = t1 + .25 + tx.wait_s()
    assert len(got) <= 1 and (tx.state != arq.DELIVERED or got) and (tx.state != arq.INTERRUPTED or not got)
    return tx.state == arq.DELIVERED, t, air, len(got)


def packet(nbytes, trace, t, g):
    """One M17 packet -> (arrived, end, seconds on air)."""
    n, a = TM.frames("packet", nbytes), TM.air("packet", nbytes)
    t0 = t + TURN
    ok = not lost("m17_lsf", trace, t0 + .08, g)
    for k in range(n):
        ok = ok and not lost("m17_packet", trace, t0 + .12 + .04 * k, g)
    return ok, t0 + a, a


def m17(n, repeats, trace, g):
    sizes, t, air, have = TM.fragment_sizes(n, "packet", 822), 0., 0., set()
    for _ in range(repeats):
        for i, s in enumerate(sizes):
            ok, t, a = packet(s, trace, t, g)
            air += a
            if ok:
                have.add(i)
    return len(have) == len(sizes), t, air, int(len(have) == len(sizes))


def apl(n, mtu, trace, g, timeout=3.0, retries=4):
    """apl.Endpoint: every fragment missing in the last bitmap, then wait; silence -> QUERY, 4 of them for the whole message."""
    sizes = TM.fragment_sizes(n, "packet", mtu)
    have, t, air, pending, used = set(), 0., 0., list(range(len(sizes))), 0
    while True:
        for i in pending:
            ok, t, a = packet(sizes[i], trace, t, g)
            air += a
            if ok:
                have.add(i)
        asked = ok
        while True:
            if asked:
                ok, t1, a = packet(TM.ACK_BYTES, trace, t, g)
                air += a
                if ok:
                    t = t1
                    break
            t += timeout
            if used >= retries:
                return False, t, air, int(len(have) == len(sizes))
            used += 1
            asked, t, a = packet(TM.QUERY_BYTES, trace, t, g)
            air += a
        pending = [i for i in range(len(sizes)) if i not in have]
        if not pending:
            return True, t, air, 1


def job(a):
    what, n, link, how = a
    cn0, dop = LINKS[link]
    rows = []
    for s in range(RUNS):
        trace, g = sim.Trace(cn0, dop, seed=s), random.Random(9000 + s)
        rows.append(hd(n, int(how[2]), trace, g) if how[:2] == "hd" else m17(n, 3 if how == "m17x3" else 1, trace, g) if how[:3] == "m17" else
                    apl(n, int(how[4:]), trace, g))
    ok = [r for r in rows if r[0]]
    arrived = sum(r[3] for r in rows)
    return {"what": what, "bytes": n, "link": link, "how": how, "confirmed" if how[0] != "m" else "arrived": round(len(ok) / RUNS, 3), "really_arrived": round(arrived / RUNS, 3),
            "time_s": round(st.fmean(r[1] for r in ok), 2) if ok else None, "p90_s": round(sorted(r[1] for r in ok)[int(.9 * (len(ok) - 1))], 2) if ok else None,
            "air_s": round(st.fmean(r[2] for r in rows), 2), "bps": round(8 * n / st.fmean(r[1] for r in ok)) if ok else 0}


def stack(a):
    link, n, seed = a
    w = sim.World(sim.Trace(*LINKS[link], seed=seed), seed)
    s, r = w.station(11), w.station(22)
    w.run(100)
    t0 = w.now
    s.send(22, objects.Object(objects.FILE, 1, 0, objects.file("f", bytes(n - 20)).body))
    w.settle(s, r)
    t = s.transfers()[0]
    return link, n, t["state"] == "DELIVERED", w.now - t0


def fade_check(a):
    name, r = a
    g, n, k = random.Random(1), 20000, 0
    for s in range(20):
        tr = sim.Trace(r["cn0"], r["doppler"], seed=100 + s)
        k += sum(lost(name, tr, i * .04, g) for i in range(n // 20))
    return {"frame": name, "cn0": r["cn0"], "doppler": r["doppler"], "measured": r["fer"], "trace_model": round(k / n, 4)}


def main():
    hows = ["m17", "m17x3", *(f"apl {m}" for m in TM.PACKET_MTUS), "hd1", "hd2", "hd3"]
    jobs = [(w, n, k, h) for w, n in SIZES.items() for k in LINKS for h in hows]
    fer = [x for x in json.loads(sim.FER.read_text())["rows"] if x["doppler"] in (4, 40) and x["frame"] in ("mcs1", "mcs3", "m17_packet")]
    st_jobs = [(k, n, s) for k in ("56", "47", "56 fading") for n in (110, 5000) for s in range(20)]
    with Pool() as p:
        rows = p.map(job, jobs, chunksize=4)
        checks = p.map(fade_check, [(x["frame"], x) for x in fer], chunksize=2)
        full = p.map(stack, st_jobs, chunksize=4)
        model = p.map(job, [("check", n, k, "hd3") for k in ("56", "47", "56 fading") for n in (110, 5000)])
    out = []
    for w in SIZES:
        for k in LINKS:
            r = {x["how"]: x for x in rows if x["what"] == w and x["link"] == k}
            best = max((v for h, v in r.items() if h[:3] == "apl"), key=lambda x: (round(x["confirmed"], 1), -(x["time_s"] or 1e9)))
            out += [r["m17"], r["m17x3"], r["apl 822"] | {"how": "apl"}, best | {"how": "apl_best", "mtu": int(best["how"][4:])}, r["hd1"], r["hd2"], r["hd3"]]
    cross = []
    for m in model:
        f = [x for x in full if x[0] == m["link"] and x[1] == m["bytes"]]
        d = [x[3] for x in f if x[2]]
        cross.append({"link": m["link"], "bytes": m["bytes"], "stack_delivered": sum(x[2] for x in f) / len(f), "stack_time_s": round(st.fmean(d), 2),
                      "model_delivered": m["confirmed"], "model_time_s": m["time_s"]})
    res = {"label": "SIMULATION", "runs": RUNS, "turnaround_s": TURN, "rows": out, "whole_stack": cross, "fading_model_check": checks}
    p = ROOT / "hddata/results/compare.json"
    p.write_text("{" + ",\n".join(f'"{k}": ' + ("[\n" + ",\n".join(json.dumps(x) for x in v) + "]" if isinstance(v, list) else json.dumps(v)) for k, v in res.items()) + "}\n")
    for w in SIZES:
        print(f"\n{w}: confirmed share / mean seconds (m17: arrived share)")
        for k in LINKS:
            print(f"  {k:10}", "  ".join(f"{x['how']} {x.get('confirmed', x.get('arrived')):.2f}/{x['time_s'] or 0:<6}" for x in out if x["what"] == w and x["link"] == k))
    print("\nwhole stack:", *cross, "\nfading:", *checks, sep="\n")


if __name__ == "__main__":
    main()
