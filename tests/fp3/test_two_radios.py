# SPDX-License-Identifier: MIT
"""SIMULATION. Two (or three) whole radios with the full image's own C code on both sides: PTT, CSMA, codecs, framing, messenger, serial port. Only
the board is a fake, and the air between them carries symbols. No radio, no timing of a real one, nothing is transmitted."""
import math
import os
import struct
import time
import zlib

import numpy as np
import pytest
import radio as lab
import two
from air import HD, M17, air, speech
from hdlab import pipe as P
from m17link import apl, bearer, gwsession, kiss, pacing
from m17link_hd import objects as O
from m17link_hd import liveif, rawif
from m17link_hd import wire as W
from m17link_hd.station import Station
from m17link_hd.store import Store
from two import C1600, C3200, DATA, DENIED, IMBE, LEVEL, LIVE, PACKET, STANDARD, TX, Air, Radio
from two import HD as VIA_HD

if not two.LIB.exists() and not os.environ.get("M17LINK_REQUIRE_FW"):
    pytest.skip("run tests/fp3/build_radio.sh with a prepared RadioFoundry tree", allow_module_level=True)
A, B, X = "N0AAA", "N0BBB", "N0CCC"
ID = {c: bearer.encode_callsign(c) for c in (A, B, X)}
CODECS = [(STANDARD, C3200), (STANDARD, C1600), (LIVE, IMBE)]


@pytest.fixture
def pair():
    made = []

    def make(mode=STANDARD, codec=C3200, n=2, both=True, **k):
        r = [Radio(c) for c in (A, B, X)[:n]]
        a = Air(*r, **k)
        made.append(a)
        for x in r if both else r[:1]:
            x.mode(mode)
        for x in r:
            x.receipts(1, 1)
        a.run(1)                                                           # the tone of a radio that starts is over
        assert r[0].codec(codec) and r[0].codec(-1) == codec
        return (a, *r)
    yield make
    for a in made:
        a.done()


def pcm(seconds=2.0):
    """Syllables: a voiced sound, 100-300 ms loud, 60-200 ms quiet."""
    g = np.random.default_rng(3)
    t = np.arange(int(8000 * seconds)) / 8000
    ph = 2 * np.pi * np.cumsum(120 + 30 * np.sin(4 * t)) / 8000
    s, e, n = sum(np.sin(k * ph) / k for k in range(1, 20)), np.zeros(t.size), 0
    while n < t.size:
        k = int(g.integers(800, 2400))
        e[n:n + k] = np.hanning(k)[:t.size - n] * g.uniform(.5, 1)
        n += k + int(g.integers(480, 1600))
    s = s * (e + .003)
    return (s / np.abs(s).max() * 8000).astype(np.int16)


def heard(r):
    return np.concatenate(r.spk).astype(float) if r.spk else np.zeros(1)


def rms(x):
    return float(np.sqrt((x ** 2).mean()))


