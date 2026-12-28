# SPDX-License-Identifier: MIT
"""The radio's own machine code, made by the pinned compiler and run instruction by instruction on this computer (native/emulate.py): the same results as the host's build?
How many instructions does the busiest block take, how deep does the stack go? Instructions are COUNTED; cycles are ESTIMATED between two bounds; no radio was involved.
CSKY_BIN=<folder of csky-elf-gcc> x8_cost.py [bursts] -> cost.csv, cost_calls.csv, sizes.csv, identical.csv"""
import re
import subprocess
import sys
import time

from sim import B, FORMATS, H, R, np, receive, run, save, show, spread, wave
from x6_false import other
import emulate as M

BUDGET = 5.376e6                                       # cycles between two blocks of 256 samples: 32 ms at 168 MHz
VARIANTS = (("k9", "-Os"), ("k9", "-O2"), ("k9-48", "-Os"), ("k9-half", "-Os"), ("k7", "-Os"), ("k7-half", "-Os"))
STATE = {1: "search", 2: "data", 3: "decoding", 4: "answer"}


def stretch(seed):
    """Samples with everything in them: noise, a burst at some level, traffic, a cut burst, gaps are the host tests' business"""
    r = np.random.default_rng([seed, 88])
    cn0 = float(r.choice([19., 21., 23., 30., 60.]))
    f = int(r.choice([0, 1, 3, 3]))
    k, pair, msg = FORMATS[f][1], int(r.integers(1, 1 << 24)), int(r.integers(256))
    t = B.tones(FORMATS, f, r.integers(0, 2, k - 24).astype(np.uint8), pair, msg)
    if seed % 5 == 4:
        t = t[:len(t) // 2]
    x = receive(R.Channel(cn0, doppler=float(r.choice([0., 1., 36.])), **spread(r)).apply(wave(t), r, float(r.uniform(.5, 2)), 4.), None, r)
    if seed % 4 == 3:
        x = np.r_[x, R.dm32(other("M17-like", r)[:10 * R.FS])]
    return x[:x.size // 256 * 256], pair, msg


def job(a):
    v, opt, seed = a
    x, pair, msg = stretch(seed)
    h = B.Rx(FORMATS, v)
    want = [(e.what, e.fmt, e.at, bytes(e.coded_bits)[:56], bytes(e.tag)) for e in h.feed(x)]
    q = M.Radio(FORMATS, v, 1, opt)
    got = q.feed(x)
    same = got == want
    # and the answer
    r = np.random.default_rng(seed)
    y = R.dm32(R.Channel(float(r.choice([19., 21., 30.])), **spread(r)).apply(wave(B.answer(pair, msg)), r, .08, .4))
    y = np.r_[y, np.zeros(2560, np.int16)]
    y = y[:y.size // 256 * 256]
    g = B.Rx(FORMATS, v)
    g.listen(pair, msg, 0)
    q.call("lrd_open", q.d, q.par)
    q.call("lrd_listen", q.d, pair, msg, 0)
    q.clock = 0
    w2, g2 = [(e.what, e.at) for e in g.feed(y)], [(e[0], e[2]) for e in q.feed(y)]
    rows = []
    for s, u, st in q.blocks:
        rows.append((s, M.instructions(u), M.cycles(u), M.cycles(u, False), st))
    return same and w2 == g2, len(want) + len(w2), np.array(rows)


def calls(v, opt):
    """What the radio task does, once a message"""
    q = M.Radio(FORMATS, v, 1, opt)
    out, free = [], q.HEAP + 0x20000
    r = np.random.default_rng(5)

    def note(name, what, n=1):
        out.append(dict(variant=v, opt=opt, call=name, what=what, instructions=M.instructions(q.used), cycles_low=M.cycles(q.used), cycles_high=M.cycles(q.used, False), ms_high=M.cycles(q.used, False) / 168e3, stack=q.stack))
    b = np.zeros(72, np.uint8)
    b[:53] = r.integers(0, 256, 53)
    q.m[free:free + 72] = b
    q.call("lrd_seal", free, 448, 1234567)
    note("lrd_seal", "CRC over 424 bits")
    q.call("lrd_unseal", free, 448, 1234567)
    note("lrd_unseal", "CRC check, one peer")
    q.call("lrd_sequence", q.sym_text(b"answer \0", free + 0x100), 1234567, 200, 1, free + 0x200, 144)
    note("lrd_sequence", "the 144 tones of an answer")
    q.call("lrd_tag_find", q.d, 1234567, 5, free + 0x300)
    note("lrd_tag_find", "message number from the tag")
    q.call("lrd_tx_open", free + 0x400, q.par, 3, free, 1234567, 9)
    note("lrd_tx_open", "a burst begins")
    worst = None
    for _ in range(1300):
        q.call("lrd_tx_tone", free + 0x400)
        if worst is None or M.instructions(q.used) > M.instructions(worst[0]):
            worst = dict(q.used), q.stack
    q.used, q.stack = worst
    note("lrd_tx_tone", "one tone (20 ms), the worst")
    s = "נפצע אחד, אנחנו בנקודה שלוש, צריך פינוי ומים. הסוללה חלשה".encode() + b"\0"
    q.m[free + 0x500:free + 0x500 + len(s)] = np.frombuffer(s, np.uint8)
    n = q.call("lrd_text_put", free + 0x500, 5, 0, free + 0x600, 424)
    assert n > 0
    note("lrd_text_put", f"{len(s.decode()) - 1} Hebrew characters into {n} bits")
    q.call("lrd_text_open", free + 0x700, free + 0x600, 424)
    total, deep, chars = {}, 0, ""
    while (c := q.call("lrd_text_next", free + 0x700)) > 0:
        chars += chr(c)
        deep = max(deep, q.stack)
        total = {k: total.get(k, 0) + x for k, x in q.used.items()}
    assert chars == s.decode()[:-1]
    q.used, q.stack = total, deep
    note("lrd_text_next", "and back, all of them")
    return out


def sizes(v, opt):
    """Bytes of code and tables by object, compiled alone with the firmware's flags; and of the memory"""
    r = dict(variant=v, opt=opt)
    for o in M.objects(v, 1, opt):
        t = subprocess.run([M.tool("size"), "-A", str(o)], capture_output=True, text=True, check=True).stdout
        for k, f in (("code", r"^\.text\S*\s+(\d+)"), ("tables", r"^\.rodata\S*\s+(\d+)"), ("static_ram", r"^\.(?:bss|data)\S*\s+(\d+)")):
            r[f"{o.stem[4:]}_{k}"] = sum(map(int, re.findall(f, t, re.M)))
    r["flash_total"] = sum(x for k, x in r.items() if k.endswith(("code", "tables")))
    q = M.Radio(FORMATS, v, 1, opt)
    r["receiver_bytes"] = q.call("lrd_sizes", 0)
    for i, k in ((1, "finder"), (2, "answer"), (3, "tracker"), (4, "decoder"), (5, "soft"), (6, "ring"), (8, "sender"), (9, "link"), (10, "text")):
        r[k] = q.call("lrd_sizes", i)
    return r


if __name__ == "__main__":
    n, t0 = int(sys.argv[1]) if len(sys.argv) > 1 else 40, time.time()
    for v, o in VARIANTS:                              # compiled once, before the workers need it
        M.machine(v, 1, o)
    jobs = [(v, o, s) for v, o in VARIANTS for s in range(n)]
    acc = {}
    for j, x in zip(jobs, run(job, jobs, 2)):
        acc.setdefault(j[:2], []).append(x)
    rows, same = [], []
    for (v, o), x in acc.items():
        same.append(dict(variant=v, opt=o, stretches=len(x), events=sum(q[1] for q in x), identical=sum(q[0] for q in x)))
        b = np.concatenate([q[2] for q in x])
        for s, name in STATE.items():
            c = b[b[:, 0] == s]
            rows.append(dict(variant=v, opt=o, state=name, blocks=len(c), instructions_mean=c[:, 1].mean(), instructions_max=c[:, 1].max(), load_mean_low_pct=c[:, 2].mean() / BUDGET * 100, load_mean_high_pct=c[:, 3].mean() / BUDGET * 100,
                             load_max_low_pct=c[:, 2].max() / BUDGET * 100, load_max_high_pct=c[:, 3].max() / BUDGET * 100, worst_ms_high=c[:, 3].max() / 168e3, stack_max=c[:, 4].max()))
    save("cost", rows, t0)
    show(rows)
    save("identical", same, t0)
    show(same)
    save("cost_calls", sum((calls(v, o) for v, o in VARIANTS[:2]), []), t0)
    show(calls(*VARIANTS[0]))
    z = [sizes(v, o) for v, o in VARIANTS]
    save("sizes", z, t0)
    show(z)
