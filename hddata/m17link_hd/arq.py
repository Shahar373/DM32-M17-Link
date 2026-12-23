# SPDX-License-Identifier: MIT
"""HD DATA selective repeat: one sender and one receiver state machine. No I/O, no threads, no own clock.

Promises the machines keep (tests/hddata/test_arq.py):
  * a data frame is repeated only if a bitmap says it is missing, or the receiver proves that it never delivered the object;
  * silence is answered with a question, never with data. When the questions run out the result is final;
  * DELIVERED:   the receiver checked, stored and accepted the whole object and said so;
    INTERRUPTED: the object did not arrive whole. Sending it again cannot deliver it twice;
    UNKNOWN:     it may or may not have arrived. Nothing is repeated automatically;
    REJECTED:    the receiver said it does not have it and will not take it.
  * a receiver delivers one (source, session, CRC-32) once.

`now` is a monotonic time in seconds of the station that calls. Times of two stations are never compared, only durations."""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field, replace

from . import wire as W

SENDING, WAITING = "SENDING", "WAITING"
DELIVERED, UNKNOWN, INTERRUPTED, REJECTED, CANCELLED = "DELIVERED", "UNKNOWN", "INTERRUPTED", "REJECTED", "CANCELLED"
FINAL = {DELIVERED, UNKNOWN, INTERRUPTED, REJECTED, CANCELLED}


@dataclass(frozen=True)
class Policy:
    burst_frames: int = W.WINDOW            # at most this many data frames before the channel opens for an answer
    max_rounds: int = 40                    # data bursts for one block, above the minimum it needs
    max_idle: int = 8                       # data bursts in a row that brought the receiver nothing new
    query_wait_s: tuple = (.5, 1.5, 4.0)    # extra silence before question 1, 2, ...; the length is the number of questions
    proof_margin_s: float = 1.0             # a receiver's memory must exceed the transfer's age by this

    def __post_init__(self):
        if not 1 <= self.burst_frames <= W.WINDOW or min(self.max_rounds, self.max_idle) < 1 or not self.query_wait_s:
            raise ValueError("policy out of range")


