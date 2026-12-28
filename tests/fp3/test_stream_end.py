# SPDX-License-Identifier: MIT
"""SIMULATION: what the radio says about the end of a computer's M17 stream (S8-74), in a whole radio with a second one that hears it. A stream
that went out to its last frame is "sent"; one that was taken back, refused, starved, out of time or cut off is never that, also not when it
happens at the last frame. Needs the image switch CONFIG_M17LINK_STREAM_END: m17link-fp3-full has it, and what derives from it.

    M17LINK_RADIO_LIB=OUT/libradio.so python -m pytest tests/fp3/test_stream_end.py"""
import ctypes

import pytest
import two

if not two.LIB.exists():
    pytest.skip("run tests/fp3/build_radio.sh with a prepared RadioFoundry tree", allow_module_level=True)
_lib = ctypes.CDLL(str(two.LIB))
if not hasattr(_lib, "m17l_ar_op") and not hasattr(_lib, "radio_m17_host_stream_finish"):
    pytest.skip("this image reports every complete stream as result 7 (S8-74, known): CONFIG_M17LINK_STREAM_END is off in it", allow_module_level=True)

from m17link import kiss  # noqa: E402
from test_two_radios import A, B, Port, bearer, host, pacing, pair  # noqa: E402, F401

SENT, FILLED = kiss.RESULT_SENT, kiss.RESULT_SENT_ZERO_FILL
GOOD = (SENT, FILLED)


class Talk:
    """x's computer sends `frames` stream frames; y's computer hears them."""

    def __init__(self, pair, arm=True):
        self.a, self.x, self.y = pair()
        self.p, self.q = Port(self.a, self.x), Port(self.a, self.y)
        self.heard, dec = [], kiss.Decoder()
        self.q.on_read = lambda b: self.heard.extend(f.payload for f in dec.feed(b) if f.port == kiss.PORT_STREAM and f.cmd == kiss.CMD_DATA)
        self.q.ask(kiss.OP_GET_INFO)
        if arm:
            self.p.arm()

    def frames(self, n):
        lsf = bearer.make_lsf(B, A, stream=True, data_type=1, can=0)
        return [lsf, *kiss.stream_frames(lsf, [bytes([i & 0xFF, i >> 8, *range(14)]) for i in range(n)])]

    def say(self, f):
        self.p.write(kiss.encode(kiss.PORT_STREAM, kiss.CMD_DATA, f))

    def send(self, n, less=0):
        """In time, as a program does; `less`: so many of the last frames never leave the computer."""
        self.p.control(kiss.OP_GET_STATUS)
        self.n, self.heard[:] = n, []
        out, t, i = self.frames(n), self.a.t, 0
        out = out[:len(out) - less]
        while i < len(out):
            while i < len(out) and i < 1 + pacing.DEFAULT_LEAD + (self.a.t - t) / .04:
                self.say(out[i])
                i += 1
            self.a.run(two.STEP)

    def over(self):
        """(the result, whether y heard every frame the program meant to send, what y heard). A stream that is cut ends with a last frame too: the
        radio's own, and not the program's."""
        for _ in range(30):
            s = self.p.status()
            if not s["on_air"]:
                break
        self.a.run(.6)
        s = self.p.status()
        assert not s["on_air"] and not self.x.on
        got = [kiss.StreamFrame.parse(f) for f in self.heard if len(f) == kiss.STREAM_FRAME_LEN]
        return s["stream_result_code"], [(f.payload[0] | f.payload[1] << 8, f.eos) for f in got[:self.n]] == [(i, i == self.n - 1) for i in range(self.n)], got


@pytest.mark.parametrize("n", [1, 2, 3, 5, 8, 9, 13, 50, 150, 240])
def test_a_complete_stream_is_sent(pair, n):
    t = Talk(pair)
    t.send(n)
    code, last, got = t.over()
    assert t.x.get("tx_calls") == 1 and last and len(got) == n
    assert code == SENT, kiss.TX_RESULTS[code]
    s = t.p.status()
    assert s["tx_completed"] == 1 and s["zero_fill"] == 0 and s["armed"]


def test_every_stream_has_its_own_result(pair):
    """A good one, a refused one, a good one, a cut one, a good one: nothing is carried over."""
    t, codes = Talk(pair), []
    for what in ("good", "inhibited", "good", "abort", "good"):
        t.x.inhibit(what == "inhibited")
        t.a.run(.3)
        if what == "abort":
            t.send(30, less=20)
            t.p.ask(kiss.OP_ABORT)
        else:
            t.send(10)
        codes.append(t.over()[0] in GOOD)
        t.x.inhibit(0)
        if not t.p.status()["armed"]:
            t.p.arm()
    assert codes == [True, False, True, False, True]