def likeness(x, y):
    """How well the loudness of 20 ms pieces follows the original, at the best delay: 1 is perfect. Codecs keep no waveform."""
    e = [np.sqrt((np.asarray(z, float)[:len(z) // 160 * 160].reshape(-1, 160) ** 2).mean(1)) for z in (x, y)]
    n = len(e[0])
    return max(np.corrcoef(e[0], e[1][d:d + n])[0, 1] for d in range(0, len(e[1]) - n + 1) if e[1][d:d + n].std() > 0)


def finish(a, r, limit=60):
    a.run(limit, lambda: r.link()["state"] not in ("waiting", "on_air"))
    return r.link()


# --- voice ---------------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mode,codec", CODECS, ids=["codec2_3200", "codec2_1600", "hd_live"])
def test_voice_is_heard_and_ends(pair, mode, codec):
    a, x, y = pair(mode, codec)
    s = pcm()
    y.spk.clear()
    a.talk(x, s, tail=0)
    assert y.text("caller") == A
    a.run(1)
    h = heard(y)
    assert likeness(s, h) > .7
    y.spk.clear()
    a.run(1)
    assert rms(heard(y)) == 0 and x.get("state") != TX and x.get("keyed") == 0
    assert x.get("underruns") == 0 and x.get("air_underruns") == 0
    assert len(x.bursts) == 1 and 2.0 <= len(x.bursts[0]) / 4800 < 2.6                # what was spoken, head and tail


@pytest.mark.parametrize("mode,codec", CODECS, ids=["codec2_3200", "codec2_1600", "hd_live"])
def test_late_entry(pair, mode, codec):
    """The first second is not heard at all."""
    a, x, y = pair(mode, codec)
    t = a.t
    a.lose = lambda r, on, tx: (0, tx) if a.t < t + 1 else (on, tx)
    y.spk.clear()
    a.talk(x, pcm(3), tail=0)
    assert y.text("caller") == A
    a.run(1)
    h = heard(y)
    assert rms(h[:7200]) == 0 and rms(h[16000:22000]) > 1000


@pytest.mark.parametrize("codec", [C3200, IMBE])
def test_voice_through_noise(pair, codec):
    a, x, y = pair(LIVE if codec == IMBE else STANDARD, codec, noise=.55)
    y.spk.clear()
    a.talk(x, pcm(), tail=1)
    assert likeness(pcm(), heard(y)) > .6


def test_turn_taking(pair):
    a, x, y = pair(LIVE, IMBE)
    y.codec(IMBE)
    for r, o in ((x, y), (y, x), (x, y)):
        o.spk.clear()
        a.talk(r, pcm(1), tail=0)
        assert o.text("caller") == r.call
        a.run(.8)
        assert rms(heard(o)) > 500


def test_hd_and_standard_do_not_disturb_each_other(pair):
    """HD LIVE is not heard by a radio in standard M17, and the next standard call is. A radio in HD LIVE hears standard M17 too."""
    a, x, y = pair(LIVE, IMBE, both=False)
    y.spk.clear()
    a.talk(x, pcm(), tail=1)
    assert rms(heard(y)) == 0 and not y.box(0)
    y.codec(C3200)
    x.spk.clear()
    a.talk(y, pcm(), tail=0)
    assert x.text("caller") == B
    a.run(1)
    assert likeness(pcm(), heard(x)) > .7
    assert x.codec(C3200)
    y.spk.clear()
    a.talk(x, pcm(), tail=1)
    assert likeness(pcm(), heard(y)) > .7


def test_the_imbe_codec_needs_an_hd_mode_and_standard_is_the_start(pair):
    a, x, y = pair()
    assert x.mode_running() == STANDARD and x.codec(-1) == C3200
    assert not x.codec(IMBE)
    x.mode(LIVE)
    assert x.codec(-1) == IMBE                                             # choosing HD LIVE is choosing its voice
    x.mode(STANDARD)
    a.run(.3)
    assert x.codec(-1) == C3200


def test_a_mode_switch_during_a_call_waits_for_its_end(pair):
    a, x, y = pair(LIVE, IMBE)
    y.spk.clear()
    x.ptt(1)
    s = pcm(2)
    for i in range(0, len(s), 480):
        x.mic = np.resize(s[i:i + 480], 480)
        a.run(.06)
        if i == 480 * 10:
            x.mode(STANDARD)
            y.mode(DATA)
    x.ptt(0)
    a.run(1)
    assert likeness(s, heard(y)) > .7 and x.get("underruns") == 0
    assert x.mode_running() == STANDARD and x.codec(-1) == C3200 and y.mode_running() == DATA


def test_a_channel_change_ends_the_call(pair):
    a, x, y = pair(LIVE, IMBE)
    x.ptt(1)
    a.run(1)
    x.channel(3)
    a.run(1)
    x.ptt(0)
    a.run(.5)
    assert x.get("keyed") == 0
    y.channel(3)
    a.run(.5)
    y.spk.clear()
    a.talk(x, pcm(1), tail=1)
    assert rms(heard(y)) > 1000


# --- when nothing may be sent -------------------------------------------------------------------------------------------------------------------------

def test_nothing_is_sent_at_the_start_or_by_a_setting(pair):
    a, x, y = pair()
    for m in (LIVE, DATA, STANDARD, DATA):
        x.mode(m)
        a.run(.5)
        x.codec(IMBE)
        x.channel(3)
        a.run(.5)
        x.channel(2)
    a.run(20)
    assert x.get("tx_calls") == 0 and y.get("tx_calls") == 0


def test_a_new_radio_refuses_to_transmit_until_its_operator_says_so():
    """K19: nothing saved, so TX inhibit is on. (That only the radio's own keys switch it off is the guard's host test: this harness cannot inject a key.)"""
    x, y = Radio(A, fresh=True), Radio(B)
    a = Air(x, y)
    try:
        a.run(1)
        x.ptt(1)
        a.run(.5)
        assert x.get("state") == DENIED
        x.ptt(0)
        x.key(0)
        x.inhibit(0)
        x.ptt(1)
        a.run(.5)
        assert x.get("state") == TX
        x.ptt(0)
        a.run(1)
    finally:
        a.done()


@pytest.mark.parametrize("how", ["inhibit", "receive_only"])
@pytest.mark.parametrize("mode,codec", [*CODECS, (DATA, C3200)], ids=["codec2_3200", "codec2_1600", "hd_live", "hd_data"])
def test_inhibit_and_receive_only_channel(pair, how, mode, codec):
    a, x, y = pair(mode, codec)
    if how == "inhibit":
        x.inhibit(1)
    else:
        for r in (x, y):
            r.channel(4)
    a.run(.5)
    x.ptt(1)
    a.run(.5)
    assert x.get("state") == DENIED
    x.ptt(0)
    x.send(VIA_HD if mode == DATA else PACKET, B, "must not leave")
    x.gateway(B)
    x.report(3)
    a.run(12)
    assert x.get("tx_calls") == 0 and not y.box(0)
    assert mode != DATA or x.link()["state"] == "not_sent"
    x.inhibit(0)
    x.channel(2)
    a.run(12)
    assert x.get("tx_calls") == 0                                          # nothing was kept for later


@pytest.mark.parametrize("mode,codec", CODECS, ids=["codec2_3200", "codec2_1600", "hd_live"])
def test_inhibit_during_a_call_ends_it(pair, mode, codec):
    """FW-07: the PTT stays pressed, the transmitter does not, and the same press never brings it back."""
    a, x, y = pair(mode, codec)
    x.ptt(1)
    a.run(1)
    assert x.get("keyed")
    x.inhibit(1)
    a.run(.5)
    assert not x.get("keyed")
    n = x.get("tx_calls")
    x.key(0)                                                               # only the radio's own keys switch it off
    x.inhibit(0)
    a.run(1)
    assert not x.get("keyed") and x.get("tx_calls") == n
    x.ptt(0)
    x.inhibit(1)
    a.run(.3)
    x.ptt(1)
    a.run(1)
    assert x.get("state") == DENIED and x.get("tx_calls") == n
    x.ptt(0)
    x.key(0)
    x.inhibit(0)
    a.run(.3)
    x.ptt(1)
    a.run(1)
    assert x.get("keyed") and x.get("tx_calls") == n + 1


# --- messages ----------------------------------------------------------------------------------------------------------------------------------------

def test_standard_message_with_a_receipt(pair):
    a, x, y = pair()
    assert x.send(PACKET, B, "standard שלום")
    a.run(8)
    assert [m["text"] for m in y.box(0)] == ["standard שלום"] and y.box(0)[0]["peer"] == ID[A]
    assert x.box(1)[0]["state"].lower() in ("delivered", "radio received")


@pytest.mark.parametrize("t", ["hi", "Meet at the gate, 18:30", "שלום, נפגשים ב-18:30 ליד השער", "ש" * 40, "x" * 80], ids=["short", "en", "he", "he_max", "max"])
def test_hd_text(pair, t):
    a, x, y = pair(DATA)
    assert x.send(VIA_HD, B, t)
    v = finish(a, x)
    assert v["state"] == "delivered" and v["missing"] == 0 and v["bursts"] == 1 and v["queries"] == 0
    assert [(m["text"], m["peer"]) for m in y.box(0)] == [(t, ID[A])]
    assert y.link()["answers"] == 1 and not x.box(0)


def test_hd_text_over_its_limit_is_refused(pair):
    a, x, y = pair(DATA)
    assert not x.send(VIA_HD, B, "x" * 81)
    a.run(5)
    assert x.get("tx_calls") == 0


def test_lost_frames_are_repeated_alone(pair):
    a, x, y = pair(DATA)
    t = [0]

    def lose(r, on, tx):
        t[0] += r is x
        return (0, tx) if r is x and t[0] == 5 else (on, tx)
    a.lose = lose
    x.send(VIA_HD, B, "y" * 80)
    v = finish(a, x)
    assert v["state"] == "delivered" and v["bursts"] == 2
    assert len(x.bursts[1]) < len(x.bursts[0])
    assert [m["text"] for m in y.box(0)] == ["y" * 80]


def test_a_lost_answer_costs_a_question_and_no_second_message(pair):
    a, x, y = pair(DATA)
    n = [0, 0]

    def lose(r, on, tx):
        n[0] += r is y and not n[1]                                        # the whole first answer of y
        n[1] = n[1] or (n[0] > 0 and r is y and on == 0)
        return (0, tx) if r is y and not n[1] else (on, tx)
    a.lose = lose
    x.send(VIA_HD, B, "only once")
    a.run(4)
    a.lose = None
    v = finish(a, x)
    assert v["state"] == "delivered" and v["queries"] >= 1 and v["bursts"] == 1
    assert [m["text"] for m in y.box(0)] == ["only once"]


def test_nobody_there(pair):
    a, x, y = pair(DATA)
    x.send(VIA_HD, X, "to a station that is off")
    v = finish(a, x, 120)
    assert v["state"] == "unknown" and v["bursts"] == 1 and v["queries"] == 3
    n = len(x.bursts)
    a.run(60)
    assert len(x.bursts) == n == 4 and not y.box(0)                        # never again by itself


def test_receipts_off(pair):
    a, x, y = pair(DATA)
    y.receipts(0, 0)
    x.send(VIA_HD, B, "no answer wanted")
    assert finish(a, x, 120)["state"] == "unknown"
    assert len(y.box(0)) == 1 and y.get("tx_calls") == 0 and y.link()["answers_lost"] >= 1


def test_hd_message_to_a_radio_in_standard_mode(pair):
    a, x, y = pair(DATA, both=False)
    x.send(VIA_HD, B, "not understood")
    assert finish(a, x, 120)["state"] == "unknown" and not y.box(0) and y.get("tx_calls") == 0
    assert x.send(PACKET, B, "but this is")                                 # and standard messages work beside HD DATA
    a.run(8)
    assert [m["text"] for m in y.box(0)] == ["but this is"]


def test_cancel(pair):
    a, x, y = pair(DATA)
    x.send(VIA_HD, X, "cancelled on air")
    a.run(4)
    x.cancel()
    a.run(1)
    assert x.link()["state"] == "unknown"
    n = len(x.bursts)
    a.run(30)
    assert len(x.bursts) == n
    x.send(VIA_HD, B, "the next")
    assert finish(a, x)["state"] == "delivered"


def test_a_busy_channel_is_waited_for(pair):
    a, x, y, z = pair(DATA, n=3)
    z.ptt(1)
    a.run(.5)
    x.send(VIA_HD, B, "after the call")
    a.run(6)
    assert x.get("tx_calls") == 0
    z.ptt(0)
    assert finish(a, x)["state"] == "delivered" and len(y.box(0)) == 1


def test_ptt_goes_before_data(pair):
    a, x, y = pair(DATA)
    x.send(VIA_HD, B, "z" * 80)
    a.run(5, lambda: x.get("keyed") == 1)
    y.spk.clear()
    a.talk(x, pcm(1.5), tail=1)
    assert rms(heard(y)) > 1000                                            # the operator's voice, in standard M17
    v = finish(a, x, 120)
    assert v["state"] in ("delivered", "unknown", "interrupted")
    assert len(y.box(0)) == (v["state"] == "delivered") and x.get("violations") == 0


def test_a_channel_change_ends_a_transfer(pair):
    a, x, y = pair(DATA)
    x.send(VIA_HD, X, "left behind")
    a.run(3)
    n = len(x.bursts)
    x.channel(3)
    a.run(30)
    assert len(x.bursts) == n and x.link()["state"] == "unknown"


def test_a_full_request_queue(pair):
    a, x, y = pair(DATA)
    x.queue_full(1)
    x.send(VIA_HD, B, "patience")
    a.run(3)
    x.queue_full(0)
    assert finish(a, x)["state"] == "delivered" and len(y.box(0)) == 1


def test_many_messages_both_ways_through_loss(pair):
    a, x, y = pair(DATA, noise=.5)
    g = np.random.default_rng(4)
    a.lose = lambda r, on, tx: (0, tx) if g.random() < .04 else (on, tx)
    sent, ok = {x: [], y: []}, {x: [], y: []}
    for i in range(12):
        r, o = ((x, y), (y, x))[i % 2]
        t = f"{r.call} number {i} " + "ab" * int(g.integers(0, 30))
        assert r.send(VIA_HD, o.call, t)
        sent[r].append(t)
        if finish(a, r, 120)["state"] == "delivered":
            ok[r].append(t)
        a.run(3)
    for r, o in ((x, y), (y, x)):
        got = [m["text"] for m in o.box(0)]
        assert len(set(got)) == len(got) and set(ok[r]) <= set(got) <= set(sent[r])
    assert len(ok[x]) + len(ok[y]) >= 9


# --- position and telemetry -----------------------------------------------------------------------------------------------------------------------------

def nmea(lat=32.0853, lon=34.7818, t="120000.00"):
    def f(v, w):
        return f"{int(v):0{w}d}{(v - int(v)) * 60:08.5f}"
    out = []
    for s in (f"GNGGA,{t},{f(lat, 2)},N,{f(lon, 3)},E,1,09,0.9,40.0,M,17.0,M,,", f"GNRMC,{t},A,{f(lat, 2)},N,{f(lon, 3)},E,0.0,0.0,231226,,,A"):
        c = 0
        for ch in s:
            c ^= ord(ch)
        out.append(f"${s}*{c:02X}\r\n")
    return out


@pytest.mark.parametrize("kind", [2, 3], ids=["position", "telemetry"])
def test_reports_by_hd_data(pair, kind):
    import ctypes as C
    a, x, y = pair(DATA)
    assert x.gateway(B) == 0
    if kind == 3:
        assert y.gateway(A) == 0                                           # telemetry is shown of the chosen station only
    if kind == 2:
        assert x.report(2) != 0                                            # no GPS: refused, nothing sent
        a.run(3)
        assert x.get("tx_calls") == 0
        for i in range(8):
            for s in nmea(t=f"12000{i}.00"):
                x.nmea(s)
            a.run(1)
    assert x.report(kind, ask=True) == 0
    assert x.report(kind) == 0
    assert finish(a, x)["state"] == "delivered"
    if kind == 2:
        la, lo = C.c_double(), C.c_double()
        assert y.station(A, C.byref(la), C.byref(lo))
        assert math.isclose(la.value, 32.0853, abs_tol=2e-4) and math.isclose(lo.value, 34.7818, abs_tol=2e-4)


# --- a computer on the serial port ------------------------------------------------------------------------------------------------------------------------

class Port:
    """The computer's end of one radio's serial line."""
    simulated = False

    def __init__(self, a, r):
        self.a, self.r, self.dec, self.on_read, self.ctl, self.up, self.seq = a, r, kiss.Decoder(), None, [], True, 6
        old = a.each
        a.each = lambda: (old and old(), self.pump())
        self.pump()

    def write(self, b):
        if self.up:
            self.r.write(b)

    def pump(self):
        b = self.r.read()
        if b and self.up:
            for f in self.dec.feed(b):
                c = kiss.Control.parse(f.payload) if f.cmd == kiss.CMD_SETHARDWARE else None
                if c:
                    self.ctl.append(c)
            if self.on_read:
                self.on_read(b)

    def ask(self, op, body=b""):
        n = len(self.ctl)
        self.control(op, body)
        self.a.run(.12)
        return self.ctl[n:]

    def control(self, op, body=b""):
        """The sequence number counts over all control requests, as in the SDK."""
        self.seq = self.seq + 1 & 0xFF
        self.write(kiss.Control(op, self.seq, body).frame())

    def ask_status(self):
        """For the reference host code: what a program that sends has to ask right before (contract revision 4)."""
        self.control(kiss.OP_GET_STATUS)

    def status(self):
        return kiss.parse_status(self.ask(kiss.OP_GET_STATUS)[-1].args)

    def arm(self, accept=1):
        self.ask(kiss.OP_TX_ARM_REQUEST)
        self.r.key(0)
        self.r.host_accept(accept)
        self.a.run(.12)

    def beat(self, every=5.0):
        """GET_STATUS as a heartbeat, as the SDK sends it."""
        last = [self.a.t]

        def tick(old=self.a.each):
            old()
            if self.a.t - last[0] >= every:
                last[0] = self.a.t
                self.control(kiss.OP_GET_STATUS)
        self.a.each = tick


def host(a, r, **k):
    p, log, got = Port(a, r), [], []
    h = rawif.RawHost(p, lambda b, s, why, t: log.append((b, rawif.TX_NAMES[s], why)), lambda f, t: got.append(f), radio_tx=True, **k)
    h.open()
    a.run(.2)
    return p, h, log, got


def burst(n=20, text=None, session=5):
    o = O.text(text or "q" * n).pack()
    z = W.MCS[2]
    f = {i: o[k:k + z] for i, k in enumerate(range(0, len(o), z))}
    return W.encode(W.Data(ID[A], ID[B], session, 2, 0, len(f), len(o), zlib.crc32(o), f))


def test_what_the_radio_says_about_itself(pair):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    assert h.info == {"version": 1, "flags": rawif.CAP_TX | rawif.CAP_STATUS | rawif.CAP_ANSWERS, "max_frames": 64, "soft_bits": 4}
    i = kiss.TncInfo.unpack(p.ask(kiss.OP_GET_INFO)[0].args)
    assert i.capabilities >> 16 & 3 == 3 and i.capabilities & kiss.CAP_TX_STREAM and i.capabilities & kiss.CAP_TX_PACKET
    p.arm()
    h.open()
    h.status()
    a.run(.3)
    assert h.info["flags"] & rawif.CAP_ARMED
    s = h.last_status
    assert s["armed"] and s["running"] and s["free"] and s["mode"] == "hd_data" and not s["inhibit"] and s["last"] is None


def test_a_computer_sends_a_burst(pair):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    p.arm()
    f = burst(text="from the computer")
    n = h.transmit(f)
    a.run(4)
    assert log == [(n, "accepted", ""), (n, "on_air", ""), (n, "done", "")]
    assert [m["text"] for m in y.box(0)] == ["from the computer"]
    h.status()
    a.run(.2)
    assert h.last_status["last"] == (n, rawif.DONE, "")
    h.burst -= 1                                                           # the same request once more: told again, not sent again
    k = x.get("tx_calls")
    h.transmit(f)
    a.run(4)
    assert log[3:] == [(n, "done", "")] and x.get("tx_calls") == k


def test_not_without_the_operator(pair):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    h.transmit(burst())
    a.run(2)
    assert log[-1][1:] == ("refused", "not_armed")
    p.arm(accept=0)
    h.transmit(burst())
    a.run(2)
    assert log[-1][1:] == ("refused", "not_armed")
    p.ask(kiss.OP_TX_ARM_REQUEST)
    a.run(20)                                                              # nobody pressed a key
    h.transmit(burst())
    a.run(2)
    assert log[-1][1:] == ("refused", "not_armed") and x.get("tx_calls") == 0


def test_the_permission_lapses(pair):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    p.arm()
    a.run(35)                                                              # the computer went away without a word
    h.transmit(burst())
    a.run(2)
    assert log[-1][1:] == ("refused", "not_armed")
    p.arm()
    x.channel(3)
    a.run(1)
    h.transmit(burst())
    a.run(2)
    assert log[-1][1] == "refused" and x.get("tx_calls") == 0


@pytest.mark.parametrize("why", ["tx_inhibited", "hd_data_off", "too_long", "burst_damaged", "expired"])
def test_refusals(pair, why):
    a, x, y, z = pair(DATA, n=3)
    p, h, log, _ = host(a, x)
    p.arm()
    fr = burst()
    if why == "tx_inhibited":
        x.inhibit(1)
    if why == "hd_data_off":
        x.mode(STANDARD)
    a.run(.3)
    if why == "too_long":
        h.info["max_frames"] = 90
        fr = fr[:2] + fr[2:3] * 63
    if why == "burst_damaged":
        w, p.write = p.write, lambda b: w(b[:200] + bytes([b[200] ^ 1]) + b[201:] if len(b) > 200 else b)
    if why == "expired":
        z.ptt(1)
        a.run(.3)
    h.transmit(fr)
    a.run(5)
    assert log[-1][1:] == (("expired", "") if why == "expired" else ("refused", why))
    z.ptt(0)
    a.run(5)
    assert x.get("tx_calls") == 0 and [s for _, s, _ in log].count(log[-1][1]) == 1


@pytest.mark.parametrize("how", ["host", "ptt", "inhibit", "disarm"])
def test_a_burst_is_stopped_on_air(pair, how):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    p.arm()
    f = burst()
    n = h.transmit(f[:2] + f[2:3] * 60)
    a.run(3, lambda: x.get("keyed") == 1)
    a.run(.5)
    t = a.t
    {"host": h.abort, "ptt": lambda: x.ptt(1), "inhibit": lambda: x.inhibit(1), "disarm": lambda: p.ask(kiss.OP_TX_DISARM)}[how]()
    a.run(3, lambda: log[-1][1] == "aborted")
    assert log[-1][:2] == (n, "aborted") and a.t - t < 1
    x.ptt(0)
    a.run(3)
    assert [s for _, s, _ in log] == ["accepted", "on_air", "aborted"] and not x.get("keyed")


def test_a_second_burst_while_one_waits(pair):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    p.arm()
    h.transmit(burst(session=1, text="one"))
    n = h.transmit(burst(session=2, text="two"))
    a.run(4)
    assert (n, "refused", "radio_busy") in log and log[-1][1] == "done" and [m["text"] for m in y.box(0)] == ["one"]


def test_a_lost_session(pair):
    """The computer vanishes with a burst waiting behind a busy channel: it never leaves, and a new computer starts unarmed."""
    a, x, y, z = pair(DATA, n=3)
    p, h, log, _ = host(a, x)
    p.arm()
    z.ptt(1)
    a.run(.3)
    h.transmit(burst(), expires_ms=9000)
    a.run(.3)
    p.up = False
    a.run(35)
    z.ptt(0)
    a.run(10)
    assert x.get("tx_calls") == 0
    p.up = True
    h.open()
    h.status()
    a.run(.3)
    assert not h.info["flags"] & rawif.CAP_ARMED and not h.last_status["armed"]


def test_nonsense_from_the_computer(pair):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    p.arm()
    g = np.random.default_rng(2)
    for i in range(1500):
        p.write(rawif.pack(int(g.choice([1, 2, 3, 4, 5, 6, 7, 99])), g.bytes(int(g.integers(0, 60)))))
        if i % 50 == 0:
            p.write(g.bytes(300))
            a.run(.06)
    assert x.get("tx_calls") == 0
    a.run(1)
    p.arm()
    h.open()
    h.transmit(burst(text="still here"))
    a.run(4)
    assert log[-1][1] == "done" and [m["text"] for m in y.box(0)] == ["still here"]


def computer(a, r, own, seed):
    """An hddata station behind this radio's port, in simulated time."""
    p, ev, due = Port(a, r), [], []
    s = Station(own, p, Store(), lambda: a.t, lambda d, f: due.append((a.t + max(0, d), f)), seed=seed, radio_tx=True, on_event=lambda k, i: ev.append((k, i)))
    old, beat = a.each, [a.t]

    def tick():
        old()
        for d in [d for d in due if d[0] <= a.t]:
            due.remove(d)
            d[1]()
        if a.t - beat[0] > 5:
            beat[0] = a.t
            s.radio.open()
            p.control(kiss.OP_GET_STATUS)
    a.each = tick
    a.run(.3)
    p.arm()
    return s, ev


@pytest.mark.parametrize("loss", [0, .03], ids=["clean", "loss"])
def test_a_file_between_two_computers(pair, loss):
    """Host-assisted: the computers have the file and the protocol, the radios send and receive its frames."""
    a, x, y = pair(DATA)
    s, _ = computer(a, x, ID[A], 1)
    t, ev = computer(a, y, ID[B], 2)
    g = np.random.default_rng(5)
    a.lose = lambda r, on, tx: (0, tx) if g.random() < loss else (on, tx)
    o = O.file("notes.txt", np.random.default_rng(1).bytes(2500))
    i = s.send(ID[B], o)
    a.run(120, lambda: s.jobs[i].state in ("DELIVERED", "UNKNOWN", "INTERRUPTED", "REJECTED"))
    assert s.jobs[i].state == "DELIVERED", s.snapshot(s.jobs[i])
    assert O.unpack(t.inbox()[0]["data"]) == o and len(t.inbox()) == 1
    assert not y.box(0)                                                    # no file for the handheld itself


def test_a_computer_and_a_handheld(pair):
    """The far radio has no computer: it answers for itself."""
    a, x, y = pair(DATA)
    s, _ = computer(a, x, ID[A], 1)
    i = s.send(ID[B], O.text("ממחשב למכשיר"))
    a.run(30, lambda: s.jobs[i].state == "DELIVERED")
    assert s.jobs[i].state == "DELIVERED" and [m["text"] for m in y.box(0)] == ["ממחשב למכשיר"]
    y.send(VIA_HD, A, "and back")
    assert finish(a, y)["state"] == "delivered"
    a.run(1)
    assert [O.unpack(r["data"]).value()["text"] for r in s.inbox()] == ["and back"]


# --- DATA ONLY: the standard stream from a computer ---------------------------------------------------------------------------------------------------------

def apl_text(text, mid=0x1234, acks=True):
    d = text.encode()
    h = struct.pack(">BBHHH", apl.VERSION << 4 | apl.T_DATA, (apl.F_ACK_MODE | apl.F_ACK_REQ) * acks, mid, 0, 1)
    return h + struct.pack(">BIIB", apl.KIND_TEXT, len(d), zlib.crc32(d), 0) + d


def packet(a, p, payload, dst=B):
    """The SDK's packet bearer: a whole packet with its LSF on port 1, raw (0x00) as APL's are. A sender asks for the radio's status first."""
    p.ask(kiss.OP_GET_STATUS)
    p.write(kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(dst, A, stream=False, data_type=0, can=0), b"\0" + payload)))
    a.run(4)


def stream(a, p, payload, dst=B):
    """An SDK DataOnly transfer: type 1 stream frames written at the pace of the air."""
    lsf = bearer.make_lsf(dst, A, stream=True, data_type=1, can=0)
    out = [lsf, *kiss.stream_frames(lsf, bearer.stream_frame_payloads(payload))]
    t0, n = a.t, 0
    while n < len(out):
        while n < len(out) and n < 1 + pacing.DEFAULT_LEAD + (a.t - t0) / .04:
            p.write(kiss.encode(kiss.PORT_STREAM, kiss.CMD_DATA, out[n]))
            n += 1
        a.run(.06)
    a.run(1)


@pytest.mark.parametrize("how", ["nothing", "abort", "disarm", "cancel", "role", "restart"])
def test_a_waiting_packet_is_taken_back(pair, how):
    """A standard M17 packet of the computer waits for the channel. What ends its permission ends it too, before the channel clears."""
    a, x, y, z = pair(n=3)
    p = Port(a, x)
    p.arm()
    z.ptt(1)
    a.run(.6)
    p.write(kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(B, A, stream=False, data_type=0, can=0), b"\0late")))
    a.run(.6)
    before = kiss.parse_status(p.ask(kiss.OP_GET_STATUS)[0].args)
    if how in ("abort", "disarm"):
        p.ask({"abort": kiss.OP_ABORT, "disarm": kiss.OP_TX_DISARM}[how])
    elif how == "restart":
        p.write(kiss.Control(kiss.OP_GET_INFO, 1).frame())                 # a new program counts from its own beginning; the last request was 7
    elif how == "role":
        x.role(1)
    elif how == "cancel":
        x.host_cancel()
    a.run(.3)
    s = kiss.parse_status(p.ask(kiss.OP_GET_STATUS)[0].args)
    z.ptt(0)
    a.run(7)
    assert x.get("tx_calls") == (how == "nothing")
    assert s["armed"] == (how in ("nothing", "abort", "cancel"))
    if how != "nothing":
        assert s["packet_id"] == before["packet_id"] and s["packet_result_code"] == 3    # the same packet: aborted


