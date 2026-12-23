# SPDX-License-Identifier: MIT
"""python -m m17link_hd [--link weak] [--mcs 1] [--file PATH | --text TEXT]: one transfer between two simulated stations. SIMULATION, no radio."""
import argparse
import os

from . import objects, sim


def main():
    a = argparse.ArgumentParser(prog="m17link_hd", description=__doc__)
    a.add_argument("--link", choices=list(sim.LINKS), default="weak")
    a.add_argument("--mcs", type=int, choices=(1, 2, 3), default=3)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--file")
    a.add_argument("--text", default="שלום, HD DATA")
    a = a.parse_args()
    if a.file:
        with open(a.file, "rb") as f:
            o = objects.file(os.path.basename(a.file), f.read())
    else:
        o = objects.text(a.text)
    w = sim.World(a.link, a.seed)
    s = w.station(11, mcs=a.mcs, on_event=lambda k, i: print(f"{w.now - 60:7.2f} s  {i['state']:12} {i['confirmed']:4}/{i['frames']} confirmed, {i.get('repeats', 0)} repeats  {i['reason']}"))
    r = w.station(22)
    w.run(60)
    s.send(22, o)
    t = w.settle(s, r)
    print(f"SIMULATION, link {a.link}, rate {a.mcs}: {len(o.pack())} bytes in {t:.2f} s; received whole: {[x['data'] for x in r.inbox()] == [o.pack()]}")


if __name__ == "__main__":
    main()
