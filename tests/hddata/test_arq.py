# SPDX-License-Identifier: MIT
"""HOST. The two state machines without air: every promise in arq.py's docstring."""
import itertools
import random

import pytest
from m17link_hd import arq as A
from m17link_hd import wire as W

S, R = 11, 22


class Link:
    """Sender and receiver with a virtual clock. drop(direction, message, n) -> None for the whole burst lost, or the frames that pass."""

    def __init__(self, size=5000, mcs=3, drop=None, policy=A.Policy(), limits=A.Limits(), accept=None, answer=True, seed=1):
        self.t, self.got, self.log, self.n = 1000.0, [], [], 0
        self.data = random.Random(seed).randbytes(size)
        self.drop = drop or (lambda way, m, n: ())
        self.accept = accept or (lambda key, b: self.got.append(b) or True)
        self.limits, self.answer = limits, answer
        self.rx = self.receiver()
        self.rx.memory_from = 0.0                      # has been running for a while
        self.tx = A.Sender(S, R, self.data, 7, mcs, policy)

    def receiver(self):
        return A.Receiver(R, lambda k, b: self.accept(k, b), self.limits, self.answer, self.t)

    def step(self):
        m = self.tx.next(self.t)
        if m is None:
            return False
        self.log.append(m)
        n = len(m.frames) if isinstance(m, W.Data) else 0
        self.t += W.air_s(2 + n) + .15
        self.n += 1
        lost = self.drop(">", m, self.n)
        a = None
        if lost is not None:
            a = self.rx.on(A.with_frames(m, m.frames.keys() - set(lost)) if isinstance(m, W.Data) else m, self.t)
        started = self.t
        self.t += W.air_s(2) + .15
        if a is not None and self.drop("<", a, self.n) is not None:
            self.tx.on_ack(a, started)
        else:
            self.t += self.tx.wait_s()
        return True

    def run(self, steps=400):
        for _ in range(steps):
            if not self.step():
                return self.tx.state
        raise AssertionError("does not end")


@pytest.mark.parametrize("size", [1, 33, 34, 35, 88 * 34, 88 * 34 + 1, 20000])
@pytest.mark.parametrize("mcs", [1, 2, 3])
def test_clean(size, mcs):
    k = Link(size, mcs)
    assert k.run() == A.DELIVERED and k.got == [k.data]
    assert k.tx.stats["repeats"] == k.tx.stats["queries"] == 0 and k.tx.confirmed_frames == k.tx.total == k.tx.stats["data_frames"]


@pytest.mark.parametrize("seed", range(25))
def test_random_losses(seed):
    r = random.Random(seed)
    p = r.choice([.05, .3, .6])

    def drop(way, m, n):
        if r.random() < p / 2:
            return None
        return [i for i in getattr(m, "frames", ()) if r.random() < p]
    k = Link(r.randrange(1, 15000), r.choice([1, 2, 3]), drop)
    end = k.run()
    assert end in A.FINAL and (k.got in ([], [k.data]))
    if end == A.DELIVERED:
        assert k.got == [k.data]
    if end == A.INTERRUPTED:
        assert k.got == []


def test_repeats_exactly_what_is_missing():
    k = Link(88 * 34, drop=lambda w, m, n: [3, 50] if n == 1 and w == ">" else ())
    k.run()
    assert set(k.log[1].frames) == {3, 50} and k.tx.stats["repeats"] == 2


def test_lost_answer_costs_a_question_not_data():
    k = Link(drop=lambda w, m, n: None if (w, n) == ("<", 1) else ())
    assert k.run() == A.DELIVERED and len(k.got) == 1
    assert k.log[1].op == W.QUERY and k.tx.stats["repeats"] == 0


def test_first_burst_lost_restarts_on_the_receivers_proof():
    k = Link(2900, drop=lambda w, m, n: None if n == 1 and w == ">" else ())
    assert k.run() == A.DELIVERED and k.tx.stats["restarts"] == 1 and k.got == [k.data]


