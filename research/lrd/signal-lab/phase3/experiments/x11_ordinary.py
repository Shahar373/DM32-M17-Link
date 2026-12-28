# SPDX-License-Identifier: MIT
"""Does a long-range burst disturb the ordinary M17 receiver? FP3.1's own modem, framer and M17 receiver on this computer (tools/modem/softmodem_sweep.c, unchanged) hear a stream of
M17 packets; between them noise, or 50-symbol/s bursts at the level given. SIMULATION. M17LINK_FW_TREE=<prepared tree of 65a1c43> x11_ordinary.py [packets] -> ordinary.csv"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from sim import B, FORMATS, R, np, receive, run, save, show, spread, wave

TREE = Path(os.environ.get("M17LINK_FW_TREE", "."))
SRC = ["m17/m17_air.c", "m17/m17_rx.c", "m17/m17_engine.c", "m17/m17_bert.c", "m17/m17_packet.c", "m17/m17_frame.c", "air/air_framer.c", "fec/conv.c", "fec/golay.c", "air/air_softmodem.c"]
FP31 = Path(os.environ.get("M17LINK_FP31", TREE.parents[1] / "fp31" if len(TREE.parts) > 2 else "."))
EXE, MEAN = B.WORK / "sweep", 36000                      # ms between packets
MASK = (1 << 64) - 1


def build():
    c = TREE / "core"
    subprocess.run(["cc", "-std=gnu11", "-O2", "-w", "-DCONFIG_M17=1", "-DCONFIG_M17_PACKET=1", "-DCONFIG_M17_VOICE=1", *(f"-I{p}" for p in (c, c / "air", TREE / "hal", TREE / "drivers")), "-o", str(EXE),
                    str(FP31 / "tools/modem/softmodem_sweep.c"), *(str(c / s) for s in SRC), "-lm"], check=True)


def uniform(state):
    s = (state + 0x9E3779B97F4A7C15) & MASK
    z = (s ^ (s >> 30)) * 0xBF58476D1CE4E5B9 & MASK
    z = (z ^ (z >> 27)) * 0x94D049BB133111EB & MASK
    return np.float32(((((z ^ (z >> 31)) >> 16) & 0xffffffff) >> 8) + .5) / np.float32(16777216)


def job(a):
    kind, level, seed, n = a
    f = B.WORK / f"ord-{os.getpid()}.bin"
    args = [str(EXE), "packet", "60", "0", str(MEAN), "noise", str(n), str(seed)]
    subprocess.run([*args, "-w", str(f)], capture_output=True, check=True)
    b = bytearray(f.read_bytes())
    r, at, total, state = np.random.default_rng([seed, 11]), 0, 0, seed * 0x1000003 & MASK
    mean, spots = MEAN * 48, []
    # the stretches of noise: their length is the first number drawn behind each record
    rest = None
    for i in range(n):
        m = mean // 2 + int(np.float32(mean) * uniform(state))
        k = (total + m) // 6 - total // 6
        spots.append((at, k))
        total += m
        at += 2 * k + 13
        if rest is None:                                # length of a packet on the air: seen once, from a run of one
            one = subprocess.run([*args[:-2], "1", str(seed), "-w", str(f) + "1"], capture_output=True, check=True)
            del one
            rest = (Path(str(f) + "1").stat().st_size - 26) // 2 * 6 + 5
            Path(str(f) + "1").unlink()
            rest = 48000 // 20 + ((rest - m - 2400) // 10) * 10
        q = (total + rest) // 6 - total // 6
        total += rest
        at += 2 * q
        state = int.from_bytes(b[at:at + 8], "little")
        at += 13
    assert at == len(b)
    if kind == "LRD":
        for p, k in spots:
            f0 = int(r.choice([0, 1, 3]))
            sp = spread(r)
            t = B.tones(FORMATS, f0, r.integers(0, 2, FORMATS[f0][1] - 24).astype(np.uint8), int(r.integers(1, 1 << 24)), int(r.integers(256)))
            x = receive(R.Channel(level, **sp).apply(wave(t), r, .2, .02), None, r).astype("<i2")
            x = x[-k:] if x.size > k - 2400 else x
            e = k - int(r.integers(200, 2400))          # the burst ends 25 to 300 ms before the packet
            s = max(0, e - x.size)
            b[p + 2 * s:p + 2 * e] = x[x.size - (e - s):].tobytes()
    f.write_bytes(b)
    o = json.loads(subprocess.run([*args, "-r", str(f)], capture_output=True, text=True, check=True).stdout.splitlines()[-1])
    f.unlink()
    return o


if __name__ == "__main__":
    n, t0 = int(sys.argv[1]) if len(sys.argv) > 1 else 96, time.time()
    build()
    cases = [("noise", 0), *(("LRD", c) for c in (22, 30, 40, 50, 60, 80))]
    jobs = [(k, c, s, 6) for k, c in cases for s in range(1, n // 6 + 1)]
    o, rows = run(job, jobs, 1), []
    for k, c in cases:
        v = [x for j, x in zip(jobs, o) if j[:2] == (k, c)]
        t = {q: sum(x[q] for x in v) for q in ("sent", "lost", "right", "wrong", "false", "seconds", "locks", "rejects", "wild_runs")}
        rows.append(dict(between_packets=k, level_dbhz=c, packets=t["sent"], lost=t["lost"], wrong=t["wrong"], false_messages=t["false"], hours=t["seconds"] / 3600, modem_locks=t["locks"], frames_rejected=t["rejects"], modem_astray=t["wild_runs"]))
    save("ordinary", rows, t0)
    show(rows)
