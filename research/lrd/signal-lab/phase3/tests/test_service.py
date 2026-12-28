# SPDX-License-Identifier: MIT
"""Two stations as the firmware would have them, over a strong simulated path: every way a transaction can end."""
import numpy as np
import pytest

from sim import B, FORMATS, R, X, spread, wave
from station import CONFIRMED, DELIVERED, NOT_SENT, UNKNOWN, Station

PAIR = 7654321


def air(levels, r, cn0=45., lead=0., tail=.6):
    return R.dm32(R.Channel(cn0, **spread(r)).apply(R.chip_tx(levels, 300.), r, lead, tail), phase=float(r.uniform()))


def feed(st, x):
    for i in range(0, x.size - 255, 256):
        st.hear(x[i:i + 256])


def over(st):
    """The burst is over: the transmitter tells it by asking for more"""
    st.poll()


def talk(r, a, b, msg, info, normal=False, lose_answer=False, stop=1e9):
    assert a.send(PAIR, msg, info, normal=normal)
    if normal:
        assert a.busy == 1
        a.ms += 2000
        a.l.lrd_svc_normal_over(int(a.ms), False, True)
    assert a.busy == 2
    s = a.symbols(stop)
    if s.size:
        feed(b, air(s, r))
    if a.busy != 3:
        return s
    while b.busy != 2 and b.ms < 1e9:                            # b waits for its moment
        if not b.l.lrd_svc_busy() and b.ms > 60000:
            break
        b.ms += 10
        b.poll()
        if len(b.notes) == 0 and b.ms > 50000:
            break
    y = b.symbols() if b.busy == 2 else np.zeros(0)
    x = np.zeros(0) if lose_answer or not y.size else y
    z = R.Channel(45. if x.size else -20., **spread(r)).apply(R.chip_tx(x, 300.) if x.size else np.zeros(70000, complex), r, .55, 1.)
    feed(a, R.dm32(z))
    return s


def pair_of(ms=0):
    return Station([PAIR], ms=ms), Station([111, PAIR], ms=ms)


@pytest.mark.parametrize("k", [72, 152, 424])
@pytest.mark.parametrize("normal", [False, True])
def test_delivered_and_confirmed(k, normal):
    r = np.random.default_rng([k, normal])
    a, b = pair_of()
    info = r.integers(0, 2, k).astype(np.uint8)
    msg = 32 * int(r.integers(8)) + int("".join(map(str, info[3:8])), 2)            # the low five bits stand in the message, too
    s = talk(r, a, b, msg, info, normal)
    assert s.size == 96 * ({72: 440, 152: 690, 424: 1040}[k] + 96 + 32)
    f = {72: 0, 152: 1, 424: 3}[k]
    form = [(440, 96), (690, 176), (0, 0), (1040, 448)]
    assert (s == np.repeat(B.tones(form, f, info, PAIR, msg) * 2. - 3, 96)).all()          # the transmitter's chunks hold the right waveform
    assert [q[1:4] for q in b.notes] == [(0, msg, DELIVERED)] and (np.unpackbits(np.frombuffer(b.notes[0][4], np.uint8))[:k] == info).all()
    assert [q[1:4] for q in a.notes] == [(1, msg, CONFIRMED)]
    assert a.busy == b.busy == 0
    assert a.notes[0][0] < 30000


def test_answer_lost_then_repeated():
    """No answer: unknown, never "failed". The repeat is answered again and shown once"""
    r = np.random.default_rng(1)
    a, b = pair_of()
    info = r.integers(0, 2, 72).astype(np.uint8)
    msg = int("".join(map(str, info[3:8])), 2)
    talk(r, a, b, msg, info, lose_answer=True)
    assert [q[3] for q in a.notes] == [UNKNOWN] and len(b.notes) == 1
    b.poll()
    talk(r, a, b, msg, info)
    assert [q[3] for q in a.notes] == [UNKNOWN, CONFIRMED] and len(b.notes) == 1