def test_receiver_forgot_is_unknown_and_nothing_is_repeated():
    k = Link(2900, drop=lambda w, m, n: None if (w, n) == ("<", 1) else ())
    k.step()
    assert k.got == [k.data]                         # delivered, the answer was lost, and now the receiver restarts
    k.rx = k.receiver()
    assert k.run() == A.UNKNOWN and k.tx.reason == "receiver_forgot" and len(k.got) == 1


def test_silence_in_the_middle_is_interrupted_then_resumed():
    dead = [True]
    k = Link(9000, drop=lambda w, m, n: None if n > 1 and dead[0] else ())
    assert k.run() == A.INTERRUPTED and k.tx.reason == "no_answer" and k.tx.confirmed_frames == 88
    dead[0] = False
    before = k.tx.stats["data_frames"]
    k.tx.resume()
    assert k.run() == A.DELIVERED and k.got == [k.data]
    assert isinstance(k.log[-1], W.Data) and before + k.tx.total - 88 >= k.tx.stats["data_frames"] - 88


def test_silence_after_the_last_block_is_unknown():
    k = Link(2900, answer=False)
    assert k.run() == A.UNKNOWN and k.got == [k.data] and sum(isinstance(m, W.Data) for m in k.log) == 1
    assert k.tx.stats["queries"] == 3


def test_resume_of_an_unknown_that_arrived():
    dead = [True]
    k = Link(2900, drop=lambda w, m, n: None if w == "<" and dead[0] else ())
    assert k.run() == A.UNKNOWN
    dead[0] = False
    k.tx.resume()
    assert k.run() == A.DELIVERED and len(k.got) == 1 and k.tx.stats["repeats"] == 0


def test_partial_expired_in_a_later_block_waits_for_the_operator():
    dead = [True]
    k = Link(9000, drop=lambda w, m, n: None if n > 1 and dead[0] else ())
    assert k.run() == A.INTERRUPTED
    k.t += 200
    dead[0] = False
    k.tx.resume()
    assert k.run() == A.INTERRUPTED and k.tx.reason == "receiver_lost_partial" and k.tx.restart_ok
    assert k.tx.top == 88 + 87                                              # the second block was on air once, the third never
    k.tx.resume()
    assert k.run() == A.DELIVERED and k.got == [k.data] and k.tx.stats["restarts"] == 1


def test_a_link_that_never_gets_better_ends():
    k = Link(2900, drop=lambda w, m, n: list(getattr(m, "frames", ())))
    assert k.run() == A.INTERRUPTED and k.tx.reason == "no_progress" and k.got == [] and k.tx.stats["bursts"] == 8


def test_slow_progress_goes_on_and_is_bounded():
    k = Link(2900, drop=lambda w, m, n: sorted(getattr(m, "frames", ()))[3:])
    assert k.run() == A.DELIVERED and k.tx.stats["bursts"] == 29
    k = Link(2900, drop=lambda w, m, n: sorted(getattr(m, "frames", ()))[1:])
    assert k.run() == A.INTERRUPTED and k.tx.stats["bursts"] == 40


def test_late_answer_to_an_earlier_burst_is_ignored():
    s = A.Sender(S, R, bytes(9000), 7)
    s.next(0.0)
    old = W.Ack(R, S, 7, 3, 0, got=frozenset({0}))
    assert not s.on_ack(old, started=.1) and s.state == A.WAITING
    assert s.on_ack(old, started=10.0) and s.state == A.SENDING and len(s.missing) == 87


@pytest.mark.parametrize("bad", [dict(src=99), dict(dst=99), dict(session=8), dict(flags=W.COMPLETE, crc=1), dict(block=1)])
def test_answers_that_are_not_for_this_transfer(bad):
    s = A.Sender(S, R, bytes(9000), 7)
    s.next(0.0)
    assert not s.on_ack(W.replace(W.Ack(R, S, 7, 3, 0), **bad), 10) and s.state == A.WAITING


def test_refusals():
    for limits, accept, reason in ((A.Limits(max_object=100), None, "too_large"), (A.Limits(), lambda k, b: False, "not_accepted")):
        k = Link(2900, limits=limits, accept=accept)
        assert k.run() == A.REJECTED and k.tx.reason == reason and k.got == [] and len(k.log) == 1
        assert k.rx.on(k.log[0], k.t).flags == W.REFUSED                  # a repeat gets the same answer


