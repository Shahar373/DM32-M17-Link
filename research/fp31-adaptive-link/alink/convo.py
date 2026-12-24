# SPDX-License-Identifier: MIT
"""Two stations talk in turns over one Trace. Everything random is drawn before any algorithm runs, so every algorithm meets the same channel,
the same turns and the same luck. SIMULATION: no radio, no people; "usable" is a rule about lost frames, not measured intelligibility."""
from __future__ import annotations

import dataclasses

import numpy as np

from . import linkmodel as L, policy as X
from .traces import MINUTES, STEP_S, scenarios

@dataclasses.dataclass
class Got:
    """A turn as sent in one mode."""
    ok: np.ndarray
    opened: bool
    header: bool
    report: bool                                # at least one place that carries the report arrived


class Conversation:
    def __init__(self, name, seed, usable_loss=.10):
        k = list(scenarios()).index(name)
        self.name, self.seed, self.usable_loss = name, seed, usable_loss
        self.tr = scenarios()[name](np.random.default_rng([seed, k, 1]))
        r = np.random.default_rng([seed, k, 2])
        self.turns, t, who = [], 1.0, 0
        while True:
            for a, b in self.tr.silence:
                if a <= t < b:
                    t = float(b)
            n = int(r.integers(3, 13))
            if t + n > MINUTES * 60 - 1:
                break
            self.turns.append((t, n, who))
            t, who = t + n + r.uniform(.5, 2), 1 - who
        m = len(self.turns)
        self.lucks = [(r.uniform(size=n * L.FPS), r.uniform(size=n * L.FPS), r.uniform(), r.uniform(size=n * L.FPS)) for _, n, _ in self.turns]
        self.fb = r.uniform(size=(m, 3))
        self.lv = {}
        for i, (t, n, w) in enumerate(self.turns):
            c = self.tr.ba if w else self.tr.ab
            a = round(t / STEP_S)
            c = c[a:a + n * L.FPS * L.SUB]
            self.lv[i] = {f: L.frame_levels(c, f) for f in ("four", "two")}
        self.cache = {}

    def dead(self, i):
        """Seconds of the turn that a reboot of either radio takes (10 s without a radio)."""
        t, n, w = self.turns[i]
        x = np.arange(n * L.FPS) * L.FRAME_S + t
        out = np.zeros(x.size, bool)
        for at, _ in self.tr.reboot:
            out |= (x >= at) & (x < at + 10)
        return out

    def got(self, i, mode):
        """What the other station hears of turn i when it is sent in `mode`."""
        if (i, mode) in self.cache:
            return self.cache[i, mode]
        t, n, w = self.turns[i]
        u, us, uh, _ = self.lucks[i]
        ber, eq = self.lv[i][L.MODES[mode].family]
        eq = eq - L.impair_db(mode, self.tr.offset_hz, self.tr.ppm)
        dead = self.dead(i)
        eq = np.where(dead, 20., eq)
        ch = self.lv[i]["four"][1][:2].mean() - (L.impair_db("HD", self.tr.offset_hz, self.tr.ppm)) if not dead[0] else 20.
        ok, known, hdr = L.receive(mode, eq, ch, u, us, uh)
        if self.tr.fp3_peer and w == 0 and mode not in ("HD", "STD"):
            ok, known, hdr = np.zeros_like(ok), False, False            # FP3 cannot decode it
        rep = known and (hdr or ok[10::11].any())                      # in the header and in every 11th voice frame
        self.cache[i, mode] = g = Got(ok, known, hdr, rep)
        return g

    def heard(self, i, mode):
        """What that station's judge learns."""
        g = self.got(i, mode)
        t, n, w = self.turns[i]
        if not g.opened:
            return None
        fam = L.MODES[mode].family
        first, last = int(np.argmax(g.ok)), len(g.ok) - 1 - int(np.argmax(g.ok[::-1]))
        if not g.ok.any():
            return None
        s = slice(first, last + 1)
        eq = self.lv[i][fam][1][s]
        b = L.ber(eq, fam)
        # the count is over 368 or 184 channel bits a frame, so it is itself noisy
        z = (self.lucks[i][3][s] * 2 - 1) * 1.732
        seen = L.equivalent(np.maximum(b + np.sqrt(b * (1 - b) / (184 if fam == "two" else 368)) * z, 0), fam)
        o = self.tr.offset_hz, self.tr.ppm
        loss = {m: float(np.mean(1 - L.p_right(m, seen - L.impair_db(m, *o)))) for m in X.ORDER}
        return X.Heard(mode, g.header, last >= len(g.ok) - 13, loss, longest(~g.ok[s]), t + n, float(eq.mean()))

    def blocks(self, i, mode):
        """Usable or not, second by second of the turn."""
        ok = self.got(i, mode).ok.reshape(-1, L.FPS)
        lost = 1 - ok.mean(1)
        return np.array([x <= self.usable_loss + 1e-9 and longest(~o) < 5 for x, o in zip(lost, ok)])

    def run(self, make):
        """make(station) -> policy. -> a list of (turn, mode)."""
        st = [make(0), make(1)]
        if self.tr.fp3_peer:
            st[1] = X.Fixed("HD")
        boots, sent, held, knows = sorted(self.tr.reboot), [], ([], []), [None, None]
        for i, (t, n, w) in enumerate(self.turns):
            while boots and boots[0][0] <= t:
                _, who = boots.pop(0)
                st[who] = make(who)
            me, you = st[w], st[1 - w]
            mode = me.choose(t)
            if self.tr.fp3_peer and w == 0 and not isinstance(me, X.Fixed):
                mode = "HD" if knows[0] == "fp3" else mode              # its header names an old version: never long range
            sent.append((i, mode))
            h, g = self.heard(i, mode), self.got(i, mode)
            rep = me.report(t)
            if h:
                if self.tr.fp3_peer and w == 1 and g.header:
                    knows[0] = "fp3"
                you.heard(h)
            if rep and g.report and self.fb[i, 0] >= self.tr.fb_loss:
                if self.fb[i, 1] < self.tr.fb_corrupt:                  # its check bits pass one damaged word in eight (CRC-3)
                    rep = X.Report(X.ORDER[int(self.fb[i, 2] * 24) % 3], rep.at, rep.seq) if self.fb[i, 2] < .125 else None
                held[1 - w].append(rep)
                if len(held[1 - w]) > self.tr.fb_delay:
                    r = held[1 - w].pop(0)
                    if r:
                        you.take(r, t + n)
        return sent


