# SPDX-License-Identifier: MIT
"""Service level, apart from any codec switching: B, an advisor that only shows something, and D, the change from unusable voice to text and position.
Voice stays in ONE fixed mode here, so that nothing the codec controllers do can help or hurt. SIMULATION; "unusable" is a rule about lost frames.

What a station may use: what its own receiver heard, and reports that arrived. A report says which of my turns the peer heard last (2-bit number, so it
can also say "not your last one") and whether that one was usable. Silence is never a report: it leads to "unknown", which may offer a text as a
check but is not shown as failed voice. Nothing here keys a radio: a data turn stands for a user who follows the offer at the next press."""
from __future__ import annotations

import csv
import dataclasses
import functools

import numpy as np

from . import HERE, blind, data, linkmodel as L
from .convo import Conversation
from .traces import MINUTES, STEP_S

OK, DOUBT, UNKNOWN, FAILED, SILENT = "voice", "doubtful", "unknown", "voice unusable", "nothing confirmed"
OFFERS = (UNKNOWN, FAILED, SILENT)              # states in which text and position are offered
USABLE = .5                                     # a turn is usable when at least half its seconds are


@dataclasses.dataclass(frozen=True)
class Rules:
    evidence: str = "report"                    # "report" | "own" (counterexample: my reception stands for the peer's) | "none" | "truth"
    bad_turns: int = 2                          # reported unusable turns in a row before voice counts as unusable
    unanswered: int = 2                         # my turns without hearing anything before "unknown"; 0 = never
    back: int = 1                               # good answers in a row before voice is offered again
    back_loss: float = .10                      # predicted voice loss that counts as good
    stale_s: float = 45.
    keep_voice: bool = True                     # silence never replaces voice: the text goes out beside it. Only the peer's own word replaces it
    failures: int = 2                           # exchanges without any answer before "nothing confirmed"


class Station:
    """The state machine of one station for its own outgoing direction."""

    def __init__(self, rules):
        self.r, self.state, self.bad, self.good, self.mute, self.fail, self.judged = rules, OK, 0, 0, 0, 0, -1    # judged: number of my last turn that a report spoke of

    def said(self):                             # I sent a voice turn
        self.mute += 1
        if self.r.unanswered and self.mute >= self.r.unanswered and self.state in (OK, DOUBT):
            self.state = UNKNOWN

    def hears(self, now):                       # anything from the peer
        self.mute = 0
        if self.state == UNKNOWN:
            self.state = DOUBT if self.bad else OK
        elif self.state == SILENT:              # the way from the peer is alive; mine is still unproven
            self.state, self.fail = FAILED, 0

    def verdict(self, usable, now):             # what the peer says of my last voice turn
        if usable:
            self.bad, self.state = 0, OK
        elif self.state not in OFFERS:
            self.bad += 1
            self.state = FAILED if self.bad >= self.r.bad_turns else DOUBT

    def answer(self, loss, now):                # the answer to a text: with the voice loss the peer predicts from my burst
        self.fail, self.mute = 0, 0
        self.good = self.good + 1 if loss <= self.r.back_loss else 0
        if self.good >= self.r.back:
            self.state, self.bad, self.good = OK, 0, 0
        else:
            self.state = FAILED

    def no_answer(self, now):
        self.fail, self.good = self.fail + 1, 0
        if self.fail >= self.r.failures:
            self.state = SILENT


# ---------------------------------------------------------------- robust data without hints, as chances
@functools.cache
def _acquire():
    """Chance that one block opens the receiver, against C/N0: results/blind_bursts.csv, one copy, steady."""
    with open(HERE / "results" / "blind_bursts.csv") as f:
        t = sorted((float(r["cn0_dbhz"]), 1 - float(r["missed"])) for r in csv.DictReader(f) if r["channel"] == "steady" and r["message"] == "text" and r["copies"] == "1")
    c, p = np.array(t).T
    return np.concatenate([[30], c, [60]]), np.concatenate([[0], L._iso(p), [1]])


def _sees(c):
    return np.interp(c, *_acquire())


GAIN = 6.5                                      # n equal copies are worth 6.5 log10(n) dB with block-by-block acquisition (fitted on blind_bursts.csv, steady)


