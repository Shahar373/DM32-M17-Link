#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Seeded sweeps of standard M17 through the soft modem, without and with overlay 1703. HOST, SYNTHETIC, no radio.

    firmware/scripts/build_profiles.sh --prepare
    python tools/modem/sweep.py                      # a short look, about a minute
    python tools/modem/sweep.py --full --out docs/field-preview-2.1/data/soft_modem_offset_sweep.json

"Before" is the same tree with overlay 1703 taken out of air_softmodem.c. Both receive the same samples.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import pathlib
import subprocess
import tempfile
from multiprocessing.pool import ThreadPool

ROOT = pathlib.Path(__file__).resolve().parents[2]
TREE = pathlib.Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr"))
OVERLAY = ROOT / "firmware/overlays/1703-m17link-modem-offset.patch"
MODEM = "core/air/air_softmodem.c"
SOURCES = ["m17/m17_air.c", "m17/m17_rx.c", "m17/m17_engine.c", "m17/m17_bert.c", "m17/m17_packet.c", "m17/m17_frame.c",
           "air/air_framer.c", "fec/conv.c", "fec/golay.c"]

# group: [(kind, C/N0 dB-Hz, tuning error Hz, mean idle ms, idle)], transmissions a seed
GROUPS = {
    "packets, strong": ([("packet", 60, 0, i, k) for k in ("noise", "carrier", "fm") for i in (300, 1500, 5000)], 50),
    "packets, off frequency": ([("packet", 52, f, 1500, "noise") for f in (-1000, -600, -300, 300, 600, 1000)], 50),
    "packets, weak": ([("packet", c, 0, 1500, "noise") for c in (50, 48, 46, 45, 44)], 50),
    "voice, strong": ([("voice", 60, 0, i, k) for k in ("noise", "carrier", "fm") for i in (300, 1500, 5000)], 25),
    "voice, off frequency": ([("voice", 52, f, 1500, "noise") for f in (-1000, -600, -300, 300, 600, 1000)], 25),
    "voice, weak": ([("voice", c, 0, 1500, "noise") for c in (50, 48, 46, 45, 44)], 25),
    "voice, 300 ms gone": ([("fade", c, f, 1500, "noise") for c in (60, 48) for f in (-600, 0, 600)], 25),
    "no signal": ([("none", 48, 0, 60000, k) for k in ("noise", "carrier", "fm")], 2),
}
KEYS = ("kind", "cn0", "cfo", "idle_ms", "idle", "seed")


def build(work: pathlib.Path) -> dict[str, pathlib.Path]:
    new = work / "after.c"
    new.write_text((TREE / MODEM).read_text())
    old = work / "core/air/air_softmodem.c"
    old.parent.mkdir(parents=True)
    old.write_text(new.read_text())
    subprocess.run(["git", "apply", "-R", f"--include={MODEM}", str(OVERLAY)], cwd=work, check=True,
                   env={**os.environ, "GIT_CEILING_DIRECTORIES": str(work.parent)})
    if old.read_text() == new.read_text():
        raise SystemExit("overlay 1703 is not in the prepared tree")
    return {name: compile_(modem, work / name) for name, modem in (("before", old), ("after", new))}


def compile_(modem: pathlib.Path, exe: pathlib.Path) -> pathlib.Path:
    core = TREE / "core"
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-O2", "-Wall", "-Wextra", "-DCONFIG_M17=1",
                    "-DCONFIG_M17_PACKET=1", "-DCONFIG_M17_VOICE=1", f"-I{core}", f"-I{core}/air", f"-I{TREE}/hal",
                    f"-I{TREE}/drivers", "-o", str(exe), str(ROOT / "tools/modem/softmodem_sweep.c"), str(modem),
                    *(str(core / s) for s in SOURCES), "-lm"], check=True)
    return exe


def sweep(exe: dict[str, pathlib.Path], seeds: range, jobs: int) -> list[dict]:
    runs = [(g, c, n, s, v) for g, (cases, n) in GROUPS.items() for c in cases for s in seeds for v in exe]

    def one(r):
        _, c, n, s, v = r
        return json.loads(subprocess.run([str(exe[v]), *map(str, c), str(n), str(s)], capture_output=True, text=True,
                                         check=True).stdout)

    rows: dict = {}
    with ThreadPool(jobs) as pool:
        for (g, c, _, s, v), out in zip(runs, pool.map(one, runs, chunksize=1)):
            row = rows.setdefault((g, c), {"group": g, **dict(zip(KEYS, c)), "before": collections.Counter(),
                                           "after": collections.Counter(), "seeds_lost_before": [], "seeds_lost_after": []})
            row[v].update({k: x for k, x in out.items() if k not in KEYS})
            if out["lost"]:
                row[f"seeds_lost_{v}"].append(s)
    return list(rows.values())


def table(rows: list[dict]) -> str:
    out = ["| Case | Sent | Lost whole, before | after | Received right, before | after | Wrong, before | after |",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for g in GROUPS:
        t = {v: sum((r[v] for r in rows if r["group"] == g), collections.Counter()) for v in ("before", "after")}
        b, a = t["before"], t["after"]
        if not b["sent"]:
            continue
        out.append(f"| {g[0].upper() + g[1:]} | {b['sent']:,} | {b['lost']} | {a['lost']} | "
                   f"{100 * b['right'] / b['frames_sent']:.2f} % | {100 * a['right'] / a['frames_sent']:.2f} % | "
                   f"{b['wrong']} | {a['wrong']} |")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--full", action="store_true", help="40 seeds a case instead of 2")
    ap.add_argument("--first-seed", type=int, default=1000)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--out", type=pathlib.Path)
    a = ap.parse_args()
    seeds = range(a.first_seed, a.first_seed + (40 if a.full else 2))
    with tempfile.TemporaryDirectory() as d:
        rows = sweep(build(pathlib.Path(d)), seeds, a.jobs)
    print(table(rows))
    q = {v: sum((r[v] for r in rows if r["group"] == "no signal"), collections.Counter()) for v in ("before", "after")}
    for v, c in q.items():
        print(f"no signal, {v}: {c['seconds'] / 3600:.2f} h, false voice frames or packets {c['false']}, chance syncs "
              f"{c['locks']}, offset out of its limits {100 * c['wild_seconds'] / c['seconds']:.1f} % of the time")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"label": "HOST, SYNTHETIC", "seeds": [seeds[0], seeds[-1]], "cases": rows}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
