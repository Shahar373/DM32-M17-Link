# SPDX-License-Identifier: MIT
"""HD DATA transfer rules and the adaptive controller: regression and negative tests."""
import random

import pytest
from hdlab import arq as A
from hdlab.adaptive import Controller, Profile, Report

D = random.Random(1).randbytes(5000)


def script(*steps):
    s = list(steps)

    def f(kind, n):
        return s.pop(0)[1] if s and s[0][0] == kind else None
    return f


def test_clean_transfer_delivers_once():
    t, r = A.Sender("A", D, 5, 2), A.Receiver("B")
    A.transfer(t, r)
    assert t.state == A.DELIVERED and r.delivered == [D] and t.stats["repeats"] == 0 and r.stats["peak_bytes"] <= len(D)


@pytest.mark.parametrize("seed", range(12))
def test_random_loss_never_corrupts_or_duplicates(seed):
    t, r = A.Sender("A", D, seed), A.Receiver("B")
    A.transfer(t, r, .2, .3, rng=random.Random(seed), burst_len=3)
    assert t.state in (A.DELIVERED, A.UNKNOWN, A.INTERRUPTED) and r.delivered in ([], [D])
    if t.state == A.DELIVERED:
        assert r.delivered == [D]
    if t.state == A.INTERRUPTED:
        assert r.delivered == []                      # INTERRUPTED is a promise: the object did not arrive


def test_only_missing_frames_are_repeated():
    t, r = A.Sender("A", D[:18 * 40], 5), A.Receiver("B")
    m = t.next(0)
    m.frames = {i: p for i, p in m.frames.items() if i not in (3, 9)}
    m.meta = dict(m.meta)
    t.on_ack(r.on(m, 1), 1)
    assert set(t.next(2).frames) == {3, 9}


def test_all_acks_lost_ends_unknown_and_sends_no_data_again():
    t, r = A.Sender("A", D[:500], 5), A.Receiver("B")
    A.transfer(t, r, back_loss=1.0)
    assert t.state == A.UNKNOWN and r.delivered == [D[:500]]
    assert t.stats["repeats"] == 0 and t.stats["queries"] == A.MAX_QUERY and t.next(99) is None      # final: nothing more is keyed


def test_receiver_that_does_not_answer_is_unknown_not_failed():
    t, r = A.Sender("A", b"hi", 5), A.Receiver("B", answer=False)
    A.transfer(t, r)
    assert t.state == A.UNKNOWN and r.delivered == [b"hi"]


def test_lost_last_ack_is_recovered_by_a_query_without_a_second_delivery():
    t, r = A.Sender("A", D[:500], 5), A.Receiver("B")
    A.transfer(t, r, script=script(("ack", "lose")))
    assert t.state == A.DELIVERED and r.delivered == [D[:500]] and t.stats["repeats"] == 0


def test_duplicated_bursts_and_acks_are_harmless():
    t, r = A.Sender("A", D, 5), A.Receiver("B")
    A.transfer(t, r, script=lambda k, n: "duplicate")
    assert t.state == A.DELIVERED and r.delivered == [D] and r.stats["duplicate_frames"] > 0


def test_first_burst_lost_is_repeated_only_on_proof():
    t, r = A.Sender("A", D[:500], 5), A.Receiver("B")
    A.transfer(t, r, script=script(("data", "lose")))
    assert t.state == A.DELIVERED and r.delivered == [D[:500]]


def test_restarted_receiver_is_not_proof():
    """It delivered the object, lost its memory, and says "not seen": sending again could deliver twice."""
    t, r = A.Sender("A", D[:500], 5), A.Receiver("B")
    m = t.next(0)
    r.on(m, 1)
    r2 = A.Receiver("B", now=1.5)
    t.on_ack(r2.on(t.next(2), 2.3), 2.5)
    assert t.state == A.UNKNOWN


def test_restart_in_the_middle_is_interrupted_and_resume_asks_first():
    t, r = A.Sender("A", D, 5), A.Receiver("B")
    A.transfer(t, r, script=lambda k, n: "restart_rx" if n == 2 else None)
    assert t.state in (A.INTERRUPTED, A.UNKNOWN) and r.delivered == []
    t.resume()
    m = t.next(100)
    assert m.kind == "control" and not m.frames


