# SPDX-License-Identifier: MIT
"""One HD DATA station: a queue, the ARQ machines, the durable store and a radio behind rawif.RawHost. No threads and no clock of its own.

Order on the radio: answers first, then cancels, then the one active transfer. A station that hears others keeps quiet for a moment, so that the
sender of a running transfer always goes first. Every burst, answers included, asks `permit` before it leaves; in the Gateway that is the
transmit gate."""
from __future__ import annotations

import collections
import math
import random
import sqlite3
from dataclasses import dataclass, replace

from . import arq, objects, rawif
from . import wire as W
from .arq import CANCELLED, DELIVERED, FINAL, INTERRUPTED, REJECTED, SENDING, UNKNOWN, WAITING
from .store import HELD, QUEUED, Store

COMPUTER = arq.Limits(max_object=65536, max_partials=8, partial_ttl_s=86400.0, remember=1024)
MEANING = {
    QUEUED: "Waiting to be sent.",
    HELD: "Was waiting when the program stopped, or waited too long. Nothing is sent until you release it.",
    SENDING: "Being sent. Missing parts are repeated.",
    WAITING: "Sent; waiting for the receiving station's answer.",
    DELIVERED: "The receiving station checked and stored the whole object.",
    UNKNOWN: "May or may not have arrived. Nothing is repeated automatically.",
    INTERRUPTED: "Did not arrive whole. Can be resumed.",
    REJECTED: "The receiving station did not take it.",
    CANCELLED: "Cancelled here.",
}


def _title(o):
    try:
        v = o.value()
    except objects.ObjectError:                                             # the receiver will refuse it; showing it must not fail
        return ""
    return v["name"] if o.kind == objects.FILE else v["text"][:80] if o.kind == objects.TEXT else ""


@dataclass
class Job:
    id: int
    peer: int
    obj: objects.Object
    data: bytes
    mcs: int
    session: int
    state: str = QUEUED
    sender: arq.Sender | None = None
    air_s: float = 0.0
    created: float = 0.0
    updated: float = 0.0
    unsent: object = None                    # a burst the radio refused
    tries: int = 0
    due: bool = False                        # the wait for an answer is over
    blocked: str = ""
    since: float = 0.0                       # asked for, or last allowed to go on air


