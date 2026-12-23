#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What the laboratory firmware's receive chain costs, step by step. PROXY: instructions of the same C code (-O2) on an emulated ARM soft-float processor,
and an ESTIMATE of the DM-32's time from them, scaled as research/m17link-hd-voice-data/RESOURCE_BUDGET.md does (15 to 19 ns per instruction, from Codec 2's
time on a radio). It is not a DM-32 time: flash wait states, interrupts and other tasks are not in it.

A step is 20 ms of signal (two 10 ms capture blocks and one audio block), or one step of the offline self-test. Standard M17's own Codec 2 decoder
is RadioFoundry's and is not in the first rows. The rows "sending" are the parts of an HD transmission that M17's does not have.

  python tools/fp3/cost_proxy.py --tree firmware/_work/pr --out docs/fp3/data/cost_proxy.json     (needs gcc-arm-linux-gnueabi and qemu-user)"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/fp3")]
import conftest  # noqa: E402,F401
import numpy as np  # noqa: E402

NS = (15, 19)


def signals():
    from air import HD, M17, speech
    from hdlab import native as N
    from hdlab import pipe as P
    from m17link_hd import wire as W
    from radio import signal
    bits, _ = P.imbe(speech(1.2))
    g = np.random.default_rng(1)

    def data(mcs, k=20):
        n = W.MCS[mcs]
        return W.Data(9, 5, 1, mcs, 0, k, k * n, 7, {i: g.bytes(n) for i in range(k)})
    off = np.full(160 * 40, 0, np.int16) + (g.normal(0, 3000, 160 * 40)).astype(np.int16)
    voice = P.tap(signal((N.burst(5, 9, bits[:22 * 25]), HD)))
    m17 = P.tap(signal((P.m17(5, 9, g.bytes(16 * 25)), M17)))
    out = {"noise, standard M17 only": (0, off), "noise, HD voice and data on": (2, off), "standard M17 call, M17 only": (0, m17), "standard M17 call, HD on": (2, m17),
           "HD voice call (with IMBE)": (2, voice)}
    pcm = (np.asarray(speech(2.4)) * 1).astype(np.int16)
    out.update({"sending: IMBE encoder, 20 ms": (4, pcm), "sending: a voice frame's channel code, every 40 ms": (5, pcm), "sending: a data frame's channel code": (6, pcm)})
    out.update({f"HD DATA, rate {m}": (2, P.tap(signal(data(m)))) for m in (1, 2, 3)})
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--tree", type=Path, default=ROOT / "firmware/_work/pr")
    a.add_argument("--out", required=True)
    a.add_argument("--only", default="", help="cases whose name contains this")
    a = a.parse_args()
    t, c, n = a.tree, a.tree / "core", ROOT / "research/m17link-hd-voice-data/native"
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        on = ["M17HD_HOST_PIPE=1", "M17L_MSGR_TEXT=160u"] + [f"CONFIG_{x}=1" for x in ("M17", "M17_PACKET", "M17_VOICE", "AIR", "IMBE", "MBE", "DMR", "M17LINK_HD_RX", "M17LINK_HD_BENCH",
                                                                                   "M17LINK_HD_DATA", "M17LINK_HD_SELF")]
        src = [n / "hd_pipe.c", n / "hd_tx.c", *(c / f"m17hd/m17hd_{x}.c" for x in ("code", "rx", "air", "voice", "bench", "data", "raw", "frame", "self")), c / "m17link/kiss.c",
               *(c / f"m17/m17_{x}.c" for x in ("air", "bert", "engine", "frame", "packet", "rx")), c / "air/air_framer.c", c / "air/air_softmodem.c",
               *sorted((c / "fec").glob("*.c")), *sorted((c / "mbe").glob("imbe_*.c")), *sorted((c / "mbe").glob("mbe_*.c")), Path(__file__).with_name("cost_main.c")]
        exe = d / "chain"
        subprocess.run(["arm-linux-gnueabi-gcc", "-static", "-O2", "-std=gnu11", "-w", "-mthumb", "-march=armv7-a", "-mfloat-abi=soft", *("-D" + x for x in on), "-DCONFIG_P25=0",
                        "-DCONFIG_NXDN=0", "-include", "config.h", *(f"-I{x}" for x in (n, c, c / "m17hd", c / "m17", t / "hal", t / "third_party/c2fx/include")), *map(str, src),
                        "-lm", "-o", str(exe)], check=True)
        subprocess.run(["cc", "-O2", str(Path(__file__).with_name("cost_count.c")), "-o", str(d / "count")], check=True)
        nm = subprocess.run(["arm-linux-gnueabi-nm", str(exe)], capture_output=True, text=True, check=True).stdout
        mark = hex(int(next(x for x in nm.splitlines() if x.endswith(" step_mark")).split()[0], 16) & ~1)

        def one(job):
            name, (mode, x) = job
            tag = d / str(abs(hash(name)))
            np.asarray(x, np.int16).tofile(tag)
            os.mkfifo(f"{tag}.log")
            cnt = subprocess.Popen(f"{d}/count {mark} < {tag}.log", shell=True, stdout=subprocess.PIPE, text=True)
            r = subprocess.run(["qemu-arm", "-one-insn-per-tb", "-d", "exec,nochain", "-D", f"{tag}.log", str(exe), str(mode), str(tag)], capture_output=True)
            assert r.returncode == 0, (name, r)
            text = cnt.communicate()[0].split()
            v, top = [int(q) for q in text if "=" not in q][2 if mode > 4 else 1:], dict(q.split("=") for q in text if "=" in q)
            busy = sorted(v)[len(v) // 4:] if mode < 3 else v
            row = {"case": name, "steps": len(v), "median": int(np.median(busy)), "mean": int(np.mean(busy)), "most": max(v), "most_at_step": v.index(max(v)),
                   "most_functions": {k: int(n) for k, n in top.items()}}
            return {**row, "estimate_ms_median": [round(row["median"] * q * 1e-6, 1) for q in NS], "estimate_ms_most": [round(row["most"] * q * 1e-6, 1) for q in NS]}
        jobs = [*signals().items(), ("offline self-test, one step", (3, np.zeros(1)))]
        jobs = [j for j in jobs if a.only in j[0]]
        with ThreadPoolExecutor(3) as ex:
            rows = list(ex.map(one, jobs))
    for r in rows:
        print(r)
    Path(a.out).write_text(json.dumps({"label": "PROXY and ESTIMATE, never a DM-32 time", "ns_per_instruction": NS, "step": "20 ms of signal, or one step of the self-test",
                                       "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