@functools.cache
def _single():
    """One copy, steady: C/N0 -> logit of "frame right" once the block opened the receiver (text and position together)."""
    acc = {}
    with open(HERE / "results" / "blind_bursts.csv") as f:
        for r in csv.DictReader(f):
            if r["channel"] == "steady" and r["copies"] == "1" and float(r["cn0_dbhz"]) >= 41:
                acc.setdefault(float(r["cn0_dbhz"]), []).append(float(r["frames_right"]) / (1 - float(r["missed"])))
    c = np.array(sorted(acc))
    p = np.clip(L._iso(np.array([np.mean(acc[k]) for k in c])), 1e-4, .9995)
    return np.concatenate([[30], c, [50]]), np.concatenate([[-9.2], np.log(p / (1 - p)), [9.]])


def p_blind(cs):
    """Levels of the copies (axis 0) -> chance that the frame is right. The receiver adds copies with equal weight, so a faded copy brings its noise
    along: the channel errors are averaged, and the number of copies counts on top."""
    cs = np.asarray(cs)
    c = L.equivalent(L.ber(cs, "two").mean(0), "two") + GAIN * np.log10(len(cs))
    return 1 / (1 + np.exp(-np.interp(c, *_single())))


@dataclasses.dataclass
class Exchange:
    delivered: bool
    confirmed: bool
    seconds: float                              # to delivery
    airtime: float
    loss: float                                 # voice loss the peer predicts for my direction; nan: it heard nothing


def exchange(tr, t, way, kind, r, until, voice="LR", dead=lambda t: False):
    """One text or position with answers, no more tries than end by `until` (at least one)."""
    fwd, back = (tr.ab, tr.ba) if way == 0 else (tr.ba, tr.ab)
    n, t0, soft, done, air = blind.WORDS[kind + "0" if kind == "text" else "pos0"], t, [], np.nan, 0.
    luck, a = r.uniform(size=n), None
    long, ans = blind.airtime("text0" if kind == "text" else "pos0", blind.COPIES), blind.airtime("ack", blind.COPIES)
    pred, k = np.nan, 0
    while k < 4 and (k == 0 or t + long + ans + .2 <= until) and t + long + ans + 1 < fwd.size * STEP_S:
        x = data._level(fwd, t, blind.COPIES * (n + 1), "two").reshape(blind.COPIES, n + 1)
        if dead(t):
            x = x * 0 + 20.
        hit = r.uniform(size=blind.COPIES) < _sees(x[:, 0])
        if hit.any():
            soft.extend(x[int(np.argmax(hit)):, 1:])
            b = L.ber(np.concatenate(x[int(np.argmax(hit)):]), "two")
            seen = L.equivalent(np.maximum(b + np.sqrt(b * (1 - b) / 184) * r.normal(size=b.size), 0), "two")
            pred = float(np.mean(1 - L.p_right(voice, seen - L.impair_db(voice, tr.offset_hz, tr.ppm))))
        t, air = t + long, air + long
        whole = bool(soft) and bool((luck < p_blind(soft)).all())
        if whole and np.isnan(done):
            done = t - t0
        a = False
        if whole and hit.any():
            y = data._level(back, t + .2, blind.COPIES * 2, "two").reshape(blind.COPIES, 2)
            if dead(t):
                y = y * 0 + 20.
            h = r.uniform(size=blind.COPIES) < _sees(y[:, 0])
            a = h.any() and r.uniform() < p_blind(y[int(np.argmax(h)):, 1:])[0]
            air += ans
        t, k = t + .2 + ans + .3, k + 1
        if a:
            break
    return Exchange(not np.isnan(done), bool(a), done, air, pred if a else np.nan)


# ---------------------------------------------------------------- a conversation
class Fixes:
    """GPS at one station: a fix every second, but for outages. Age of the newest at a time."""

    def __init__(self, r, every_s=300., lo=20., hi=240.):
        t, self.out = r.exponential(every_s), []
        while t < MINUTES * 60:
            d = r.uniform(lo, hi)
            self.out.append((t, t + d))
            t += d + r.exponential(every_s)

    def age(self, t):
        return next((t - a for a, b in self.out if a <= t < b), t % 1.)


VALID_S = 90.                                   # as the vehicle gateway: valid under 90 s