def test_a_packet_on_air_is_cut_and_the_next_one_is_sent(pair):
    a, x, y = pair()
    p = Port(a, x)
    p.arm()
    f = kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(B, A, stream=False, data_type=0, can=0), b"\0" + b"x" * 700))
    p.write(f)
    a.run(4, lambda: x.get("keyed") == 1)
    assert x.get("keyed")
    a.run(.2)
    p.ask(kiss.OP_ABORT)
    a.run(.2)
    assert not x.get("keyed")
    p.write(f)
    a.run(5)
    assert x.get("tx_calls") == 2 and not x.get("keyed")


def test_the_computer_takes_back_only_its_own(pair):
    """The radio's own message waits in the same place."""
    a, x, y, z = pair(n=3)
    p = Port(a, x)
    p.arm()
    packet(a, p, b"mine")                                                   # sent, and over
    z.ptt(1)
    a.run(.6)
    x.receipts(1, 0)
    x.send(PACKET, B, "own")
    a.run(.5)
    p.ask(kiss.OP_ABORT)
    p.ask(kiss.OP_TX_DISARM)
    z.ptt(0)
    a.run(6)
    assert [m["text"] for m in y.box(0)] == ["own"]


def test_abort_on_the_kiss_port_ends_a_raw_burst(pair):
    a, x, y, z = pair(DATA, n=3)
    p, h, log, _ = host(a, x)
    p.arm()
    z.ptt(1)
    a.run(.3)
    h.transmit(burst(), expires_ms=9000)
    a.run(.5)
    p.ask(kiss.OP_ABORT)
    z.ptt(0)
    a.run(5)
    assert log[-1][1] == "aborted" and x.get("tx_calls") == 0


