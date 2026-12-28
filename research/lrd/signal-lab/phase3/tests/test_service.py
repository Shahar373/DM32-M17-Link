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
        a.normal_over(msg, False)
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


def test_tight_receiver():
    """The receiver that needs no more room than its search, in the same service"""
    r = np.random.default_rng(17)
    a, b = Station([PAIR], variant="k9-tight"), Station([111, PAIR], variant="k9-tight")
    for k in (72, 424, 152):
        info = r.integers(0, 2, k).astype(np.uint8)
        msg = 32 + int("".join(map(str, info[3:8])), 2)
        talk(r, a, b, msg, info)
        assert [q[1:4] for q in b.notes] == [(0, msg, DELIVERED)] and (np.unpackbits(np.frombuffer(b.notes[0][4], np.uint8))[:k] == info).all()
        assert [q[1:4] for q in a.notes] == [(1, msg, CONFIRMED)]
        a.notes.clear()
        b.notes.clear()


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
    assert b.heard(PAIR, msg, info) and not b.heard(PAIR, msg, info)
    talk(r, a, b, msg, info, normal=True)
    assert [q[3] for q in a.notes] == [CONFIRMED] and b.notes == []


def test_normal_confirms():
    a, _ = pair_of()
    assert a.send(PAIR, 3, np.zeros(424, np.uint8)) and a.busy == 1
    a.ms += 900
    a.normal_over(3, True)
    a.poll()
    assert a.busy == 0 and [q[3] for q in a.notes] == [CONFIRMED]


def test_normal_took_too_long():
    """No burst that could not end in time: nothing more goes on the air"""
    for on_air, result in ((True, UNKNOWN), (False, NOT_SENT)):
        a, _ = pair_of()
        a.send(PAIR, 3, np.zeros(424, np.uint8))
        a.ms += 3300
        a.normal_over(3, False, on_air)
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
    assert a.busy == 0 and [q[3] for q in a.notes] == [NOT_SENT]                     # the transmitter never took a tone


def test_random_orders():
    """Any order of calls: at most one result a message, RESTORE at every end, never stuck"""
    r = np.random.default_rng(4)
    a = Station([PAIR, 5])
    sent = []
    for _ in range(20000):
        w = int(r.integers(8))
        a.ms += float(r.choice([1, 10, 500, 9000]))
        if w == 0:
            m = int(r.integers(256))
            if a.send(PAIR if r.integers(2) else 5, m, r.integers(0, 2, int(r.integers(1, 425))).astype(np.uint8), normal=bool(r.integers(2))):
                sent.append(m)
        elif w == 1:
            a.normal_over(sent[-1] if sent and r.integers(4) else int(r.integers(256)), r.integers(2), r.integers(2))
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
    assert a.busy == 0 and [q[2] for q in a.notes] == sent and len(sent) > 100


def test_other_formats():
    f = ((190, 96), (690, 176), (0, 0), (1190, 448))
    a, b = Station([PAIR], f), Station([PAIR], f)
    r = np.random.default_rng(5)
    info = r.integers(0, 2, 72).astype(np.uint8)
    s = talk(r, a, b, int("".join(map(str, info[3:8])), 2), info)
    assert s.size == 96 * (190 + 96 + 32) and a.notes[-1][3] == CONFIRMED


# --- what the review of the code found ---

def message(r, number=None):
    info = r.integers(0, 2, 72).astype(np.uint8)
    if number is not None:
        info[3:8] = [number >> k & 1 for k in (4, 3, 2, 1, 0)]
    return info, int("".join(map(str, info[3:8])), 2)


def burst(info, msg, r, pair=PAIR):
    return air(np.repeat(B.tones([(440, 96), (690, 176), (0, 0), (1040, 448)], 0, info, pair, msg) * 2. - 3, 96), r)


def results(st):
    return [q[2:4] for q in st.notes if q[1] == 1]


def test_second_message_waits():
    """While one is under way another is refused, and the first is what goes out and what is confirmed"""
    r = np.random.default_rng(10)
    a, _ = pair_of()
    (one, m1), (two, m2) = message(r, 1), message(r, 2)
    assert a.send(PAIR, m1, one) and not a.send(PAIR, m2, two)
    a.normal_over(m2, True)                                                          # late news of another message
    assert a.busy == 1 and not a.notes
    a.normal_over(m1, False)
    s = a.symbols()
    assert (s == np.repeat(B.tones([(440, 96)], 0, one, PAIR, m1) * 2. - 3, 96)).all()
    assert a.busy == 3 and not a.send(PAIR, m2, two, normal=False)
    t = np.zeros(144, np.uint8)
    B.lib("k9").lrd_sequence(b"answer ", PAIR, m1, 1, t.ctypes.data, 144)
    feed(a, air(np.repeat(t * 2. - 3, 96), r, lead=.55, tail=1.))
    assert results(a) == [(m1, CONFIRMED)]