def test_a_stream_the_radio_refuses_after_taking_all_of_it_is_not_sent(pair):
    """Three frames are handed over at once, with the last one; the channel is busy and the radio drops them. Before it, a good one."""
    t = Talk(pair)
    t.send(10)
    assert t.over()[:2] == (SENT, True)
    t.y.ptt(1)
    t.a.run(1)
    t.send(3)
    t.a.run(1.5)
    s = t.p.status()
    assert s["stream_result_code"] in (kiss.RESULT_REFUSED, kiss.RESULT_RADIO_ENDED) and s["tx_completed"] == 1 and t.x.get("tx_calls") == 1
    t.y.ptt(0)
    t.a.run(1)


def test_a_modem_that_stalls_at_the_last_frame_is_not_sent(pair):
    t = Talk(pair)
    t.x.modem_stalls(1)
    t.send(10)
    assert t.over()[0] == kiss.RESULT_RADIO_ENDED
    t.x.modem_stalls(0)
    t.send(10)                                                              # refused once after a stall, with and without overlay 3500
    assert t.over()[0] == kiss.RESULT_RADIO_ENDED and t.x.get("tx_calls") == 1
    t.send(10)
    assert t.over()[:2] == (SENT, True)


def test_a_stream_nobody_allowed_is_not_sent(pair):
    t = Talk(pair, arm=False)
    t.send(10)
    code, _, got = t.over()
    assert code not in GOOD and not got and t.x.get("tx_calls") == 0


def test_a_stream_the_radio_had_to_fill_up_is_sent_with_zero_fill(pair):
    """The program is slow, a frame every 60 ms: under the 80 ms that end a stream, too few for the air."""
    t = Talk(pair)
    t.p.control(kiss.OP_GET_STATUS)
    t.n, out = 20, t.frames(20)
    for f in out[:4]:
        t.say(f)
    for f in out[4:]:
        t.a.run(two.STEP)
        t.say(f)
    code, whole, got = t.over()
    assert code == FILLED and not whole and len(got) > 20 and t.p.status()["zero_fill"] == len(got) - 20
    t.send(10)                                                              # the count is the radio's since it started; the next stream is clean
    assert t.over()[:2] == (SENT, True)


@pytest.mark.parametrize("less", [1, 2, 6])
def test_a_stream_without_its_last_frame_is_not_sent(pair, less):
    """A held key or a pulled cable: the bytes stop, here just before the end."""
    t = Talk(pair)
    t.send(40, less=less)
    code, last, _ = t.over()
    assert code == kiss.RESULT_UNDERRUN and not last


def test_a_stream_that_is_too_long_is_not_sent(pair):
    t = Talk(pair)
    t.send(290)
    code, last, _ = t.over()
    assert code in (kiss.RESULT_MAX_TIME, kiss.RESULT_RADIO_ENDED) and not last


def test_the_radios_own_time_out_around_the_last_frame(pair):
    """The transmit time-out is a second; the streams get longer frame by frame until it cuts them."""
    seen = []
    for n in range(18, 32):
        t = Talk(pair)
        t.x.tot(1)
        t.send(n)
        code, whole, _ = t.over()
        assert code not in GOOD or whole, (n, kiss.TX_RESULTS[code])
        seen.append(code)
    assert seen[0] == SENT and seen[-1] == kiss.RESULT_RADIO_ENDED


CUTS = {"abort": lambda t: t.p.control(kiss.OP_ABORT), "disarm": lambda t: t.p.control(kiss.OP_TX_DISARM), "inhibit": lambda t: t.x.inhibit(1),
        "channel": lambda t: t.x.channel(1), "key": lambda t: t.x.ptt(1)}


@pytest.mark.parametrize("how", CUTS)
def test_what_cuts_it_off_around_the_last_frame(pair, how):
    """The cut comes 0, 60, 120 ... ms after the computer handed over its last frame, until it is too late to cut. "Sent" may stand only where the
    other radio heard everything, and the cuts that come in time must be reported as what they are."""
    seen = []
    for steps in range(0, 14):
        t = Talk(pair)
        t.send(20)
        t.a.run(steps * two.STEP) if steps else None
        on = bool(t.x.on)
        CUTS[how](t)
        t.a.run(.3)
        if how == "key":
            t.x.ptt(0)
            t.a.run(1)
        code, whole, got = t.over()
        seen.append((on, code, whole))
        assert code not in GOOD or whole, (how, steps, kiss.TX_RESULTS[code], len(got))
    if how in ("key", "channel"):                                           # they cut nothing off here: the operator's call and the new channel wait
        assert all(code == SENT and whole for _, code, whole in seen)
    else:
        assert seen[0][1] not in GOOD
    assert seen[-1][1:] == (SENT, True)