@pytest.mark.parametrize("n", [1, 2, 3])
def test_a_message_is_repeated_at_most_so_often(pair, n):
    a, x, y = pair()
    y.receipts(0, 1)
    x.attempts(n)
    x.send(PACKET, B, "no answer")
    a.run(45)
    m = x.box(1)[0]
    assert x.get("tx_calls") == n and (m["state"], int(m["why"])) == ("unknown", 0)
    assert [m["text"] for m in y.box(0)] == ["no answer"]                  # the same id every time: one message


@pytest.mark.parametrize("how", ["nothing", "receipt", "stop", "abort", "disarm", "inhibit", "channel", "session", "program"])
def test_what_ends_the_repeats(pair, how):
    """The first transmission is over, its receipt has not come."""
    a, x, y = pair()
    y.receipts(how == "receipt", 1)
    p = Port(a, x)
    p.arm()
    x.send(PACKET, B, "once")
    a.run(4)
    assert x.get("tx_calls") == 1
    if how in ("abort", "disarm"):
        p.ask({"abort": kiss.OP_ABORT, "disarm": kiss.OP_TX_DISARM}[how])
    elif how == "stop":
        x.stop(1)
    elif how == "inhibit":
        x.inhibit(1)
        a.run(.3)
        x.inhibit(0)                                                       # off again before the next one is due
    elif how == "channel":
        x.channel(2)
        a.run(.3)
        x.channel(1)
    elif how == "program":
        p.write(kiss.Control(kiss.OP_GET_INFO, 1).frame())
    elif how != "session":
        p.beat()
    a.run(45)
    n = {"nothing": 3, "session": 3}.get(how, 1)                           # a silent computer loses its session after 30 s: too late here
    assert x.get("tx_calls") == n and x.box(1)[0]["state"] == ("delivered" if how == "receipt" else "unknown")


