# SPDX-License-Identifier: MIT
"""The three schedules' cost beside FP3.1's own modem, block by block (32 ms), on identical samples: candidate 4's receive chain and LRD in the radio's own machine code (native/joint.py). Instructions are
COUNTED; cycles are an ESTIMATE between phase 3's two bounds (emulate.cycles); no radio was timed. Without link-time optimisation, which the firmware has.
y5_cost.py [stretches of each scene] -> joint_cost.csv, joint_states.csv, joint_pairs.csv, joint_same.csv"""
import csv
import sys
import time

from sig4 import J, P4, R, hd, lrd, m17, mix, np, run, save, show, text
from emulate import cycles, instructions

BUDGET = 5.376e6                                        # 32 ms at 168 MHz
ANCHOR = float(next(csv.DictReader(x for x in open(P4 / "results/anchor.csv") if x[0] != "#"))["place_between_low_0_and_high_1"])                 # y5_anchor.py: where the one time measured on a radio lies between the two rules
SEC = 24.
STATE = ("off", "search", "data", "decoding", "answer")


def scene(kind, seed):
    r = np.random.default_rng([seed, sum(kind.encode()), 51])
    p, t = [], float(r.uniform(.5, 1.5))
    if "LRD" in kind:
        level = float(r.choice([24., 40., 60.])) if kind == "LRD" else 40.
        z, *_ = lrd(r, 0)
        p.append((z, 1.5, level, None))
        end = 1.5 + z.size / R.FS                       # the decoding begins here: traffic there on purpose
    if kind != "noise" and kind != "LRD":
        while t < SEC - 1:
            z = text(r, int(r.integers(5, 150))) if "HD text" in kind else hd(r, 80, 1) if "HD longest" in kind else hd(r, int(r.integers(2, 40)), int(r.integers(1, 4))) if "HD DATA" in kind else \
                m17(r, float(r.uniform(1, 5))) if "voice" in kind else m17(r, 0, int(r.integers(20, 200)))
            p.append((z, t, 60., None))
            t += z.size / R.FS + float(r.uniform(.05, .6))
    if "at its end" in kind:                            # a long burst over the end of LRD's
        p = p[:1] + [(hd(r, 60, 1), end - float(r.uniform(.2, 2.)), 60., None)]
    return mix(p, SEC, 60., r)


SCENES = ("noise", "M17 packets", "M17 voice", "HD text", "HD DATA", "HD longest", "LRD", "LRD and M17 packets", "LRD and HD DATA", "LRD and HD DATA at its end")


def job(a):
    kind, q, seed = a
    x = scene(kind, seed)
    T, H = J.Target(q, lrd=q != "off") if q != "off" else J.Target("A", lrd=False), J.Host("A", lrd=False).feed(x)
    out = []
    for i in range(0, x.size - 255, 256):
        s = T.call("t_state_now")
        (a, sa), (b, sb) = T.block(x[i:i + 256])
        out.append((s, T.get(1), instructions(a), instructions(b), cycles(a), cycles(b), cycles(a, False), cycles(b, False), sa, sb))
    return np.array(out, float), [T.get(i) for i in range(11)] == [H.get(i) for i in range(11)], T.stats()


def main(n, t0):
    from concurrent.futures import ProcessPoolExecutor as P
    qs = ("off", "A", "B", "C", "B+C")
    with P(4) as p:
        list(p.map(J.target, qs[1:]))
    for q in qs[1:]:
        J.host(q)
        J.Target(q)                                     # translated once, before the workers need it
    jobs = [(k, q, s) for k in SCENES for q in qs for s in range(n)]
    acc = {}
    for j, o in zip(jobs, run(job, jobs, 1)):
        acc.setdefault(j[:2], []).append(o)
    pct = lambda v: v / BUDGET * 100                                                                  # noqa: E731
    rows, states, pairs, same = [], {}, [], []
    for (k, q), v in acc.items():
        b = np.concatenate([y[0] for y in v])
        lo, hi = pct(b[:, 4] + b[:, 5]), pct(b[:, 6] + b[:, 7])
        mid, alone = lo + ANCHOR * (hi - lo), pct(b[:, 4] + ANCHOR * (b[:, 6] - b[:, 4]))
        rows.append(dict(on_the_air=k, strategy=q, blocks=len(b), modem_mean_low=pct(b[:, 4]).mean(), modem_mean_high=pct(b[:, 6]).mean(), modem_max_low=pct(b[:, 4]).max(), modem_max_high=pct(b[:, 6]).max(), lrd_mean_low=pct(b[:, 5]).mean(), lrd_mean_high=pct(b[:, 7]).mean(),
                         lrd_max_low=pct(b[:, 5]).max(), lrd_max_high=pct(b[:, 7]).max(), both_mean_low=lo.mean(), both_mean_high=hi.mean(), both_p99_low=np.quantile(lo, .99), both_p99_high=np.quantile(hi, .99), both_max_low=lo.max(), both_max_high=hi.max(),
                         blocks_over_30_low_pct=(lo > 30).mean() * 100, blocks_over_30_high_pct=(hi > 30).mean() * 100, modem_mean_anchored=alone.mean(), modem_max_anchored=alone.max(), modem_blocks_over_30_anchored_pct=(alone > 30).mean() * 100, both_mean_anchored=mid.mean(), both_p99_anchored=np.quantile(mid, .99), both_max_anchored=mid.max(), blocks_over_30_anchored_pct=(mid > 30).mean() * 100, instructions_max=int((b[:, 2] + b[:, 3]).max()), modem_stack=int(b[:, 8].max()), lrd_stack=int(b[:, 9].max())))
        two = [np.convolve(y[0][:, 6] + y[0][:, 7], [1, 1], "valid").max() for y in v]
        pairs.append(dict(on_the_air=k, strategy=q, longest_block_ms_high=hi.max() * .32, two_blocks_ms_high=max(two) / 168e3, of_the_ring_ms=64))
        same.append(dict(on_the_air=k, strategy=q, stretches=len(v), ordinary_receiver_identical_to_host_without_lrd=sum(y[1] for y in v), lrd_done=sum(y[2]["done"] for y in v), rested_blocks=sum(y[2]["rested"] for y in v)))
        for s in range(1, 4):
            c = b[b[:, 0] == s]
            if len(c):
                states.setdefault((q, s), []).append(c)
    save("joint_cost", rows, t0, seeds=f"0..{n - 1}, the same samples for every strategy")
    show([{q: r[q] for q in ("on_the_air", "strategy", "modem_max_low", "modem_max_high", "lrd_mean_low", "lrd_mean_high", "both_mean_low", "both_mean_high", "both_max_low", "both_max_high", "modem_mean_anchored", "modem_max_anchored", "modem_blocks_over_30_anchored_pct", "both_mean_anchored", "both_max_anchored", "blocks_over_30_anchored_pct")} for r in rows])
    z = []
    for (q, s), v in sorted(states.items()):
        c = np.concatenate(v)
        z.append(dict(strategy=q, state=STATE[s], blocks=len(c), lrd_mean_low=pct(c[:, 5]).mean(), lrd_mean_high=pct(c[:, 7]).mean(), lrd_max_low=pct(c[:, 5]).max(), lrd_max_high=pct(c[:, 7]).max(), both_max_low=pct(c[:, 4] + c[:, 5]).max(), both_max_high=pct(c[:, 6] + c[:, 7]).max()))
    save("joint_states", z, t0)
    show(z)
    save("joint_pairs", pairs, t0)
    save("joint_same", same, t0)
    show(same)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 6, time.time())