class Sender:
    SAVED = ("session", "mcs", "state", "block", "top", "reason", "restart_ok", "stats")

    def __init__(self, src: int, dst: int, data: bytes, session: int, mcs: int = 3, policy: Policy = Policy()):
        if not data:
            raise ValueError("an empty object cannot be confirmed")
        if W.frame_count(len(data), mcs) > W.WINDOW * W.MAX_BLOCKS:
            raise ValueError("object too large for one transfer")
        self.src, self.dst, self.data, self.session, self.mcs, self.policy = src, dst, data, session & 0xFFFF, mcs, policy
        self.crc, self.total = zlib.crc32(data), W.frame_count(len(data), mcs)
        self.blocks = -(-self.total // W.WINDOW)
        self.stats = {"data_frames": 0, "repeats": 0, "bursts": 0, "queries": 0, "answers": 0, "restarts": 0}
        self.restart_ok = False
        self.top = -1                                       # the highest frame of the object that was ever sent; the first time goes in order
        self.reason = ""
        self.first_air = self.last_air_end = self.asked_at = None
        self._begin()

    def _begin(self):
        self.state, self.queries = SENDING, 0
        self._block(0)

    def _restart(self):
        """From the first frame, after a proof that the object was not delivered."""
        self.stats["restarts"] += 1
        self._begin()

    def _block(self, b):
        self.block, self.missing, self.rounds, self.idle = b, set(range(self.block_frames(b))), 0, 0

    def block_frames(self, b):
        return min(W.WINDOW, self.total - b * W.WINDOW)

    @property
    def sent_all(self):
        """Every frame was on air at least once, so the receiver may have the whole object."""
        return self.top == self.total - 1

    @property
    def final(self):
        return self.state in FINAL

    @property
    def confirmed_frames(self):
        return self.total if self.state == DELIVERED else self.block * W.WINDOW + self.block_frames(self.block) - len(self.missing)

    def _end(self, state, reason):
        self.state, self.reason = state, reason

    def give_up(self, reason):
        self._end(UNKNOWN if self.sent_all else INTERRUPTED, reason)

    def wait_s(self) -> float:
        """Silence to allow after an unanswered burst before the next question."""
        return self.policy.query_wait_s[min(self.queries, len(self.policy.query_wait_s) - 1)]

    def next(self, now):
        """The next burst, or None when the state is final. Call it only when nothing is awaited any more: in WAITING the call itself means
        that no answer came. Save the state before the burst goes on air."""
        if self.final:
            return None
        if self.state == SENDING:
            limit = self.policy.max_rounds + -(-self.block_frames(self.block) // self.policy.burst_frames) - 1
            if self.rounds >= limit or self.idle >= self.policy.max_idle:
                # the last answer said that frames are missing and nothing was sent since: known to be incomplete
                self._end(INTERRUPTED, "no_progress")
                return None
            pick = sorted(self.missing)[:self.policy.burst_frames]
            size = W.MCS[self.mcs]
            at = self.block * W.WINDOW
            f = {i: self.data[(at + i) * size:(at + i + 1) * size] for i in pick}
            self.stats["bursts"] += 1
            self.stats["data_frames"] += len(f)
            self.stats["repeats"] += sum(at + i <= self.top for i in f)
            self.top = max(self.top, at + max(f))
            self.rounds, self.idle = self.rounds + 1, self.idle + 1
            self.restart_ok = False
            m = W.Data(self.src, self.dst, self.session, self.mcs, self.block, self.block_frames(self.block), len(self.data), self.crc, f)
        else:
            if self.queries >= len(self.policy.query_wait_s):
                self.give_up("no_answer")
                return None
            self.queries += 1
            self.stats["queries"] += 1
            m = W.Control(self.src, self.dst, self.session, W.QUERY, self.block, self.crc)
        self.state = WAITING
        self.asked_at = now
        if self.first_air is None:
            self.first_air = now
        self.last_air_end = now + W.air_s(2 + (len(m.frames) if isinstance(m, W.Data) else 0))
        return m

    def on_ack(self, a: W.Ack, started: float = math.inf):
        """An answer. started: when its signal began; one that began before our last burst ended answers something older and is ignored.

        "Not seen" allows a repeat from the first frame in two cases: some frame has never been sent, so nobody can have the whole object;
        or the receiver's memory is older than this transfer."""
        if self.state != WAITING or (a.src, a.dst, a.session) != (self.dst, self.src, self.session) or started < self.last_air_end:
            return False
        if a.flags & W.COMPLETE:
            if a.crc != self.crc:
                return False
            self.stats["answers"] += 1
            self._end(DELIVERED, "")
            return True
        self.stats["answers"] += 1
        if a.flags & W.REFUSED:
            self._end(REJECTED, W.REASONS.get(a.reason, "refused"))
            return True
        if a.flags & W.NOT_SEEN:
            self.queries = 0
            if self.sent_all and not a.memory_s >= self.asked_at - self.first_air + self.policy.proof_margin_s:
                self.give_up("receiver_forgot")            # it may have delivered the object and lost its memory since
            elif self.block == 0:
                rounds, idle = self.rounds, self.idle                        # still counted: a channel that never delivers ends INTERRUPTED
                self._restart()                             # nothing of the object ever arrived
                self.rounds, self.idle = rounds, idle
            else:
                self.restart_ok = True                      # proven not delivered, but a long repeat is the operator's decision
                self._end(INTERRUPTED, "receiver_lost_partial")
            return True
        if a.block != self.block:
            return False                                    # about another block: it answers nothing, and the questions go on being counted
        self.queries = 0
        missing = set(range(self.block_frames(self.block))) - a.got
        self.idle = self.idle if len(missing) >= len(self.missing) else 0
        self.missing = missing
        if not self.missing:
            if self.block == self.blocks - 1:
                self._end(UNKNOWN, "no_final_report")       # all frames are there but the receiver did not say the object is good
                return True
            self._block(self.block + 1)
        self.state = SENDING
        return True

    def cancel(self):
        """-> the message that tells the receiver to drop its partial, or None. After sent_all the object may have arrived all the same."""
        if self.final:
            return None
        aired = self.top >= 0
        self._end(CANCELLED, "may_have_arrived" if self.sent_all else "")
        return W.Control(self.src, self.dst, self.session, W.CANCEL, self.block, self.crc) if aired else None

    @property
    def can_resume(self):
        return self.state in (INTERRUPTED, UNKNOWN)

    def resume(self):
        """The operator's own action: ask first, repeat only what is missing. No data leaves before an answer."""
        if not self.can_resume:
            raise ValueError(f"cannot resume in state {self.state}")
        restart, self.restart_ok = self.restart_ok, False
        if restart:
            self._restart()
        else:
            self.state, self.queries, self.rounds, self.idle = WAITING, 0, 0, 0
        self.reason = ""

    # ---- a restart of the program -------------------------------------------------------------------------------------
    def save(self) -> dict:
        return {k: getattr(self, k) for k in self.SAVED}

    @classmethod
    def load(cls, src, dst, data, d: dict, policy=Policy()):
        """After a restart nothing is on air and the transfer's age is unknown, so no receiver memory can prove anything."""
        s = cls(src, dst, data, d["session"], d["mcs"], policy)
        s._block(min(int(d["block"]), s.blocks - 1))
        for k in ("state", "top", "reason", "restart_ok"):
            setattr(s, k, d[k])
        s.stats |= d["stats"]
        s.first_air, s.last_air_end = -math.inf, -math.inf
        if s.state in (SENDING, WAITING):
            s.give_up("program_restarted")
        return s


@dataclass
class Partial:
    key: tuple                               # (source, session, CRC-32)
    size: int
    mcs: int
    t: float
    blocks: dict = field(default_factory=dict)  # block -> {index: payload}
    held: int = 0

    def complete(self):
        return self.held >= self.size

    def join(self):
        return b"".join(b[i] for _, b in sorted(self.blocks.items()) for i in sorted(b))


@dataclass(frozen=True)
class Limits:
    max_object: int = 65536
    max_partials: int = 1                    # a handheld has room for one; a computer may keep several
    partial_ttl_s: float = 120.0
    remember: int = 16                       # finished objects
    silent_s: float = 900.0                  # a partial without a word for so long gives its place to a newcomer


class Receiver:
    """accept(source, data) -> bool: store the checked object, or refuse it. COMPLETE is reported only after it returned True, so it must
    have made the object durable by then. answer: the operator's switch for receipts; off = never transmits."""

    def __init__(self, me: int, accept, limits: Limits = Limits(), answer: bool = True, now: float = 0.0, store=None):
        self.me, self.accept, self.limits, self.answer, self.store = me, accept, limits, answer, store
        self.partials: dict[tuple, Partial] = {}
        self.done: dict[tuple, float] = {}                      # key -> when it was finished, oldest first
        self.refused: dict[tuple, int] = {}
        self.memory_from = now
        self.stats = {"objects": 0, "duplicate_frames": 0, "repeated_objects": 0, "expired": 0, "bad_objects": 0, "refused": 0, "peak_bytes": 0}

    def _ack(self, m, **k):
        return W.Ack(self.me, m.src, m.session, getattr(m, "mcs", 1), m.block, **k) if self.answer else None

    def _refuse(self, m, reason, remember=True):
        self.stats["refused"] += 1
        if remember:
            self.refused[m.src, m.session, m.crc] = reason
            while len(self.refused) > self.limits.remember:
                del self.refused[next(iter(self.refused))]
        return self._ack(m, flags=W.REFUSED, reason=reason)

    def expire(self, now):
        for k in [k for k, p in self.partials.items() if now - p.t > self.limits.partial_ttl_s]:
            self._drop(k)
            self.stats["expired"] += 1

    def _drop(self, k):
        if self.partials.pop(k, None) and self.store:
            self.store.partial_drop(k)

    def on(self, m, now):
        """A burst addressed to us whose header was read -> the answer to send, or None."""
        if m.dst != self.me or m.src == self.me:
            return None
        key = (m.src, m.session, m.crc)
        self.expire(now)
        if isinstance(m, W.Control) and m.op == W.CANCEL:
            self._drop(key)
            return None                                         # a cancel is not answered
        if key in self.done:
            self.stats["repeated_objects"] += isinstance(m, W.Data)
            return self._ack(m, flags=W.COMPLETE, crc=m.crc)
        if key in self.refused:
            return self._ack(m, flags=W.REFUSED, reason=self.refused[key])
        p = self.partials.get(key)
        if isinstance(m, W.Control):
            if m.op != W.QUERY:
                return None
            if p is None:
                return self._ack(m, flags=W.NOT_SEEN, memory_s=max(0, int(now - self.memory_from)))
        elif isinstance(m, W.Data):
            if not W.consistent(m):
                return None
            if m.size > self.limits.max_object:
                return self._refuse(m, W.R_TOO_LARGE)
            if p is None:
                if not self.answer:
                    p = self._again(key, m, now)
            if p is None:
                if len(self.partials) >= self.limits.max_partials:
                    # a newcomer never displaces a running transfer, but one that has been silent for long, the emptiest first
                    idle = [q for q in self.partials.values() if now - q.t >= self.limits.silent_s]
                    if not idle:
                        return self._refuse(m, W.R_BUSY, remember=False)
                    self._drop(min(idle, key=lambda q: (q.held, q.t)).key)
                p = self.partials[key] = Partial(key, m.size, m.mcs, now)
            elif (p.size, p.mcs) != (m.size, m.mcs):
                return self._refuse(m, W.R_DAMAGED, remember=False)
            b = p.blocks.setdefault(m.block, {})
            new = {i: x for i, x in m.frames.items() if i not in b}
            self.stats["duplicate_frames"] += len(m.frames) - len(new)
            b.update(new)
            p.t, p.held = now, p.held + sum(map(len, new.values()))
            self.stats["peak_bytes"] = max(self.stats["peak_bytes"], sum(q.held for q in self.partials.values()))
            if p.complete():
                return self._finish(m, p, now)
            if self.store and new:
                self.store.partial_add(p, m.block, new)
        else:
            return None
        p.t = now
        return self._ack(m, got=frozenset(p.blocks.get(m.block, ())))

    def _again(self, key, m, now):
        """Receive only: nobody asks for missing frames, so the same object sent again in a new session fills the gaps of the first time (the
        CRC over the whole object still decides). And a sender that got no answer has long stopped: the oldest partial makes room."""
        old = next((p for k, p in self.partials.items() if (k[0], k[2], p.size, p.mcs) == (m.src, m.crc, m.size, m.mcs)), None)
        if old is None:
            if len(self.partials) >= self.limits.max_partials:
                self._drop(min(self.partials, key=lambda k: self.partials[k].t))
            return None
        self._drop(old.key)
        p = self.partials[key] = Partial(key, m.size, m.mcs, now)
        p.blocks, p.held = old.blocks, old.held
        if self.store:
            for block, frames in p.blocks.items():
                self.store.partial_add(p, block, frames)
        return p

    def _finish(self, m, p, now):
        obj = p.join()
        if len(obj) != p.size or zlib.crc32(obj) != m.crc:
            self.stats["bad_objects"] += 1
            self._drop(p.key)
            return self._refuse(m, W.R_DAMAGED)
        ok = self.accept(p.key, obj)                            # may raise: then nothing is answered and the partial stays
        self._drop(p.key)
        if not ok:
            return self._refuse(m, W.R_NOT_ACCEPTED)
        self.stats["objects"] += 1
        self.done[p.key] = now
        while len(self.done) > self.limits.remember:
            k = next(iter(self.done))
            self.memory_from = max(self.memory_from, self.done.pop(k))   # what was finished up to then may be forgotten
        return self._ack(m, flags=W.COMPLETE, crc=m.crc)


def with_frames(m: W.Data, keep) -> W.Data:
    """The burst as a receiver sees it when only the frames in `keep` passed their CRC."""
    return replace(m, frames={i: p for i, p in m.frames.items() if i in keep})