def run(c: Conversation, rules, voice="LR", seed=0, quiet=(), consent=(True, True)):
    """-> one dict per turn. quiet: stations that never talk (they listen, and answer a text). Voice usability of a turn is known to the scorer
    whether or not voice was used, so detection is judged against the same truth for every rule."""
    st = [Station(rules), Station(rules)]
    gps = [Fixes(np.random.default_rng([c.seed, w, 71])) for w in (0, 1)]
    boots, out = sorted(c.tr.reboot), []
    last = [None, None]                         # what each station heard of the peer's last voice turn: (number, usable, at)
    num = [0, 0]                                # voice turns sent
    for i, (t, n, w) in enumerate(c.turns):
        if w in quiet:
            continue
        while boots and boots[0][0] <= t:
            _, who = boots.pop(0)
            st[who], last[who], num[who] = Station(rules), None, 0
        me, you, r = st[w], st[1 - w], np.random.default_rng([c.seed, i, 72])
        share = float(c.blocks(i, voice).mean())
        usable = share >= USABLE
        state = me.state
        go = {"truth": not usable, "none": False}.get(rules.evidence, state == FAILED or state in OFFERS and not rules.keep_voice)
        check = not go and state in OFFERS and rules.evidence in ("report", "own")          # voice as before, and a text to find out
        row = dict(turn=i, t=t, way=w, usable=usable, voice_share=share, state=state, data=go, check=check, bad=me.bad)

        def tell():
            """What I say of the peer's voice: "your turn number x, (un)usable", or "not your last one". It rides in a voice turn's report
            field and in the 4 spare bits of the index byte of every data frame."""
            if rules.evidence != "report" or not num[1 - w] or you.judged == num[1 - w] or c.fb[i, 0] < c.tr.fb_loss:
                return
            k, you.judged = last[w], num[1 - w]
            you.verdict(k is not None and t - k[2] <= rules.stale_s and (k[0] - num[1 - w]) % 4 == 0 and k[1], t + n)       # noqa: B023
        if not go:
            num[w] += 1
            me.said()
            g = c.got(i, voice)
            if g.opened:
                you.hears(t + n)
                if rules.evidence == "own":
                    you.verdict(usable, t + n)
                if g.report:
                    tell()
                last[1 - w] = (num[w], usable, t + n)
        dead = lambda s, b=c.tr.reboot: any(at <= s < at + 10 for at, _ in b)      # noqa: E731
        if go or check or rules.evidence == "none":                                      # with "none": what data would have done, not used
            e = exchange(c.tr, t, w, "text", r, t if check else t + n, voice, dead)
            row.update(text=e.delivered, text_ok=e.confirmed, text_s=e.seconds, airtime=e.airtime)
            age = gps[w].age(t)
            if not consent[w]:
                row["position"] = "no consent"
            elif age >= VALID_S:
                row["position"] = "no valid fix"
            else:
                p = exchange(c.tr, t, w, "position", r, t + n, voice, dead)
                row["position"] = "confirmed" if p.confirmed else "arrived, unknown to the sender" if p.delivered else "not delivered"
                row["age"], row["pos_airtime"] = age + p.seconds, p.airtime     # the copies must be equal to be added: the fix is not renewed between tries
        if go or check:
            if e.confirmed:
                me.answer(e.loss, t + n)
            else:
                me.no_answer(t + n)
            if e.delivered:
                you.hears(t + n)
                tell()
        out.append(row)
    return out


def score(rows):
    """Detection against truth, and what got through."""
    by = [[r for r in rows if r["way"] == w] for w in (0, 1)]
    good, bad = [r for r in rows if r["usable"]], [r for r in rows if not r["usable"]]
    find, back, episodes, missed = [], [], 0, 0
    for q in by:
        for want, box in ((False, find), (True, back)):                         # runs of at least two alike turns
            i = 0
            while i < len(q):
                j = i
                while j < len(q) and q[j]["usable"] == want:
                    j += 1
                if j - i >= 2 and (want is False or q[i]["data"] or q[i]["check"]):
                    hit = next((r["t"] for r in q[i:j] if (r["data"] or r["check"]) != want), None)
                    if want is False:
                        episodes, missed = episodes + 1, missed + (hit is None)
                    if hit is not None:
                        box.append(hit - q[i]["t"])
                i = max(j, i + 1)
    d = [r for r in rows if r["data"]]
    dead = [r for r in rows if r["state"] == SILENT and (r["data"] or r["check"])]
    return dict(turns=len(rows), unusable=len(bad), false=sum(r["data"] for r in good), usable=len(good), not_offered=sum(not r["data"] and not r["check"] for r in bad), checked_though_usable=sum(r["check"] for r in good), episodes=episodes, episodes_missed=missed, find=find, back=back,
                through=sum(r["text"] if r["data"] else r["usable"] or r["check"] and r["text"] for r in rows), checks=sum(r["check"] for r in rows), data=len(d), confirmed=sum(r["text_ok"] for r in d), unknown=sum(r["text"] and not r["text_ok"] for r in d), lost=sum(not r["text"] for r in d),
                airtime=sum(r["airtime"] for r in rows if r["data"] or r["check"]), silent=len(dead), silent_but_worked=sum(r["text"] for r in dead))