def test_no_note_lost():
    """A message comes in the poll in which mine ends: both are told. Two messages before the first is taken: the second waits and is not answered, its moment has gone"""
    r = np.random.default_rng(11)
    a, _ = pair_of()
    (one, m1), (two, m2), (mine, m3) = message(r, 1), message(r, 2), message(r, 3)
    assert a.send(PAIR, m3, mine)
    take, a.poll = a.poll, lambda: a.l.lrd_svc_poll(int(a.ms))                       # nobody takes
    x, y = burst(one, m1, r), burst(two, m2, r)
    feed(a, x)
    a.ms += 30000
    a.poll()
    feed(a, y)
    assert a.busy == 0
    take()
    assert [q[1:4] for q in a.notes] == [(1, m3, UNKNOWN), (0, m1, DELIVERED)]
    take()
    assert [q[1:4] for q in a.notes[2:]] == [(0, m2, DELIVERED)] and a.busy == 0
    a.ms += 1000
    take()
    assert a.busy == 0


def test_cancel_an_answer():
    """The operator's key while an answer to somebody else goes out: no news about any message of mine"""
    r = np.random.default_rng(12)
    a, _ = pair_of()
    info, msg = message(r)
    feed(a, burst(info, msg, r))
    a.ms += 600
    a.poll()
    assert a.busy == 2
    a.symbols(until=1.)
    a.poll()
    assert a.busy == 0 and [q[1] for q in a.notes] == [0]


def test_cancel_the_ordinary_try():
    """Only the ordinary code knows whether it was on the air: not "not sent" """
    for end in ("key", "deadline"):
        a, _ = pair_of()
        a.send(PAIR, 3, np.zeros(72, np.uint8))
        if end == "key":
            a.l.lrd_svc_cancel(int(a.ms))
        a.ms += 30001
        a.poll()
        assert results(a) == [(3, UNKNOWN)] and a.busy == 0


def test_cancel_before_the_first_tone():
    a, _ = pair_of()
    a.send(PAIR, 3, np.zeros(72, np.uint8), normal=False)
    a.l.lrd_svc_cancel(int(a.ms))
    a.poll()
    assert results(a) == [(3, NOT_SENT)]


def test_same_number_other_content():
    """The sender was switched off and counts from the start: a new message under an old number is shown, then answered"""
    r = np.random.default_rng(13)
    _, b = pair_of()
    (one, m1), (two, _) = message(r, 9), message(r, 9)
    for info in (one, two, one):
        feed(b, burst(info, m1, r))
        b.ms += 600
        b.poll()
        assert b.busy == 2
        b.symbols()
        b.poll()
    assert [q[4][:9] for q in b.notes] == [np.packbits(i).tobytes() for i in (one, two)]
    assert b.heard(PAIR, m1, r.integers(0, 2, 72).astype(np.uint8)) and not b.heard(PAIR, m1, two)


def test_off_and_on():
    r = np.random.default_rng(14)
    a, _ = pair_of()
    info, msg = message(r)
    quiet = np.zeros(256, np.int16)
    a.hear(quiet)
    assert not a.on(False) and a.on(True)                                            # changed their mind before the modem's task let go
    feed(a, burst(info, msg, r))
    assert len(a.notes) == 1
    a.ms += 600
    a.poll()
    assert a.busy == 2 and not a.on(False) and a.busy == 0                           # in the middle of an answer
    assert not a.send(PAIR, 1, info)
    a.hear(quiet)
    assert a.on(False) and a.on(False) and a.on(True)
    a.send(PAIR, 1, info, normal=False)
    a.symbols(until=1.)
    a.hear(quiet)
    a.notes.clear()
    a.send(PAIR, 2, info)
    assert not a.on(False)
    a.poll()
    assert results(a) == [(2, UNKNOWN)]                                              # its end is told
    a.l.lrd_svc_closed()                                                             # no samples any more: nobody to wait for
    assert a.on(False)


def test_reception_comes_back_late():
    """After my burst the receiver needs up to 0.3 s longer than usual: the time of its samples puts the window right"""
    r = np.random.default_rng(15)
    for late in (0, .1, .3):
        a, _ = pair_of(ms=4294000)                                                   # and the microseconds wrap meanwhile
        info, msg = message(r)
        a.send(PAIR, msg, info, normal=False)
        a.symbols()
        assert a.busy == 3
        t = np.zeros(144, np.uint8)
        B.lib("k9").lrd_sequence(b"answer ", PAIR, msg, 1, t.ctypes.data, 144)
        x = air(np.repeat(t * 2. - 3, 96), r, lead=.55, tail=1.)
        a.ms += 1000 * late
        feed(a, x[int(8000 * late):])
        assert results(a) == [(msg, CONFIRMED)]