def test_resume_after_an_interrupted_transfer_completes():
    t, r = A.Sender("A", D, 5), A.Receiver("B")
    A.transfer(t, r, script=lambda k, n: "lose" if n >= 2 else None)
    assert t.state == A.INTERRUPTED
    t.resume()
    A.transfer(t, r, now=60.0)
    assert t.state == A.DELIVERED and r.delivered == [D]
    assert t.stats["repeats"] == 0 or t.stats["data_frames"] < 2 * len(t.chunks)


def test_bounded_receiver_refuses_large_and_second_transfers_and_expires_old_ones():
    r = A.Receiver("B", max_bytes=1000)
    t = A.Sender("A", D, 5)
    A.transfer(t, r)
    assert t.state == A.REJECTED and r.partial is None and r.stats["peak_bytes"] == 0
    r = A.Receiver("B", ttl=100)
    r.on(A.Sender("A", D, 5).next(0), 1)
    assert r.on(A.Sender("C", D, 6).next(0), 2).flags & A.REFUSED
    assert not r.on(A.Sender("C", D, 6).next(0), 200).flags & A.REFUSED and r.stats["evicted_partials"] == 1


def test_wrong_session_acks_are_ignored():
    t = A.Sender("A", b"x", 5)
    t.next(0)
    t.on_ack(A.Msg("ack", "B", 6, flags=A.COMPLETE, meta={"crc": t.crc}), 1)
    assert t.state == "WAIT"
    t.on_ack(A.Msg("ack", "B", 5, flags=A.COMPLETE, meta={"crc": t.crc ^ 1}), 1)
    assert t.state == "WAIT"


# ---- adaptive ------------------------------------------------------------------------------------------------------
P = [Profile(0, "control", 3600, 46.), Profile(1, "b", 5200, 47.3), Profile(2, "c", 6800, 48.)]


def ctl(**k):
    c = Controller(P, [0, 1, 2], **k)
    c.capabilities([0, 1, 2], 1)
    return c


def feed(c, n, t=0., lost=0, cn0=60., rssi=None):
    for i in range(n):
        c.report(Report(40, lost, cn0, rssi), t + i)
    return c.choose(t + n)


def test_unknown_peer_and_other_version_stay_in_control_mode():
    assert feed(Controller(P, [0, 1, 2]), 20) == 0
    c = Controller(P, [0, 1, 2])
    c.capabilities([0, 1, 2], 2)
    assert feed(c, 20) == 0


def test_rssi_alone_never_raises_the_profile():
    assert feed(ctl(), 20, cn0=None, rssi=-50.) == 0


def test_climbs_one_step_at_a_time_falls_on_loss_and_does_not_flap():
    c = ctl()
    assert feed(c, 3) == 1
    assert feed(c, 3, 3) == 2
    c.report(Report(40, 20, 47.), 7)
    assert c.choose(7) == 1
    assert feed(c, 5, 8) == 1 and feed(c, 10, 30) == 2              # barred for 20 s, then allowed
    changes = c.changes
    for i in range(50):
        c.report(Report(40, 20 if c.cur == 2 else 0, 60.), 60 + i)
    assert c.changes - changes <= 4                                 # the bar doubles every time


def test_silence_falls_back_and_stale_reports_expire():
    c = ctl()
    feed(c, 6)
    c.no_answer(7)
    c.no_answer(8)
    assert c.choose(8) == 0
    c = ctl()
    feed(c, 6)
    assert c.choose(200) == 0


def test_manual_choice_is_kept_but_never_exceeds_the_peer():
    c = ctl(manual=2)
    assert feed(c, 5, lost=30) == 2
    c.capabilities([0, 1], 1)
    assert c.choose(10) == 1


def test_directions_are_independent():
    a, b = ctl(), ctl()
    feed(a, 6)
    assert a.choose(6) == 2 and b.choose(6) == 0