def test_the_session_ends_between_two_transmissions(pair):
    a, x, y = pair()
    y.receipts(0, 1)
    p = Port(a, x)
    p.arm()
    a.run(20)
    x.send(PACKET, B, "once")
    a.run(4)
    assert x.get("tx_calls") == 1
    a.run(40)                                                              # 30 s after the computer's last word, before the third
    assert x.get("tx_calls") == 2 and x.box(1)[0]["state"] == "unknown"


def test_the_operator_stops_a_message_that_waits(pair):
    a, x, y, z = pair(n=3)
    z.ptt(1)
    a.run(.6)
    x.send(PACKET, B, "never")
    a.run(.5)
    x.stop(1)
    a.run(.2)
    z.ptt(0)
    a.run(20)
    m = x.box(1)[0]
    assert x.get("tx_calls") == 0 and not y.box(0) and m["state"] == "failed" and int(m["why"]) == 16


def test_the_radio_never_repeats_a_computer_s_packet(pair):
    """Its repeats are the computer's own decision, each with a new hand-over."""
    a, x, y = pair()
    y.receipts(0, 1)
    p = Port(a, x)
    p.arm()
    p.beat()
    packet(a, p, b"once")
    a.run(45)
    assert x.get("tx_calls") == 1


def test_receipts_for_hd_data_are_their_own_setting(pair):
    """Off at every start, and apart from the receipts of standard messages."""
    a, x, y = pair(DATA)
    y.receipts(1, 1)
    y.receipts_hd(0)
    x.send(VIA_HD, B, "first")
    v = finish(a, x)
    assert v["state"] == "unknown" and y.get("tx_calls") == 0 and [m["text"] for m in y.box(0)] == ["first"]
    y.receipts(0, 1)
    y.receipts_hd(1)
    x.send(VIA_HD, B, "second")
    assert finish(a, x)["state"] == "delivered"


def test_the_same_program_may_ask_again(pair):
    """GET_INFO as a heartbeat, in sequence, some requests lost: the permission stays."""
    a, x, y = pair()
    p = Port(a, x)
    p.arm()
    assert p.seq == 7
    for seq in (8, 9, 12, 20, 21):
        p.write(kiss.Control(kiss.OP_GET_INFO, seq).frame())
        a.run(.2)
    p.seq = 21
    assert p.status()["armed"]
    p.write(kiss.Control(kiss.OP_GET_INFO, 1).frame())
    a.run(.2)
    assert not kiss.parse_status(p.ask(kiss.OP_GET_STATUS)[0].args)["armed"]


@pytest.mark.parametrize("t", ["\u05d1\u05d3\u05e8\u05da", "\u05d0\u05d9\u05e9\u05d5\u05e8", "On my way", "caf\u00e9"])
def test_a_ready_made_reply_arrives_as_written(pair, t):
    a, x, y = pair()
    assert x.send_display(B, t if t[0] >= "\u05d0" or t.isascii() else t.encode("latin-1"))
    a.run(5)
    assert [m["text"] for m in y.box(0)] == [t]


def counts(r):
    import ctypes as C
    x = (C.c_uint32 * 7)()
    r.apl(x)
    return dict(zip(("packets", "messages", "acks", "receipts_off", "not_for_us", "have", "of"), x, strict=True))


def test_data_only_from_a_computer_to_a_handheld(pair):
    """APL packets through the first radio; the second radio's DATA ONLY receiver takes the text, once, and confirms it. Both radios are in
    standard M17 all the time: no HD mode, no HDRAW."""
    a, x, y = pair()
    p, got, d = Port(a, x), [], kiss.Decoder()
    p.on_read = lambda b: got.extend(d.feed(b))
    p.arm()
    for _ in range(2):
        packet(a, p, apl_text("data only שלום"))
        a.run(5)
    c = counts(y)
    assert [m["text"] for m in y.box(0)] == ["data only שלום"] and c["messages"] == 1 and c["packets"] == 2
    acks = [f.payload[31:] for f in got if f.port == kiss.PORT_FULL and f.cmd == kiss.CMD_DATA]
    assert c["acks"] == 2 and len(acks) == 2 and all(k[0] & 15 == apl.T_ACK and k[1] & apl.F_COMPLETE for k in acks)
    packet(a, p, apl_text("for another", mid=7), dst=X)
    assert len(y.box(0)) == 1 and counts(y)["acks"] == 2


def test_data_only_without_receipts_stays_silent(pair):
    a, x, y = pair()
    y.receipts(0, 0)
    p = Port(a, x)
    p.arm()
    packet(a, p, apl_text("quiet"))
    a.run(5)
    assert [m["text"] for m in y.box(0)] == ["quiet"] and y.get("tx_calls") == 0 and counts(y)["receipts_off"] == 1


@pytest.mark.parametrize("mode", [STANDARD, LIVE, DATA], ids=["standard", "hd_live", "hd_data"])
def test_data_only_streams_between_two_computers(pair, mode):
    """The stream form of DATA ONLY is from computer to computer; the handheld itself does not read it. It works in every mode."""
    a, x, y = pair(mode)
    p, q, d, got = Port(a, x), Port(a, y), kiss.Decoder(), []
    q.on_read = lambda b: got.extend(f for f in d.feed(b) if f.port == kiss.PORT_STREAM and f.cmd == kiss.CMD_DATA)
    q.ask(kiss.OP_GET_INFO)
    p.arm()
    body = bytes(range(200))
    stream(a, p, body)
    data = b"".join(kiss.StreamFrame.parse(f.payload).payload for f in got if len(f.payload) == kiss.STREAM_FRAME_LEN)
    assert x.get("tx_calls") == 1 and bearer.stream_unframe(data) == body and not y.box(0)


def test_a_computer_cannot_stream_unarmed(pair):
    a, x, y = pair()
    p = Port(a, x)
    stream(a, p, apl_text("no"))
    assert x.get("tx_calls") == 0 and not y.box(0)


# --- through the whole modem ----------------------------------------------------------------------------------------------------------------------------------

def test_a_transmission_through_samples(pair):
    """What the radio put on air, modulated, with noise, and received by the firmware's soft modem and the framer: voice and data."""
    if not lab.LIB.exists():
        pytest.skip("no libhdlab.so")
    a, x, y = pair(LIVE, IMBE)
    a.talk(x, pcm(), tail=1)
    x.mode(DATA)
    a.run(.5)
    x.send(VIA_HD, B, "through the modem")
    a.run(2)
    voice, message = (LEVEL[b] for b in x.bursts[:2])
    r = lab.Radio(ID[B])
    out = r.play(air([(voice, HD), 9600, (message, HD)], cn0=52))
    assert rms(out.astype(float)) > 300 and r.heard()["calls"] == 1
    (src, o), = r.mails()
    assert src == ID[A] and O.unpack(o).value()["text"] == "through the modem"
    r.done()


def test_the_encoder_is_fast_enough_here(pair):
    """HOST timing only; the radio's own is on its HD status screen."""
    a, x, y = pair(LIVE, IMBE)
    t = time.perf_counter()
    a.talk(x, pcm(4), tail=0)
    assert time.perf_counter() - t < 20


