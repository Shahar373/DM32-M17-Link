# SPDX-License-Identifier: MIT
"""HOST. The independent review's findings HD-01 to HD-03 (review/fp3-release-readiness at 4c25fee) as tests of the library."""
import pytest

from m17link_hd import arq as A
from m17link_hd import objects as O
from m17link_hd import sim
from m17link_hd import wire as W
from m17link_hd.station import COMPUTER
from m17link_hd.store import HELD


def data(src, session, frames, size=5000):
    return W.Data(src, 22, session, 3, 0, 64, size, 1, frames)


def test_silent_partials_make_room_but_running_ones_do_not():
    """HD-01: eight transfers that brought next to nothing kept every place for a day."""
    r = A.Receiver(22, lambda k, b: True, COMPUTER, True, 0.0)
    n = W.MCS[3]
    total = W.frame_count(5000, 3)
    m = lambda src, i: W.Data(src, 22, 1, 3, 0, min(W.WINDOW, total), 5000, 1, {i: b"x" * n})
    for s in range(100, 108):
        r.on(m(s, 0), 10.0)
    r.on(m(107, 1), 11.0)
    assert len(r.partials) == 8
    a = r.on(m(200, 0), 600.0)
    assert a.flags & W.REFUSED and a.reason == W.R_BUSY and len(r.partials) == 8
    a = r.on(m(200, 0), 1000.0)
    assert not a.flags & W.REFUSED and len(r.partials) == 8
    assert {k[0] for k in r.partials} == {101, 102, 103, 104, 105, 106, 107, 200}


@pytest.mark.parametrize("behind", [False, True])
def test_what_waited_too_long_is_the_operators_decision_again(behind):
    """HD-02: a position that waited six hours for the permission went on air by itself."""
    w = sim.World("strong", 1)
    closed = [True]
    a = w.station(11, permit=lambda s: "transmit is off" if closed[0] else "")
    b = w.station(22)
    ids = [a.send(22, O.position(32.0, 34.0, fix_time=1700000000 + k)) for k in range(1 + behind)]
    w.run(6 * 3600)
    assert all(t["state"] == HELD and t["blocked"] == "waited_too_long" for t in a.transfers())
    closed[0] = False
    w.run(6 * 3600 + 60)
    assert not b.inbox()
    a.release(ids[0])
    w.run(6 * 3600 + 120)
    assert len(b.inbox()) == 1


def test_a_short_wait_is_no_reason_to_hold(tmp_path):
    w = sim.World("strong", 1)
    closed = [True]
    a, b = w.station(11, permit=lambda s: "transmit is off" if closed[0] else ""), w.station(22)
    a.send(22, O.position(32.0, 34.0, fix_time=1700000000))
    w.run(1500)
    closed[0] = False
    w.run(1560)
    assert len(b.inbox()) == 1


def test_a_transfer_that_was_stopped_half_way_for_long_is_interrupted():
    w = sim.World("strong", 1)
    closed = [False]
    a, b = w.station(11, permit=lambda s: "transmit is off" if closed[0] else ""), w.station(22)
    i = a.send(22, O.file("x.bin", bytes(range(256)) * 60))
    w.run(5)
    closed[0] = True
    w.run(4000)
    closed[0] = False
    t = a.transfers()[0]
    assert (t["state"], t["reason"], t["can_resume"]) == ("INTERRUPTED", "waited_too_long", True) and not b.inbox()
    a.resume(i)
    w.run(4300)
    assert len(b.inbox()) == 1


def test_answers_about_another_block_do_not_keep_a_sender_asking():
    """HD-03."""
    s, t, n = A.Sender(11, 22, b"x" * 5000, 7), 0.0, 0
    while n < 500 and s.next(t):
        n, t = n + 1, t + 10
        s.on_ack(W.Ack(22, 11, 7, 3, 1, got=frozenset()), t)
    assert n < 20 and s.final
