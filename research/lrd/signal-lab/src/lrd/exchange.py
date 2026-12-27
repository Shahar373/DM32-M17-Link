# SPDX-License-Identifier: MIT
"""Two stations and one message, on whole waveforms: burst, blind reception, answer, blind recognition of the answer, next try, 30 s deadline.

Each side has its own state and learns only from samples. The sender's knowledge ends with "an answer to this message was heard"; the simulation
alone knows what was delivered. The channel is one realisation over the whole exchange, the same both ways at any moment (one path), each receiver
with its own noise; a level difference between the directions is a separate number.

  time    0          burst           decode + key-up     answer          margin   next try ...
  both    CFO between the two oscillators: +cfo one way, -cfo the other"""
from __future__ import annotations

import dataclasses

import numpy as np

from . import linear as N, modem as X, radio as R, units as U

DECODE_S, TURN_S, NOTICE_S, DEADLINE_S = .30, .25, .10, 30.      # assumptions A7, A8 (docs in ASSUMPTIONS.md)


@dataclasses.dataclass(frozen=True)
class Plan:
    name: str
    mode: object                                                 # modem.Mode or linear.Mode
    tries: int
    answer: int                                                  # tones, or chips for the linear fallback
    formats: tuple = ()                                          # every format the receiver listens for (default: only this one)
    bits8: bool = False                                          # soft values kept as 8-bit numbers

    @property
    def linear(self):
        return isinstance(self.mode, N.Mode)

    @property
    def answer_s(self):
        return self.answer / self.mode.rate if self.linear else self.answer * self.mode.sym_s

    @property
    def slot_s(self):
        return self.mode.airtime + DECODE_S + TURN_S + self.answer_s + NOTICE_S

    @property
    def total_s(self):
        return self.tries * self.slot_s + (self.tries - 1) * TURN_S


@dataclasses.dataclass(frozen=True)
class World:
    cn0: float                                                   # mean, sender to receiver, dB-Hz
    back_db: float = 0.                                          # the way back is this much stronger
    doppler: float = 0.
    k_db: float | None = None
    drift: float = 1.                                            # +- Hz/s, drawn per station pair
    cfo: float = 1000.                                           # +- Hz, drawn
    ppm: float = 10.
    lose_answers: int = 0                                        # the first n answers are not heard at all (failure case)
    restart_after: int = 0                                       # the receiver forgets everything after this try (failure case)
    extra: dict = dataclasses.field(default_factory=dict)        # more Channel fields: tone, fm, impulses


def shadow(w: World, seconds, r):
    """Complex gain at 200 steps a second or finer."""
    fs = 2000
    n = int(seconds * fs)
    return np.ones(n, complex) if not w.doppler else R.fading(n, fs, w.doppler, r, w.k_db), fs


def _way(z, at, g, fs, lead, tail, cn0, cfo, drift, ppm, w, r):
    if w.doppler:
        i = np.minimum((at + np.arange(z.size) / R.FS) * fs, g.size - 1.001)
        z = z * (np.interp(i, np.arange(g.size), g.real) + 1j * np.interp(i, np.arange(g.size), g.imag))
    return R.Channel(cn0, cfo=cfo + drift * at, drift=drift, ppm=ppm, **w.extra).apply(z, r, lead, tail)


def exchange(p: Plan, w: World, seed, receiver="remod", rx=R.Dm32(), info=None, combine=True):
    """-> dict: delivered_at, confirmed_at (nan: not), wrong (another text accepted), false_confirm, airtime both ways, tries, duplicates."""
    r = np.random.default_rng(seed)
    m, whole = p.mode, receiver == "iq"
    pair, msg = int(r.integers(1, 1 << 24)), int(r.integers(0, 256))
    info = r.integers(0, 2, m.k - m.crc).astype(np.uint8) if info is None else info
    cfo, ppm, drift = r.uniform(-w.cfo, w.cfo), r.uniform(-w.ppm, w.ppm), r.uniform(-w.drift, w.drift)
    g, fs = shadow(w, 34., r)
    u, store = X.seal(info, pair), X.Store()
    out = dict(delivered_at=np.nan, confirmed_at=np.nan, wrong=False, false_confirm=False, airtime=0., answer_airtime=0., tries=0, duplicates=0, found=0, first_found=False)
    t, seen = 0., None

    def hear(z):
        return R.dm32(z, rx, r.uniform()) if p.linear else R.front(z, receiver, r, rx)
    for k in range(p.tries):
        tag = X.tag_of(pair, msg, k)
        z = N.send(m, u, tag) if p.linear else X.send(X.tones_of(m, u, tag), m)
        lead = r.uniform(.3, .6)
        y = hear(_way(z, t, g, fs, lead, .25, w.cn0, cfo, drift, ppm, w, r))
        out["tries"], out["airtime"] = k + 1, out["airtime"] + m.airtime
        if not combine or (w.restart_after and k == w.restart_after):
            store = X.Store()
        ev = N.listen(y, [m], [pair], store, t - lead, rx=rx) if p.linear else X.listen(y, p.formats or [m], [pair], store, t - lead, whole=whole, bits8=p.bits8)
        hit = [e for e in ev if abs(e["t0"] - lead) < .1]
        out["found"] += bool(hit)
        out["first_found"] |= k == 0 and bool(hit)
        done = next((e for e in ev if e["info"] is not None), None)
        end = t + m.airtime + DECODE_S
        if done is not None:
            if (done["info"] == info).all():
                if seen is None:
                    out["delivered_at"] = end
                else:
                    out["duplicates"] += 1                        # recognised by pair + number, shown once, answered again
                seen = (pair, msg)
            else:
                out["wrong"] = True
        # the way back: an answer, or only noise. The sender listens in the window its own clock gives it
        ta, soft = end + TURN_S, .08
        want = N.answer((pair, msg, 1), p.answer, m) if p.linear else X.answer_tones(pair, msg, 1, p.answer)
        a = (N.send_chips(want, m) if p.linear else X.send(want, m)) if done is not None else np.zeros(int(p.answer_s * R.FS), complex)
        if w.lose_answers > k:
            a = a * 0
        off = soft + (done["t0"] - lead if done is not None else 0.)
        y = hear(_way(a, ta, g, fs, max(off, 0), soft + .05, w.cn0 + w.back_db, -cfo, -drift, -ppm, w, r))
        if done is not None:
            out["answer_airtime"] += p.answer_s
        heard = N.hear_answer(y, m, want, (0., 2 * soft), rx)[0] if p.linear else X.hear_answer(y, m, want, (0., 2 * soft))[0]
        te = ta + p.answer_s + NOTICE_S
        if heard and te <= DEADLINE_S:
            out["confirmed_at"] = te
            out["false_confirm"] = seen is None
            break
        t = te + TURN_S
    return out