_ = M17, P


# --- HD LIVE for a computer: IMBE frames over the serial line (docs/fp3/HD_VOICE_SERIAL.md) -----------------------------------------------------------

def call6(c):
    return bearer.encode_callsign(c).to_bytes(6, "big")


class LivePort(Port):
    """A computer that listens, and sends when it is told to."""
    def __init__(self, a, r, arm=False):
        super().__init__(a, r)
        self.calls, self.tx = [], []
        self.h = liveif.LiveHost(self, radio_tx=True, first_call=100, on_start=lambda c: self.calls.append(dict(c, units=[], end=None)),
                                 on_unit=lambda n, b, e: self.calls[-1]["units"].append((n, b, e)), on_end=lambda w, n: self.calls[-1].update(end=(w, n)),
                                 on_tx=lambda *s: self.tx.append(s))
        self.h.tick(a.t)
        self.say, self.k = [], 0
        a.run(.3)
        if arm:
            self.arm()
            self.h._beat = -1e9
            self.h.tick(a.t)
            a.run(.2)

    def pump(self):
        super().pump()
        if hasattr(self, "k"):
            self.h.tick(self.a.t)

    def talk(self, units, dst="ALL", end=True, tail=2.0, rate=1.0):
        """Units as a microphone gives them: 40 ms each, in real time."""
        a = self.a
        self.h.begin(call6(dst) if dst != "ALL" else b"\xff" * 6)
        t = a.t
        for i in range(10000):
            due = int((a.t - t) / .04 * rate)
            while self.h.sending and len(self.h.units) < min(due, len(units)):
                self.h.unit(units[len(self.h.units)])
            if len(self.h.units) >= len(units) or not self.h.sending:
                break
            a.run(.06)
        if end:
            self.h.end()
        a.run(tail, lambda: not self.h.sending)
        a.run(.6)

    states = property(lambda self: [(s, w) for _, s, w, _, _ in self.tx])


SILENCE = bytes.fromhex("0000000000000000000000") * 2


@pytest.fixture
def units(pair):
    """Speech as the radio's own encoder made it, taken from another radio's serial line."""
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y)
    a.talk(x, pcm(3), tail=1)
    assert len(p.calls) == 1
    return [b for _, b, _ in p.calls[0]["units"]]


def test_a_computer_hears_a_call_as_frames(pair):
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y)
    assert p.h.info == dict(version=1, flags=liveif.CAN_TX | liveif.LIVE, codec=1, unit=22, per_message=8, first=4, hold=32, longest_s=30)
    i = kiss.TncInfo.unpack(p.ask(kiss.OP_GET_INFO)[0].args)
    assert i.capabilities >> 18 & 3 == 3
    y.spk.clear()
    for _ in range(2):
        a.talk(x, pcm(2), tail=1)
    assert len(p.calls) == 2 and p.calls[0]["id"] != p.calls[1]["id"]
    for c in p.calls:
        assert c["src"] == call6(A) and not c["late"] and not c["joined"]
        n = [u[0] for u in c["units"]]
        assert n == list(range(len(n))) and c["end"] == ("last_frame", len(n)) and 50 <= len(n) <= 60
        assert all(b is not None for _, b, _ in c["units"]) and sum(b != SILENCE for _, b, _ in c["units"]) > 40
    assert p.h.missing == p.h.bad == 0
    assert likeness(pcm(2), heard(y)) > .7                                      # and the speaker still has it


def test_the_computer_joins_late_loses_frames_and_leaves(pair):
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y)
    p.h.close()
    p.h.BEAT = 1e10                                                        # no heartbeat from here
    x.ptt(1)
    a.run(2)
    assert not p.calls
    p.h.BEAT, p.h._beat = 1000, -1e9
    p.h.tick(a.t)
    a.run(1)
    t = a.t
    a.lose = lambda r, on, tx: (0, tx) if r is x and t + .2 < a.t < t + .35 else (on, tx)
    a.run(1.5)
    x.ptt(0)
    a.run(1)
    c, = p.calls
    n = [u[0] for u in c["units"]]
    assert c["joined"] and 40 < n[0] < 60 and n == list(range(n[0], n[0] + len(n))) and c["end"] == ("last_frame", n[-1] + 1)
    assert 2 <= sum(b is None for _, b, _ in c["units"]) <= 10
    a.lose = None
    p.h.close()
    p.h.BEAT = 1e10
    a.talk(x, pcm(1), tail=1)
    assert len(p.calls) == 1


def test_a_long_call_needs_no_word_from_the_computer(pair):
    """The data line is the PTT line: the computer is silent for 40 s, the radio keeps the session, and nothing is lost."""
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y)
    wrote, w = [], p.write
    p.write = lambda b: (wrote.append((a.t, bool(p.h.rx))), w(b))
    x.ptt(1)
    a.run(40)
    x.ptt(0)
    a.run(3)
    c, = p.calls
    assert not any(r for _, r in wrote) and [u[0] for u in c["units"]] == list(range(len(c["units"]))) and len(c["units"]) > 980
    assert c["end"][0] == "last_frame"
    a.run(35)
    a.talk(x, pcm(1), tail=1)
    assert len(p.calls) == 2


def test_both_ends_take_turns_on_the_line(pair, units):
    """Two units, an answer, two units ...: the radio says nothing that was not just asked for while the computer sends."""
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y, arm=True)
    log, w, r = [], y.write, y.read
    y.write = lambda b: (log.append("c"), w(b))

    def rd():
        b = r()
        if b:
            log.append("r")
        return b
    y.read = rd
    p.talk(units)
    assert p.states[-1] == ("done", "")
    s = "".join(log)
    assert s[:2] == "cc"                                                   # the status request and the call's beginning
    s = s[1:]
    assert "rr" not in s[:s.rindex("c")] and "cc" not in s and s.count("c") >= len(units) // 4


def test_a_mode_change_ends_the_call_for_the_computer(pair):
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y)
    x.ptt(1)
    a.run(1)
    y.channel(3)
    a.run(.5)
    assert p.calls[0]["end"][0] == "reset"
    y.channel(2)
    a.run(1)
    x.ptt(0)
    a.run(1)
    *before, last = p.calls                                                # this air has one frequency, so channel 3 heard it for a moment too
    assert before and all(c["end"][0] == "reset" for c in before) and last["late"] and last["end"][0] == "last_frame"


@pytest.mark.parametrize("there", [LIVE, DATA])
def test_a_computer_speaks_in_hd_live(pair, units, there):
    """Microphone, radio A, air, radio B, serial line; and back from a computer at B, air, radio A's speaker and its serial line."""
    a, x, y = pair(LIVE, IMBE)
    x.mode(there)
    a.run(1)
    p, q = LivePort(a, y, arm=True), LivePort(a, x)
    x.spk.clear()
    p.talk(units)
    assert p.states == [("accepted", ""), ("on_air", ""), ("done", "")]
    _, _, _, n, filled = p.tx[-1]
    assert n == len(units) and filled == 0 and y.get("air_underruns") == 0
    c, = q.calls
    assert c["src"] == call6(B) and [b for _, b, _ in c["units"]] == units and c["end"] == ("last_frame", len(units))
    assert likeness(pcm(3), heard(x)) > .7
    p.talk(units)
    assert p.states[3:] == p.states[:3] and y.get("tx_calls") == 2


def test_a_call_of_two_units_and_one_of_none(pair, units):
    a, x, y = pair(LIVE, IMBE)
    p, q = LivePort(a, y, arm=True), LivePort(a, x)
    p.talk(units[20:22])
    assert p.states[-1] == ("done", "") and [b for _, b, _ in q.calls[0]["units"]] == units[20:22]
    p.h.begin(b"\xff" * 6)
    p.h.end()
    a.run(1)
    assert p.states[-1] == ("aborted", "") and y.get("tx_calls") == 1


@pytest.mark.parametrize("why,how", [("not_armed", "disarmed"), ("tx_inhibited", "inhibit"), ("hd_live_off", "data"), ("hd_live_off", "standard"),
                                     ("not_this_radios_callsign", "source"), ("codec", "codec"), ("tx_inhibited", "receive_only")])