def test_came_normally_first():
    """The ordinary message arrived but its receipt did not: LRD says it again, the receiver answers and does not show it twice"""
    r = np.random.default_rng(2)
    a, b = pair_of()
    info = r.integers(0, 2, 72).astype(np.uint8)
    msg = int("".join(map(str, info[3:8])), 2)
    assert b.l.lrd_svc_heard_normally(PAIR, msg) and not b.l.lrd_svc_heard_normally(PAIR, msg)
    talk(r, a, b, msg, info, normal=True)
    assert [q[3] for q in a.notes] == [CONFIRMED] and b.notes == []


def test_normal_confirms():
    a, _ = pair_of()
    assert a.send(PAIR, 3, np.zeros(424, np.uint8)) and a.busy == 1
    a.ms += 900
    a.l.lrd_svc_normal_over(int(a.ms), True, True)
    a.poll()
    assert a.busy == 0 and [q[3] for q in a.notes] == [CONFIRMED]


def test_normal_took_too_long():
    """No burst that could not end in time: nothing more goes on the air"""
    for on_air, result in ((True, UNKNOWN), (False, NOT_SENT)):
        a, _ = pair_of()
        a.send(PAIR, 3, np.zeros(424, np.uint8))
        a.ms += 3300
        a.l.lrd_svc_normal_over(int(a.ms), False, on_air)
        a.poll()
        assert a.busy == 0 and [q[3] for q in a.notes] == [result]


@pytest.mark.parametrize("stop", [.05, 5., 10.9])
def test_operator_takes_over(stop):
    r = np.random.default_rng(3)
    a, b = pair_of()
    info = r.integers(0, 2, 72).astype(np.uint8)
    s = talk(r, a, b, int("".join(map(str, info[3:8])), 2), info, stop=stop)
    assert s.size / 4800 < stop + .03 and a.busy == 0 and [q[3] for q in a.notes] == [UNKNOWN]
    b.poll()
    b.notes.clear()
    feed(b, air(np.zeros(0), r, 0., 5.))                                             # the receiver notices within 2 to 4 s that the burst was cut
    talk(r, a, b, int("".join(map(str, info[3:8])), 2), info)                       # and it works again
    assert a.notes[-1][3] == CONFIRMED


def test_deadline_and_silence():
    a, _ = pair_of(ms=2 ** 32 - 5000)                                                # over the clock's wrap
    a.send(PAIR, 3, np.zeros(72, np.uint8), normal=False)
    a.ms += 30001
    a.poll()
    assert a.busy == 0 and [q[3] for q in a.notes] == [UNKNOWN]


def test_random_orders():
    """Any order of calls: at most one result a message, RESTORE at every end, never stuck"""
    r = np.random.default_rng(4)
    a = Station([PAIR, 5])
    sent = 0
    for _ in range(20000):
        w = int(r.integers(8))
        a.ms += float(r.choice([1, 10, 500, 9000]))
        if w == 0:
            sent += a.send(PAIR if r.integers(2) else 5, int(r.integers(256)), r.integers(0, 2, int(r.integers(1, 425))).astype(np.uint8), normal=bool(r.integers(2)))
        elif w == 1:
            a.l.lrd_svc_normal_over(int(a.ms), bool(r.integers(2)), bool(r.integers(2)))
        elif w == 2 and not r.integers(4):
            a.l.lrd_svc_cancel(int(a.ms))
        elif w == 3 and a.busy == 2:
            a.symbols()
        elif w == 4:
            a.hear(r.integers(-3000, 3000, 256), gap=bool(r.integers(2)))
        else:
            a.poll()
    a.ms += 40000
    a.poll()
    a.poll()
    assert a.busy == 0 and len(a.notes) == sent > 100


def test_other_formats():
    f = ((190, 96), (690, 176), (0, 0), (1190, 448))
    a, b = Station([PAIR], f), Station([PAIR], f)
    r = np.random.default_rng(5)
    info = r.integers(0, 2, 72).astype(np.uint8)
    s = talk(r, a, b, int("".join(map(str, info[3:8])), 2), info)
    assert s.size == 96 * (190 + 96 + 32) and a.notes[-1][3] == CONFIRMED
