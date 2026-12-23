#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The combined M17 + HD receive mode with overlay 1703 alone, against the HD-only workaround it replaced. HOST, SYNTHETIC, no radio.

    firmware/scripts/build_profiles.sh --prepare
    python tools/modem/offset_study_hd.py                       # about a minute; needs numpy, scipy and the history of the HD branch
    python tools/modem/offset_study_hd.py --full --out docs/fp3/data

"neither" is the modem without both, "workaround" the modem as feature/hd-live-prototype had it (b62baa5), "1703" the prepared tree's. All
get the same samples. Two scenes: a stream of M17 calls, M17 packets and HD calls on one open channel, and single M17 calls 200 ms after the
receiver opens, as in research/m17link-hd-voice-data/bench/hd_live_sweep.py.
"""
from __future__ import annotations

import argparse
import collections
import ctypes as C
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from multiprocessing import Pool

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import offset_study as study  # noqa: E402
import sweep  # noqa: E402

LAB = sweep.ROOT / "research/m17link-hd-voice-data"
sys.path[:0] = [str(LAB), str(LAB / "tests")]
OLD = "b62baa5:firmware/overlays/1900-hd-voice-rx-research.patch"
VERSIONS = ("neither", "workaround", "1703")
FRAMES, TEXT = 25, 60


def build(work: pathlib.Path) -> None:
    sweep.build(work)       # leaves the modem without overlay 1703 in work/core/air
    modem = {"1703": (work / "after.c").read_text(), "neither": (work / sweep.MODEM).read_text()}
    old = subprocess.run(["git", "show", OLD], cwd=sweep.ROOT, capture_output=True, check=True).stdout
    subprocess.run(["git", "apply", f"--include={sweep.MODEM}"], input=old, cwd=work, check=True,
                   env={**os.environ, "GIT_CEILING_DIRECTORIES": str(work.parent)})
    modem["workaround"] = (work / sweep.MODEM).read_text()
    assert "drop_wild_offset" in modem["workaround"] and "unlock(" not in modem["workaround"]
    for v, text in modem.items():
        t = work / f"tree-{v}"
        t.mkdir()
        shutil.copytree(sweep.TREE / "core", t / "core")
        for n in ("hal", "third_party", ".m17link-overlays"):
            (t / n).symlink_to((sweep.TREE / n).resolve())
        (t / sweep.MODEM).write_text(text)
        subprocess.run(["sh", str(LAB / "native/build.sh")], check=True, stdout=subprocess.DEVNULL,
                       env={**os.environ, "M17LINK_FW_TREE": str(t), "HD_NATIVE_OUT": str(work / v)})


def setup(work: str) -> None:
    global np, A, P, N, LIBS
    import numpy as np
    from hdlab import native as N
    N.BUILD = pathlib.Path(work) / "1703"
    from hdlab import pipe as P
    import air as A
    LIBS = {}
    for v in VERSIONS:
        x = LIBS[v] = C.CDLL(str(pathlib.Path(work) / v / "libhdpipe.so"))
        x.hd_pipe_rx_stats.restype = x.hd_pipe_voice_stats.restype = C.c_void_p


def radio(v, hd=True):
    r = P.Radio.__new__(P.Radio)
    r.L = LIBS[v]
    assert r.L.hd_pipe_open(int(hd), 0)
    return r


def stream(a):
    """24 transmissions, eight of each kind in random order, 0.3 to 1.7 s of noise before each."""
    cn0, cfo, seed = a
    g = np.random.default_rng([seed, cn0, cfo + 9000])
    sent, parts, ends, at = [], [], [], 9600
    for k in g.permutation(np.repeat(["m17", "packet", "hd"], 8)):
        n = 22 * FRAMES if k == "hd" else 16 * FRAMES if k == "m17" else TEXT
        data = g.integers(32, 127, n, dtype=np.uint8).tobytes()
        sym = (N.burst(5, 6, data), A.HD) if k == "hd" else (P.m17(7, 9, data, packet=k == "packet"), A.M17)
        gap = int(g.integers(14400, 81600))
        parts += [gap, sym]
        at += gap + (len(sym[0]) + 32) * 10
        ends.append(at + 7200)                  # 150 ms later: all of it is through
        sent.append((k, data))
    x = P.tap(A.air([*parts, 9600], cn0=cn0, cfo=cfo, seed=seed), phase=seed / 40 % 1)
    out = {}
    for v in VERSIONS:
        r, done, seen, good0, res = radio(v), 0, 0, 0, []
        for (k, data), end in zip(sent, ends):
            to = min(end // 6 // 160 * 160, x.size)
            r.run(x[done:to])
            done = to
            ev, s = r.events(), r.rx()
            new, seen = ev[seen:], len(ev)
            good, good0 = s["frames"] - s["bad"] - good0, s["frames"] - s["bad"]
            if k == "m17":
                right = {q[1] & 0x7FFF for q in new if q[0] == "m17_voice" and q[2][:16] == data[16 * (q[1] & 0x7FFF):][:16]}
                res.append((k, len(right & set(range(FRAMES)))))
            elif k == "hd":
                res.append((k, good))
            else:
                res.append((k, sum(q[0] == "m17_packet" and q[2][1:49] == data[:48] for q in new)))
        r.close()
        assert len(ev) < 20000
        out[v] = res
    return a, out


def single(a):
    """bench/hd_live_sweep.py's M17 call: a receiver just opened, 200 ms of noise, 40 frames."""
    cn0, seed = a
    g = np.random.default_rng(seed)
    x = P.tap(A.air([(P.m17(7, 9, g.integers(0, 256, 640, dtype=np.uint8).tobytes()), A.M17)], cn0=cn0, seed=seed), phase=seed / 40 % 1)
    out = {}
    for v, hd in [(v, True) for v in VERSIONS] + [("1703, M17-only mode", False)]:
        r = radio(v.split(",")[0], hd)
        r.run(x)
        r.close()
        out[v] = sum(q[0] == "m17_voice" for q in r.events())
    return a, out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--first-seed", type=int, default=7000)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--out", type=pathlib.Path, help="a directory: modem_offset_hd.json")
    a = ap.parse_args()
    seeds = range(a.first_seed, a.first_seed + (100 if a.full else 2))
    cells = [(c, f) for c in ((46, 48, 50, 52) if a.full else (48, 52)) for f in (-600, 0, 600)]
    alone = [(c, s) for c in (46, 48) for s in range(1000 if a.full else 20)]
    with tempfile.TemporaryDirectory() as d:
        build(pathlib.Path(d))
        with Pool(a.jobs, setup, (d,)) as pool:
            got = pool.map(stream, [(*c, s) for c in cells for s in seeds], chunksize=1)
            lone = pool.map(single, alone, chunksize=8)
    rows = []
    for c in cells:
        mine = [o for (cn0, cfo, _), o in got if (cn0, cfo) == c]
        for k, per in (("m17", FRAMES), ("packet", 1), ("hd", FRAMES)):
            row = {"cn0": c[0], "cfo": c[1], "kind": k}
            for v in VERSIONS:
                q = [[n for kind, n in o[v] if kind == k] for o in mine]
                flat = sum(q, [])
                row[v] = {"sent": len(flat), "lost": flat.count(0), "units_sent": per * len(flat), "units_right": sum(flat)}
            new, old = ([[n for kind, n in o[v] if kind == k] for o in mine] for v in ("1703", "workaround"))
            diff = [sum(x) - sum(y) for x, y in zip(new, old)]
            lost = [(x == 0) - (y == 0) for p, q in zip(new, old) for x, y in zip(p, q)]
            row["1703_against_workaround"] = {"units": sum(diff), "units_95": study.interval(diff), "lost_only_with_1703": lost.count(1),
                                              "lost_only_with_workaround": lost.count(-1)}
            rows.append(row)
    print("| Kind | C/N0 | Off, Hz | Sent | Lost whole: " + " | ".join(VERSIONS) + " | Right, %: " + " | ".join(VERSIONS) + " | Units, 1703 - workaround (95 %) |")
    print("|---|" + "---:|" * 10)
    for r in rows:
        w = r["1703_against_workaround"]
        print(f"| {r['kind']} | {r['cn0']} | {r['cfo']} | {r['1703']['sent']} | " + " | ".join(str(r[v]["lost"]) for v in VERSIONS) + " | "
              + " | ".join(f"{100 * r[v]['units_right'] / r[v]['units_sent']:.2f}" for v in VERSIONS) + f" | {w['units']:+} {w['units_95']} |")
    one = []
    for c in (46, 48):
        q = [o for (cn0, _), o in lone if cn0 == c]
        one.append({"cn0": c, "calls": len(q), "seeds": [0, len(q) - 1], "lost_whole": {v: sum(o[v] < 4 for o in q) for v in q[0]},
                    "frames": {v: sum(o[v] for o in q) for v in q[0]}})
        print(one[-1])
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "modem_offset_hd.json").write_text(json.dumps({"label": "HOST, SYNTHETIC", "seeds": [seeds[0], seeds[-1]], "streams": rows,
                                                                "single_calls": one}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