def test_when_a_computer_may_not_speak(pair, units, why, how):
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y, arm=True)
    if how == "disarmed":
        p.ask(kiss.OP_TX_DISARM)
    elif how == "inhibit":
        y.inhibit(1)
    elif how == "receive_only":
        y.channel(4)
        p.ask(kiss.OP_TX_ARM_REQUEST)
        y.host_accept(1)
    elif how in ("data", "standard"):
        y.mode(DATA if how == "data" else STANDARD)
    a.run(.5)
    if how in ("source", "codec"):
        p.h.state, p.h.call = 0, 7
        p.write(rawif.pack(liveif.BEGIN, struct.pack(">H6s6sB", 7, b"\xff" * 6, call6(B if how == "codec" else A), 1 + (how == "codec"))))
        a.run(1)
    else:
        p.talk(units)
    assert p.states[-1][0] == "refused" and len(p.tx) == 1 and y.get("tx_calls") == 0
    assert p.states[-1][1] in (why, "not_armed" if how == "receive_only" else why)


@pytest.mark.parametrize("how", ["abort", "port_abort", "disarm", "inhibit", "ptt", "operator", "restart", "silence", "silent_cable"])
def test_what_ends_a_computers_call(pair, units, how):
    a, x, y = pair(LIVE, IMBE)
    p, q = LivePort(a, y, arm=True), LivePort(a, x)
    p.talk(units[:40], end=False, tail=0) if how != "silence" else p.talk(units[:40], end=False, tail=1)
    if how != "silence":
        assert p.states[-1] == ("on_air", "") or how == "silent_cable"
    if how == "ptt":
        y.ptt(1)
    elif how == "silent_cable":
        p.up = False
    elif how != "silence":
        {"abort": p.h.abort, "port_abort": lambda: p.ask(kiss.OP_ABORT), "disarm": lambda: p.ask(kiss.OP_TX_DISARM), "inhibit": lambda: y.inhibit(1),
         "operator": lambda: y.host_cancel(), "restart": lambda: p.write(kiss.Control(kiss.OP_GET_INFO, 1).frame())}[how]()
    a.run(1.2)
    y.ptt(0)
    a.run(1)
    assert y.get("keyed") == 0
    assert q.calls[0]["end"][0] in (("signal_lost",) if how == "inhibit" else ("last_frame", "end_words")) and len(q.calls[0]["units"]) < 58          # a proper end, but for TX inhibit: it cuts
    if how != "silent_cable":
        want = dict(abort="", port_abort="", disarm="", inhibit="tx_inhibited", ptt="operator_took_over", operator="", restart="", silence="audio_too_late")
        assert p.states.count(("aborted", want[how])) == 1 and sum(s in ("aborted", "done", "refused", "expired") for s, _ in p.states) == 1
    n = y.get("tx_calls")
    p.up = True
    a.run(5)
    assert y.get("tx_calls") == n


def test_a_gap_is_silence_and_repeated_units_are_sent_once(pair, units):
    a, x, y = pair(LIVE, IMBE)
    p, q = LivePort(a, y, arm=True), LivePort(a, x)
    p.h.begin(b"\xff" * 6)
    part = lambda i, n: p.write(rawif.pack(liveif.DATA, struct.pack(">HH", p.h.call, i) + b"".join(units[i:i + n])))
    part(0, 8)
    part(4, 8)
    a.run(.9)
    part(12, 4)
    part(18, 6)                                                            # 16 and 17 were lost on the cable
    p.write(rawif.pack(liveif.END, struct.pack(">HH", p.h.call, 24)))
    a.run(3)
    assert p.states[-1] == ("done", "")
    got = [b for _, b, _ in q.calls[0]["units"]]
    assert got[:12] == units[:12] and got[-6:] == units[18:24] and p.tx[-1][4] >= 2 and p.tx[-1][3] == len(got) == 22 + p.tx[-1][4]


def test_the_same_call_is_never_sent_twice_and_a_second_waits_its_turn(pair, units):
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y, arm=True)
    p.talk(units[:20])
    p.h.call -= 1
    p.talk(units[:20])
    assert p.states[-1] == ("done", "") and y.get("tx_calls") == 1
    p.h.begin(b"\xff" * 6)
    p.ask_status()
    p.write(rawif.pack(liveif.BEGIN, struct.pack(">H6s6sB", 9, b"\xff" * 6, bytes(6), 1)))
    a.run(.3)
    assert (9, "refused", "radio_busy", 0, 0) in p.tx
    a.run(3)
    assert p.states[-1] == ("expired", "") and y.get("tx_calls") == 1


def test_a_busy_channel_refuses_speech_and_does_not_keep_it(pair, units):
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y, arm=True)
    x.ptt(1)
    a.run(1)
    with pytest.raises(RuntimeError):
        p.h.begin(b"\xff" * 6)                                              # the reference code does not even ask
    p.h._message = lambda op, b, m=p.h._message: op in (liveif.TX_STATE, liveif.TX_LEVEL) and m(op, b)
    p.h.rx = None
    p.talk(units)
    assert p.states == [("accepted", ""), ("refused", "channel_busy")]
    x.ptt(0)
    a.run(5)
    assert y.get("tx_calls") == 0


def test_the_longest_call(pair, units):
    a, x, y = pair(LIVE, IMBE)
    p, q = LivePort(a, y, arm=True), LivePort(a, x)
    p.talk((units * 20)[:800])
    assert p.states[-1] == ("aborted", "time_out") and 749 <= p.tx[-1][3] <= 751 and p.tx[-1][4] == 0
    assert q.calls[0]["end"][0] == "last_frame" and len(q.calls[0]["units"]) == p.tx[-1][3] and y.get("air_underruns") == 0


def test_own_messages_and_a_computers_call_take_turns(pair, units):
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y, arm=True)
    y.send(PACKET, A, "typed on the radio")
    p.talk(units[:30])
    y.send(PACKET, A, "typed during nothing")
    a.run(12)
    assert {m["text"] for m in x.box(0)} == {"typed on the radio", "typed during nothing"}


def test_damaged_live_messages_do_nothing(pair):
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y, arm=True)
    g = np.random.default_rng(8)
    for _ in range(400):
        op = int(g.integers(0x10, 0x18))
        if op == liveif.BEGIN and g.random() < .5:
            continue
        p.write(rawif.pack(op, g.bytes(int(g.integers(0, 40)) if g.random() < .7 else 4 + 22 * int(g.integers(0, 40)))))
        if g.random() < .2:
            a.run(.06)
    a.run(4)
    assert y.get("tx_calls") == 0
    p.h._beat = -1e9
    p.h.tick(a.t)
    a.run(.3)
    a.talk(x, pcm(1), tail=1)
    assert p.calls and p.calls[-1]["end"][0] == "last_frame"


# --- the findings of the review at 7c142aa -----------------------------------------------------------------------------------------------------------

def m17_packet(p, text=b"late", dst=B, src=A):
    p.write(kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(bearer.make_lsf(dst, src, stream=False, data_type=0, can=0), b"\0" + text)))


# what the next program on the port says before it sends: its first control request's opcode and how far its number is from the last one, 0.5 s before
CRASHED = {"nothing": None, "ping 1": (kiss.OP_PING, None), "status 1": (kiss.OP_GET_STATUS, None), "the same number": (kiss.OP_GET_STATUS, 0),
           "info +3": (kiss.OP_GET_INFO, 3), "status +3": (kiss.OP_GET_STATUS, 3), "info +100": (kiss.OP_GET_INFO, 100)}


@pytest.mark.parametrize("gone", [1, 5])
@pytest.mark.parametrize("says", list(CRASHED))
def test_the_permission_is_not_inherited_from_a_program_that_crashed(pair, says, gone):
    """FW-09. The program that was armed is gone; another one writes. Nothing it sends goes out, however soon."""
    a, x, y = pair()
    p = Port(a, x)
    p.arm()
    p.status()
    a.run(gone)
    if CRASHED[says]:
        op, step = CRASHED[says]
        p.write(kiss.Control(op, 1 if step is None else p.seq + step & 0xFF).frame())
        a.run(.5)
    m17_packet(p)
    a.run(4)
    assert x.get("tx_calls") == 0


@pytest.mark.parametrize("quiet, asks, sent", [(.5, False, 1), (1, False, 0), (1, True, 1), (20, True, 1)])
def test_the_armed_program_asks_right_before_it_sends(pair, quiet, asks, sent):
    a, x, y = pair()
    p = Port(a, x)
    p.arm()
    a.run(quiet)
    if asks:
        p.ask(kiss.OP_GET_STATUS)
    m17_packet(p)
    a.run(4)
    st = p.status()
    assert x.get("tx_calls") == sent and st["armed"]                       # a refusal for this costs no permission
    assert sent or st["last_refusal_code"] == 12


@pytest.mark.parametrize("asks", [False, True])
def test_a_burst_needs_a_status_request_right_before(pair, asks):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    p.arm()
    a.run(1)
    if not asks:
        p.ask_status = None
    h.transmit(burst())
    a.run(4)
    assert log[-1][1:] == (("done", "") if asks else ("refused", "status_not_asked")) and p.status()["armed"]