def longest(lost):
    best = n = 0
    for x in lost:
        n = n + 1 if x else 0
        best = n if n > best else best
    return best


# How much a second of usable speech is worth, by codec: 1 - WER of a machine recogniser on Hebrew
# (FP2.1 codec tables, see docs/PRIOR_EVIDENCE.md). Not measured on people.
WORDS = {"HD": 1 - .531, "STD": 1 - .619, "C32": 1 - .619, "LR": 1 - .690, "LR16": 1 - .867}


def score(c: Conversation, sent):
    """-> a dict of numbers for one conversation."""
    use = [[], []]
    frames = lost = gap = 0
    speech, words, per_turn, delay = 0., 0., [], []
    for i, m in sent:
        w, g = c.turns[i][2], c.got(i, m)
        b = c.blocks(i, m)
        use[w].extend(b)
        words += b.sum() * WORDS[m] / WORDS["HD"]
        frames, lost, gap = frames + g.ok.size, lost + (~g.ok).sum(), max(gap, longest(~g.ok))
        per_turn.append(b.mean())
        if g.opened:
            delay.append(int(np.argmax(g.ok)) * .04 if g.ok.any() else np.nan)
    a, b = np.mean(use[0]), np.mean(use[1])
    n = sum(map(len, use))
    pair = np.minimum(per_turn[:-1], per_turn[1:])
    modes = [[m for i, m in sent if c.turns[i][2] == w] for w in (0, 1)]
    sw = sum(x != y for q in modes for x, y in zip(q, q[1:]))
    back = sum(x == z != y for q in modes for x, y, z in zip(q, q[1:], q[2:]))
    hd = [m == "HD" for _, m in sent]
    rec = {}                                                        # after a step: seconds to the first turn sent in the right mode
    for at, kind, right in c.tr.steps:
        nxt = [x[0] for x in c.tr.steps if x[0] > at]
        for w in (0, 1):
            t1 = [c.turns[i][0] for i, m in sent if c.turns[i][2] == w and c.turns[i][0] >= at and m in right and (not nxt or c.turns[i][0] < nxt[0])]
            rec.setdefault(kind, []).append(t1[0] - at if t1 else 60.)
    need = [np.mean(c.blocks(i, "HD")) >= .9 for i, _ in sent]
    return {**{f"recovery_{k}_s": float(np.mean(rec[k])) if k in rec else np.nan for k in ("down", "up")}, "usable_ab": a, "usable_ba": b, "usable": (a + b) / 2, "worst_direction": min(a, b), "both_ways": float(np.mean(pair)), "words_weighted": words / n,
            "frames_right": 1 - lost / frames, "longest_gap_s": gap * .04, "late_open_s": float(np.nanmean(delay)) if delay else np.nan,
            "turns_unheard": float(np.mean([not c.got(i, m).opened for i, m in sent])), "changes_per_min": sw / MINUTES, "bounces_per_min": back / MINUTES,
            "hd_share": float(np.mean(hd)), "too_high": float(np.mean([h and not k for h, k in zip(hd, need)])), "too_low": float(np.mean([k and not h for h, k in zip(hd, need)]))}


def oracle(c, metric):
    """Best mode for every turn, chosen with the outcome in hand: the upper bound for any choice made at PTT."""
    out = []
    for i in range(len(c.turns)):
        q = {m: c.blocks(i, m).sum() * (WORDS[m] if metric == "words" else 1 + WORDS[m] * 1e-6) for m in X.ORDER}
        out.append((i, max(q, key=q.get)))
    return out