# plans: everything fits into 30 s (tests/test_exchange.py)
def _mf(name, k, tries, tone_ms, front, answer, tags=2, **kw):
    """The longest burst that leaves room for `tries` tries."""
    reps = int(round(tone_ms * R.SYM / 1000))
    T = reps / R.SYM
    room = (DEADLINE_S - .1 - (tries - 1) * TURN_S) / tries - DECODE_S - TURN_S - NOTICE_S
    n = int(room / T) - answer - front - tags * X.TAG
    return Plan(name, X.Mode(f"{k}t{tone_ms}x{tries}", k, n // 2 * 2, reps=reps, front=front, tags=tags, **kw), tries, answer)


def plan(k, tries, tone_ms=30, front=32, answer=96, **kw):
    return _mf(f"LRD-M {tone_ms} ms, {tries} tr{'y' if tries == 1 else 'ies'}", k, tries, tone_ms, front, answer, **kw)


def radio_plans(tone_ms=60):
    """The proposal: every format of a tone length (576 bits only with 30 ms: 60 ms tones would leave it too little redundancy), received the way a DM32 could (front of repeated words, 8-bit soft values, all formats open).
    -> {information bits: Plan}"""
    size = {60: {96: (96, 80), 176: (64, 72), 288: (64, 64), 448: (40, 64)}, 30: {k: (96, 128) if k == 96 else (64, 96) for k in X.FORMATS}}[tone_ms]
    p = {k: _mf(f"LRD-M radio, {tone_ms} ms", k, 1, tone_ms, f, a, word=8) for k, (f, a) in size.items()}
    al = tuple(q.mode for q in p.values())
    return {k: dataclasses.replace(q, formats=al, bits8=True) for k, q in p.items()}


def linear_plan(k, tries=1, answer=3072):
    m = N.Mode(f"{k}Lx{tries}", k, 4)
    room = (DEADLINE_S - .1 - (tries - 1) * TURN_S) / tries - DECODE_S - TURN_S - NOTICE_S - answer / m.rate
    chips = int(room * m.rate) - m.front - 2 * N.TAGC
    spread = max(4, chips // m.fec.n // 2 * 2)
    sent = min(m.fec.n, chips // spread) if tries > 1 or chips < 4 * m.fec.n else m.fec.n
    return Plan(f"LRD-L, {tries} tr{'y' if tries == 1 else 'ies'}", dataclasses.replace(m, spread=spread, sent=sent // 2 * 2), tries, answer)


def summary(rows):
    """Rows of exchange() -> probabilities with 95 % intervals and latencies of the confirmed ones."""
    n = len(rows)
    c = np.array([x["confirmed_at"] for x in rows])
    d = np.array([x["delivered_at"] for x in rows])
    ok, got = np.isfinite(c), np.isfinite(d)
    q = lambda x, z: float(np.quantile(x, z)) if x.size else float("nan")                              # noqa: E731
    lo, hi = U.wilson(int(ok.sum()), n)
    allq = np.sort(np.where(ok, c, np.inf))                                                             # failed ones count as never
    return dict(trials=n, confirmed=float(ok.mean()), confirmed_lo95=lo, confirmed_hi95=hi, delivered=float(got.mean()), delivered_not_confirmed=float((got & ~ok).mean()),
                first_try_found=float(np.mean([x["first_found"] for x in rows])), wrong_accepted=sum(x["wrong"] for x in rows), false_confirms=sum(x["false_confirm"] for x in rows),
                latency_median_s=q(c[ok], .5), latency_p95_s=q(c[ok], .95), latency_p99_s=q(c[ok], .99), latency_median_all_s=float(allq[min(n - 1, n // 2)]), latency_p95_all_s=float(allq[min(n - 1, int(.95 * n))]),
                tries_mean=float(np.mean([x["tries"] for x in rows])), sender_airtime_mean_s=float(np.mean([x["airtime"] for x in rows])),
                sender_airtime_per_confirmed_s=float(sum(x["airtime"] for x in rows) / max(ok.sum(), 1)), answer_airtime_mean_s=float(np.mean([x["answer_airtime"] for x in rows])))