@pytest.mark.parametrize("asks", [False, True])
def test_a_call_needs_a_status_request_right_before(pair, units, asks):
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y, arm=True)
    a.run(1)
    if not asks:
        p.ask_status = None
    p.talk(units[:20])
    assert p.states[-1] == (("done", "") if asks else ("refused", "status_not_asked")) and p.status()["armed"]


def test_the_radio_says_that_a_packets_result_is_its_end(pair):
    a, x, y = pair()
    p = Port(a, x)
    assert p.status()["valid"] & 0x40


def stops_after(p, how, n):
    """A gateway may not write while a reception is handed to it. 0.45 s after the last byte it takes back what waits."""
    if how == "stops":
        p.a.run(.45)
        p.control(kiss.OP_TX_DISARM)
    p.a.run(6)
    return p.r.get("tx_calls") - n


@pytest.mark.parametrize("how, sent", [("stops", 0), ("does not", 1)])
@pytest.mark.parametrize("mode", ["standard", "hd_live", "hd_data"])
def test_what_waits_through_a_reception_can_still_be_taken_back(pair, mode, how, sent):
    """GW-13: a packet or burst waits behind the call the computer is being given; the operator says stop meanwhile."""
    a, x, y = pair(*{"standard": (STANDARD,), "hd_live": (LIVE, IMBE), "hd_data": (DATA,)}[mode])
    if mode == "hd_live":
        p = LivePort(a, y, arm=True)
    else:
        p, h, log, _ = host(a, y)
        p.arm()
    n, t = y.get("tx_calls"), [a.t]
    old = p.on_read
    p.on_read = lambda b: (t.__setitem__(0, a.t), old and old(b))
    if mode == "hd_data":
        q, far, _, _ = host(a, x)
        q.arm()
        far.transmit(burst(text=np.random.default_rng(3).bytes(450).hex()))   # 1.5 s
        a.run(3, lambda: x.get("keyed") == 1)
    else:
        x.ptt(1)
    a.run(.4)
    if mode == "hd_data":
        h.transmit(burst(), expires_ms=9000)
    else:
        p.ask_status()
        m17_packet(p, dst=A, src=B)
    a.run(.8)
    x.ptt(0)
    a.run(8, lambda: not x.get("keyed") and a.t - t[0] > .1)
    assert y.get("tx_calls") == n
    assert stops_after(p, how, n) == sent


def test_a_long_call_costs_the_computer_no_permission(pair, units):
    """It has to keep quiet while the radio hands the call over (20 s here), and may answer at once."""
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y, arm=True)
    a.talk(x, pcm(20), tail=.6)
    p.talk(units[:20])
    assert p.states[-1] == ("done", "") and y.get("tx_calls") == 1


def test_a_refused_call_does_not_make_the_one_before_it_new(pair, units):
    """FW-10: call 101 was sent, 102 is refused, and 101 comes again."""
    a, x, y = pair(LIVE, IMBE)
    p = LivePort(a, y, arm=True)
    p.talk(units[:20])
    n = p.h.call
    p.write(rawif.pack(liveif.BEGIN, struct.pack(">H6s6sB", n + 1, b"\xff" * 6, bytes(6), 9)))
    a.run(.5)
    assert p.tx[-1][:3] == (n + 1, "refused", "codec")
    p.h.call -= 1
    p.talk(units[:20])
    assert p.h.call == n and p.tx[-1][:2] == (n, "done") and y.get("tx_calls") == 1


def test_a_refused_burst_does_not_make_the_one_before_it_new(pair):
    a, x, y = pair(DATA)
    p, h, log, _ = host(a, x)
    p.arm()
    b = burst(text="once")
    n = h.transmit(b)
    a.run(4)
    p.write(rawif.pack(rawif.TX_BEGIN, struct.pack(">HBIH", n + 1 & 0xFFFF, 65, 0, 3000)))
    a.run(.3)
    assert log[-1] == (n + 1 & 0xFFFF, "refused", "too_long")
    h.burst -= 1
    assert h.transmit(b) == n
    a.run(4)
    assert log[-1] == (n, "done", "") and x.get("tx_calls") == 1 and len(y.box(0)) == 1


@pytest.mark.parametrize("computer_says", ["nothing", "it answers", "it answers no more", "it answers and hangs"])
def test_who_answers_hd_data(pair, computer_says):
    """INT-01: a computer that may send but has not said that it answers leaves the answer to the radio. So does one that has gone."""
    a, x, y = pair(DATA)
    y.receipts_hd(1)
    p, h, _, got = host(a, y)
    h.answers(computer_says != "nothing")
    p.arm()
    if computer_says == "it answers no more":
        h.answers(False)
    if computer_says.endswith("hangs"):
        a.run(13)
    else:
        p.beat()
        a.run(.3)
    x.send(VIA_HD, B, "who answers?")
    s = finish(a, x)["state"]
    assert got and y.box(0)
    if computer_says == "it answers":                                      # and this one never does
        assert s == "unknown" and y.get("tx_calls") == 0
    else:
        assert s == "delivered" and y.get("tx_calls") == 1


def test_a_packet_is_counted_when_it_goes_on_air(pair):
    """INT-03, first half: queued, on air, sent."""
    a, x, y, z = pair(n=3)
    p = Port(a, x)
    p.arm()
    z.ptt(1)
    a.run(.6)
    s0 = p.status()
    m17_packet(p)
    a.run(1)
    s = p.status()
    assert (s["tx_bursts"], s["packet_result_code"], s["packet_id"]) == (s0["tx_bursts"], 8, s0["packet_id"] + 1)
    z.ptt(0)
    a.run(3)
    e = p.status()
    assert (e["tx_bursts"], e["tx_refused"], e["packet_result_code"], e["packet_id"]) == (s0["tx_bursts"] + 1, s0["tx_refused"], 1, s["packet_id"])
    assert x.get("tx_calls") == 1


def test_a_packet_that_never_found_a_clear_channel_is_not_sent(pair):
    """INT-03: the radio gives up after 5 s and says so."""
    a, x, y, z = pair(n=3)
    p = Port(a, x)
    p.arm()
    z.ptt(1)
    a.run(.6)
    s0 = p.status()
    m17_packet(p)
    a.run(6)
    s = p.status()
    assert (s["tx_bursts"], s["tx_refused"]) == (s0["tx_bursts"], s0["tx_refused"] + 1)
    assert (s["packet_id"], s["packet_result_code"], s["packet_refusal_code"]) == (s0["packet_id"] + 1, 6, 3)
    z.ptt(0)
    a.run(8)
    assert x.get("tx_calls") == 0


def test_a_second_packet_does_not_hide_the_first(pair):
    """While one waits the next is refused. ABORT still takes back the one that waits, and the refused one keeps its own result."""
    a, x, y, z = pair(n=3)
    p = Port(a, x)
    p.arm()
    z.ptt(1)
    a.run(.6)
    m17_packet(p, b"first")
    a.run(.3)
    m17_packet(p, b"second")
    a.run(.3)
    s0 = p.status()
    assert s0["packet_result_code"] == 6
    p.ask(kiss.OP_ABORT)
    a.run(.3)
    s = p.status()
    z.ptt(0)
    a.run(7)
    assert x.get("tx_calls") == 0 and (s["packet_id"], s["packet_result_code"]) == (s0["packet_id"], 6) and s["tx_refused"] == s0["tx_refused"] + 1


@pytest.mark.parametrize("quiet, answers", [(5, 0), (13, 1)])
def test_a_silent_gateway_gives_the_receipts_back(pair, quiet, answers):
    """FW-04: the Gateway's program hangs or dies. After 12 s the radio acknowledges again; its session lasts 30 s."""
    a, x, y = pair()
    y.receipts(1, 1)
    p = Port(a, y)
    p.ask(kiss.OP_GET_INFO, bytes([kiss.ROLE_GATEWAY]))
    assert gwsession.parse_record(p.ask(kiss.OP_GET_DEVICE)[-1].args).ack_owner == 1
    a.run(quiet)
    x.attempts(1)
    x.receipts(0, 1)
    x.send(PACKET, B, "still there?")
    a.run(4)
    assert y.get("tx_calls") == answers and len(y.box(0)) == 1
    p.ask(kiss.OP_GET_STATUS)                                              # its next word takes them again
    assert gwsession.parse_record(p.ask(kiss.OP_GET_DEVICE)[-1].args).ack_owner == 1


def test_what_was_heard_is_shown_without_a_computer(pair):
    """FW-06: the Gateway screen's "last heard"."""
    a, x, y = pair()
    a.run(1)
    x.send(PACKET, B, "nobody on the cable")
    a.run(4)
    d = gwsession.parse_record(Port(a, y).ask(kiss.OP_GET_DEVICE)[-1].args)
    assert d.last_rx_src == ID[A] and d.last_rx_age_ms < 6000