class Station:
    # seconds after the end of our burst in which an answer must have ended: both turnarounds, the answer, the host links
    ANSWER_S = .15 + W.air_s(2) + .25
    RADIO_ANSWER_S = 3.0                     # the same for a real radio: it listens before it answers (CSMA), as the firmware's own sender waits
    BUSY_LIMIT, BLOCK_RETRY_S = 40, 5.0
    STALE_S = 1800.0                         # what waited this long for its turn or the permission is not sent by itself any more

    def __init__(self, me: int, transport, store: Store, clock, at, *, mcs=3, policy=arq.Policy(), limits=COMPUTER, answer=True, permit=None,
                 on_event=None, seed=None, radio_tx=False):
        self.radio_tx = radio_tx                                           # rawif.RawHost: a real radio, on its operator's permission
        self.me, self.store, self.clock, self.at, self.mcs, self.policy = me, store, clock, at, mcs, policy
        self.permit = permit or (lambda seconds: "")                       # -> "" or the reason why not
        self.on_event = on_event or (lambda kind, info: None)
        self.rng = random.Random(seed)
        self.t0 = clock()
        self.rx = arq.Receiver(me, self._accept, limits, answer)
        store.attach(self.rx, limits)
        self.jobs: dict[int, Job] = {}
        self.active: Job | None = None
        self.answers, self.cancels = collections.deque(), collections.deque()
        self.tx = None                                                     # (burst id, message, job or None, tries)
        self.quiet_until = self.heard = -math.inf
        self.stats = {"tx_air_s": 0.0, "answers_dropped": 0, "store_errors": 0, "duplicates": 0, "unread_bursts": 0}
        self._timer = 0
        self.stopped = False
        self._restore()
        self.radio = self._raw(transport)
        self.radio.open()

    def _raw(self, transport):
        h = rawif.RawHost(transport, self._on_tx, self._on_rx, self._on_activity, radio_tx=self.radio_tx)
        h.answering = self.radio_tx and self.rx.answer
        return h

    @property
    def now(self):
        up = self.store.base + self.clock() - self.t0
        self.store.tick(up)
        return up

    def _restore(self):
        for r in self.store.outgoing():
            if not r["data"]:                       # a position that was not kept: nothing to send it from
                continue
            j = Job(r["id"], r["peer"], objects.unpack(r["data"]), r["data"], r["mcs"], r["session"], r["state"], air_s=r["air_s"], created=r["created"],
                    updated=r["updated"])
            if r["sender"]:
                j.sender = arq.Sender.load(self.me, j.peer, j.data, r["sender"], self.policy)
                j.state = j.sender.state
            elif j.state == QUEUED:
                j.state = HELD
            if j.state != r["state"]:
                self._save(j)
            self.jobs[j.id] = j

    # ---- the operator's actions ----------------------------------------------------------------------------------------
    def send(self, peer: int, obj: objects.Object, mcs=None) -> int:
        if peer == self.me or not 0 < peer < 0xFFFFFFFFFFFF:
            raise ValueError("HD DATA needs one other station as its destination; there is no broadcast")
        data = obj.pack()
        arq.Sender(self.me, peer, data, 0, mcs or self.mcs, self.policy)    # checks the size
        return self._enqueue(peer, obj, data, mcs or self.mcs)

    def _enqueue(self, peer, obj, data, mcs):
        s = self.store.next_session()
        j = Job(self.store.add_outgoing(peer, obj, mcs, s), peer, obj, data, mcs, s, created=self.store.wall())
        j.since = self.store.wall()
        self.jobs[j.id] = j
        self._changed(j)
        self.at(0, self._kick)
        return j.id

    def release(self, i):
        j = self._need(i, HELD)
        j.since = self.store.wall()
        self._to(j, QUEUED)

    def resume(self, i):
        """Ask the receiver what it has, then send only that. For INTERRUPTED and UNKNOWN."""
        j = self._need(i, INTERRUPTED, UNKNOWN)
        j.sender.resume()
        j.due, j.unsent, j.since = True, None, self.store.wall()
        self._to(j, QUEUED)

    def send_again(self, i, mcs=None) -> int:
        """A new transfer of the same object, perhaps at a slower and sturdier rate. It keeps its object id: if it did arrive before, the other
        station shows it once."""
        j = self._need(i, INTERRUPTED, UNKNOWN, REJECTED, CANCELLED)
        return self._enqueue(j.peer, j.obj, j.data, mcs or j.mcs)

    def cancel(self, i):
        j = self._need(i, QUEUED, HELD, SENDING, WAITING)
        if j.sender:
            if j.state == WAITING:
                self._leave_room()
            m = j.sender.cancel()
            if m and not self.stopped:
                self.cancels.append(m)
        if self.active is j:
            self.active = None
        self._to(j, CANCELLED)

    def _leave_room(self):
        """A cancelled burst is still answered: do not talk over the answer."""
        self.quiet_until = max(self.quiet_until, self.now + self.answer_s)

    @property
    def answer_s(self):
        i = self.radio.info
        return self.ANSWER_S if not i or i["flags"] & rawif.CAP_SIMULATED else self.RADIO_ANSWER_S

    def _need(self, i, *states):
        j = self.jobs.get(i)
        if j is None:
            raise KeyError(i)
        if j.state not in states:
            raise ValueError(f"not possible while the transfer is {j.state}")
        return j

    def stop(self):
        """Nothing leaves any more; what was running stays in the store and is INTERRUPTED or UNKNOWN at the next start."""
        self.stopped = True
        if self.tx:
            self.radio.abort()

    # ---- bookkeeping ----------------------------------------------------------------------------------------------------
    def _save(self, j):
        self.store.save_outgoing(j.id, j.state, j.sender and j.sender.save(), j.air_s)

    def _to(self, j, state):
        j.state = state
        self._save(j)
        self._changed(j)
        self.at(0, self._kick)

    def _changed(self, j):
        j.updated = self.store.wall()
        self.on_event("transfer", self.snapshot(j))

    def _sync(self, j):
        """After the state machine moved."""
        j.state = j.sender.state
        if j.state in FINAL and self.active is j:
            self.active = None
        self._save(j)
        self._changed(j)

    def snapshot(self, j) -> dict:
        s = j.sender
        total = s.total if s else W.frame_count(len(j.data), j.mcs)
        got = s.confirmed_frames if s else 0
        done = min(len(j.data), got * W.MCS[j.mcs])
        return {"id": j.id, "object_id": j.obj.object_id, "peer": j.peer, "kind": j.obj.kind_name, "title": _title(j.obj), "bytes": len(j.data), "mcs": j.mcs, "session": j.session,
                "state": j.state, "meaning": MEANING[j.state], "reason": s.reason if s else "", "blocked": j.blocked, "final": j.state in FINAL,
                "frames": total, "confirmed": got, "bytes_confirmed": done, "percent": 100 * got // total,
                "block": s.block + 1 if s else 0, "blocks": -(-total // W.WINDOW), "rate_bps": round(8 * done / j.air_s) if j.air_s else 0, "air_s": round(j.air_s, 2), "can_resume": j.state in (INTERRUPTED, UNKNOWN),
                "can_send_again": j.state in (INTERRUPTED, UNKNOWN, REJECTED, CANCELLED), "created": j.created, "updated": j.updated,
                **({k: s.stats[k] for k in ("repeats", "queries", "answers", "bursts", "restarts")} if s else {})}

    def transfers(self):
        return [self.snapshot(j) for j in self.jobs.values()]

    def receiving(self):
        """Objects that are only partly here."""
        return [{"peer": p.key[0], "bytes": p.size, "held": p.held, "percent": 100 * p.held // p.size, "age_s": round(max(0.0, self.now - p.t), 1)}
                for p in self.rx.partials.values()]

    @property
    def idle(self):
        return not (self.tx or self.answers or self.cancels or self.active or any(j.state == QUEUED for j in self.jobs.values()))

    # ---- transmit --------------------------------------------------------------------------------------------------------
    def _kick(self):
        if self.tx or self.stopped:
            return
        while self.answers:
            m, born, tries = self.answers.popleft()
            if self.now - born < 2 and self._put(m, None, tries):          # older: the sender has asked again or will
                return
            self.stats["answers_dropped"] += 1
        wait = self.quiet_until - self.now
        if wait > 0:
            self._later(max(wait, .001))                                    # not less: a rounding error must not stop the clock
            return
        if self.cancels:
            if self._put(self.cancels.popleft(), None, 99):
                return
        j = self.active = self.active or next((j for j in self.jobs.values() if j.state == QUEUED), None)
        if not j:
            return
        if j.tries == 0 and not -60 <= self.store.wall() - j.since <= self.STALE_S:   # the operator's time, not a simulated radio's; a clock set back: unknown
            self._stale(j)
            return
        if j.sender is None:
            j.sender = arq.Sender(self.me, j.peer, j.data, j.session, j.mcs, self.policy)
            j.state = SENDING
        if self.radio.info:                                                 # a radio may take shorter bursts than the protocol allows
            j.sender.policy = replace(self.policy, burst_frames=max(1, min(self.policy.burst_frames, self.radio.info["max_frames"] - 2)))
        if j.sender.state == WAITING and not j.due and j.unsent is None:
            return
        need = W.air_s(2 + min(len(j.sender.missing), j.sender.policy.burst_frames)) if j.sender.state == SENDING else W.air_s(2)
        why = self.permit(need)
        if why:
            if why != j.blocked:
                j.blocked = why
                self._changed(j)
            self._later(self.BLOCK_RETRY_S)
            return
        j.blocked, j.since = "", self.store.wall()
        m = j.unsent
        if m is None:
            m = j.sender.next(self.now)
            j.due, j.tries = False, 0
            self._sync(j)                                                   # durable before it is on air
            if m is None:
                self.at(0, self._kick)
                return
        j.unsent = m
        self._put(m, j, j.tries, asked=True)

    def _stale(self, j):
        """It was asked for long ago, and only now it could go on air: that is the operator's decision again."""
        self.active, j.blocked = None, "waited_too_long"
        if j.sender is None or j.sender.top < 0:
            j.sender = j.unsent = None
            self._to(j, HELD)
        else:
            j.sender.give_up("waited_too_long")
            self._sync(j)
            self.at(0, self._kick)

    def _put(self, m, job, tries, asked=False):
        frames = W.encode(m)
        if not asked and self.permit(W.air_s(len(frames))):
            return False
        self.tx = (self.radio.transmit(frames), m, job, tries)
        burst = self.tx[0]
        self.at(W.air_s(len(frames)) + 6, lambda: self._lost(burst))        # the radio must have reported by then
        return True

    def _later(self, s):
        self._timer += 1
        n = self._timer
        self.at(s, lambda: n == self._timer and self._kick())

    def _lost(self, burst):
        if self.tx and self.tx[0] == burst:
            self._on_tx(burst, rawif.DONE, "no_report", -math.inf)          # it may have been on air: treated as sent, never repeated blindly

    def _on_tx(self, burst, state, reason, t):
        if not self.tx or self.tx[0] != burst or state not in rawif.FINAL:
            return
        _, m, j, tries = self.tx
        self.tx = None
        if state == rawif.DONE or state == rawif.ABORTED:                   # an aborted burst may have been on air: a question follows, never data
            air = W.air_s(2 + (len(m.frames) if isinstance(m, W.Data) else 0))
            self.stats["tx_air_s"] += air
            if j:
                j.air_s += air
                j.unsent = None
                if j.sender.final:
                    self._leave_room()
                else:
                    j.sender.last_air_end = t                               # the radio's clock, as in the time of an answer
                    self._await(j)
        elif j is None:
            if tries < 3 and reason == "channel_busy" and not isinstance(m, W.Control):
                self.at(.2 + .3 * self.rng.random(), lambda: (self.answers.append((m, self.now, tries + 1)), self._kick()))
        elif not j.sender.final:
            busy = reason in ("channel_busy", "radio_busy")
            j.tries += busy
            if j.tries > self.BUSY_LIMIT:
                j.unsent, j.due = None, True                                # as if it had been lost: the limits of the ARQ end it
            j.blocked = "" if busy else reason or "refused"
            self._changed(j)
            self._later(.3 + 1.2 * self.rng.random() if busy else self.BLOCK_RETRY_S)
            if self.answers:
                self.at(0, self._kick)
            return
        self._kick()

    def _await(self, j):
        n = j.sender.stats["bursts"], j.sender.stats["queries"]

        def over(start=self.now):
            if self.active is not j or j.sender.final or j.sender.state != WAITING or (j.sender.stats["bursts"], j.sender.stats["queries"]) != n:
                return
            if (self.tx or self.now - self.heard < .3) and self.now - start < 30:
                self.at(.2, lambda: over(start))                            # something is on air: it may be the answer
                return
            j.due = True
            self._kick()
        self.at(self.answer_s + j.sender.wait_s(), over)

    # ---- receive ---------------------------------------------------------------------------------------------------------
    def _on_activity(self):
        self.heard = self.now

    def _on_rx(self, frames, started):
        if self.stopped:
            return
        m = W.decode_burst(frames, self.me)
        if isinstance(m, W.Ack):
            j = self.active
            if j and j.sender and j.unsent is None and j.sender.on_ack(m, started):
                j.due = False
                self._sync(j)
                self._kick()
            return
        self.quiet_until = max(self.quiet_until, self.now + W.air_s(2) + .8 + self.rng.random())   # the other station has the floor
        if m is None:
            self.stats["unread_bursts"] += 1                                # damaged, a voice call, or for another station
        else:
            try:
                a = self.rx.on(m, self.now)
            except (OSError, sqlite3.Error) as e:
                self.stats["store_errors"] += 1
                self.on_event("store_error", {"error": str(e)})
                a = None                                                    # not stored, so not confirmed
            if isinstance(m, W.Data):
                self.on_event("receiving", {"peer": m.src})
            if a:
                self.answers = collections.deque(x for x in self.answers if (x[0].dst, x[0].session) != (a.dst, a.session))
                self.answers.append((a, self.now, 0))
        self._kick()

    def _accept(self, key, data):
        try:
            o = objects.unpack(data)
        except objects.ObjectError as e:
            self.on_event("refused", {"peer": key[0], "reason": str(e)})
            return False
        if self.store.inbox_full():
            self.on_event("refused", {"peer": key[0], "reason": "inbox is full"})
            return False
        i = self.store.deliver(key, o, data)
        if i is None:
            self.stats["duplicates"] += 1
        else:
            self.on_event("received", {"id": i, "peer": key[0], "object_id": o.object_id, "kind": o.kind_name, "bytes": len(data)})
        return True

    def inbox(self):
        return self.store.inbox()


class ReceiveOnly(RuntimeError):
    """This station has no transmitter."""


class ListenStation(Station):
    """A station that can only receive. Its radio side is a RawReceiver, which has no transmit function; answers are never built, so none can
    wait anywhere; and every action that would lead to a transmission raises ReceiveOnly."""

    def __init__(self, me, transport, store, clock, **kw):
        super().__init__(me, transport, store, clock, lambda s, call: None, answer=False, **kw)

    def _raw(self, transport):
        return rawif.RawReceiver(transport, self._on_rx, self._on_activity)

    def _kick(self):
        pass

    def _no(self, *_a, **_k):
        raise ReceiveOnly("receive only: this radio cannot send HD DATA")

    send = send_again = resume = release = cancel = _enqueue = _put = _no