def test_busy_receiver_keeps_the_running_transfer():
    k = Link(9000)
    k.step()
    other = A.Sender(33, R, bytes(9000), 1)
    assert k.rx.on(other.next(0), k.t).reason == W.R_BUSY
    assert k.run() == A.DELIVERED


def test_whole_object_check():
    k = Link(2900)
    m = k.tx.next(0)
    m.frames[4] = bytes(34)                                                # a frame whose CRC-16 passed by chance
    assert k.rx.on(m, 1).reason == W.R_DAMAGED and k.got == [] and k.rx.partials == {}


def test_store_failure_is_never_reported_as_delivered():
    broken = [True]

    def accept(key, b):
        if broken[0]:
            raise OSError("disk full")
        k.got.append(b)
        return True
    k = Link(2900, accept=accept)
    m = k.tx.next(k.t)
    with pytest.raises(OSError):
        k.rx.on(m, k.t)
    broken[0] = False
    assert k.run() == A.UNKNOWN or k.got == [k.data]


def restarted(size, mcs=3):
    s = A.Sender(S, R, bytes(size), 7, mcs)
    s.next(0)
    t = A.Sender.load(S, R, s.data, s.save())
    assert t.reason == "program_restarted" and t.final and t.next(0) is None
    t.resume()
    assert t.next(1000).op == W.QUERY
    t.on_ack(W.Ack(R, S, 7, mcs, 0, W.NOT_SEEN, memory_s=10**9), 2000)
    return s, t


def test_program_restart_after_everything_was_sent():
    """The transfer's age is unknown now, so no receiver memory is long enough to prove anything."""
    s, t = restarted(2900)
    assert t.state == A.UNKNOWN and t.reason == "receiver_forgot"


def test_program_restart_before_everything_was_sent():
    """Nobody can have the whole object, so a receiver that knows nothing gets it from the beginning."""
    s, t = restarted(9000)
    assert t.state == A.SENDING and t.stats["restarts"] == 1 and len(t.next(1001).frames) == 88 and t.stats["repeats"] == 88


def test_cancel():
    k = Link(9000)
    k.step()
    m = k.tx.cancel()
    assert m.op == W.CANCEL and k.rx.on(m, k.t) is None and k.rx.partials == {} and k.tx.state == A.CANCELLED and k.tx.reason == ""
    assert A.Sender(S, R, b"x", 1).cancel() is None
    k = Link(100)
    k.tx.next(0)
    k.tx.cancel()
    assert k.tx.reason == "may_have_arrived"


def test_receiver_memory_is_bounded_and_honest():
    k = Link(limits=A.Limits(remember=2))
    for i in range(5):
        s = A.Sender(S, R, bytes([i + 1]), i)
        k.rx.on(s.next(0), k.t + i)
    assert len(k.rx.done) == 2 and k.rx.memory_from == k.t + 2
    q = k.rx.on(W.Control(S, R, 0, W.QUERY, 0, 5), k.t + 10)
    assert q.flags == W.NOT_SEEN and q.memory_s == 8                       # not 10: the third object is forgotten


def test_smaller_bursts():
    k = Link(9000, policy=A.Policy(burst_frames=20))
    assert k.run() == A.DELIVERED and max(len(m.frames) for m in k.log) == 20 and k.tx.stats["repeats"] == 0


def test_bounds():
    for bad in (b"", bytes(88 * 256 * 34 + 1)):
        with pytest.raises(ValueError):
            A.Sender(S, R, bad, 1)
    with pytest.raises(ValueError):
        A.Policy(burst_frames=89)


def test_every_pattern_of_lost_bursts():
    """All 2^10 patterns over the first five exchanges: never two deliveries, never DELIVERED without one, never INTERRUPTED after one."""
    for pat in itertools.product((0, 1), repeat=10):
        k = Link(5000, policy=A.Policy(query_wait_s=(1, 1)), drop=lambda w, m, n: None if n <= 5 and pat[2 * n - 2 + (w == "<")] else ())
        end = k.run()
        assert k.got in ([], [k.data])
        assert (end != A.DELIVERED or k.got) and (end != A.INTERRUPTED or not k.got)
