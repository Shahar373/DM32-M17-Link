# SPDX-License-Identifier: MIT
"""What Studio says about a text, against a whole radio (the firmware's own C code), in real time. SIMULATION. Run it with each image:

    M17LINK_FW_TREE=<prepared tree> M17LINK_RADIO_LIB=<libradio.so> python -m pytest tests/fp31_timing/test_studio_messenger.py

Studio uses the SDK's Messenger directly. "Sent" is this radio's own transmission of this text; "delivered" is the other station's receipt."""
import os
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("tests/fp3", "hddata", "host/sdk/python", "research/m17link-hd-voice-data",
                                        "research/m17link-hd-voice-data/tests")]
if not os.environ.get("M17LINK_RADIO_LIB", ""):
    pytest.skip("needs a whole radio (M17LINK_RADIO_LIB)", allow_module_level=True)

import two  # noqa: E402

from m17link import kiss  # noqa: E402
from m17link.bearer import make_lsf, packet_air_time  # noqa: E402
from m17link.messenger import Conn, Messenger, State  # noqa: E402
from m17link.transport import Transport, TransportError  # noqa: E402

PC, FIELD = "4X1AB", "4X2CD"


class Wire(Transport):
    """Radio x on a cable that can lose texts or be pulled out; radio y is the other station."""

    def __init__(self):
        self.x, self.y = two.Radio(PC), two.Radio(FIELD)
        self.air = two.Air(self.x, self.y)
        for r in (self.x, self.y):
            r.mode(two.STANDARD)
            r.receipts(1, 1)
        self.air.run(1)
        self.t0, self.lock, self.stop = time.monotonic() - self.air.t, threading.RLock(), threading.Event()
        self.lose, self.pulled, self.texts = False, False, 0
        self.dec = kiss.Decoder()
        threading.Thread(target=self.clock, daemon=True).start()

    def clock(self):
        while not self.stop.wait(.01):
            with self.lock:
                while self.air.t < time.monotonic() - self.t0:
                    self.air.run(two.STEP)

    def open(self):
        if self.pulled:
            raise TransportError("SIMULATED: no cable")
        self.is_open = True

    def close(self):
        self.is_open = False

    def write(self, data):
        if self.pulled:
            raise TransportError("SIMULATED: no cable")
        text = any(f.cmd == kiss.CMD_DATA for f in self.dec.feed(data))
        self.texts += text
        if not (text and self.lose):
            with self.lock:
                self.x.write(data)

    def read(self, timeout):
        if self.pulled:
            raise TransportError("SIMULATED: no cable")
        end = time.monotonic() + timeout
        while True:
            with self.lock:
                b = self.x.read()
            if b or time.monotonic() > end:
                return b
            time.sleep(.005)

    def do(self, f):
        with self.lock:
            return f(self.x, self.y)


@pytest.fixture
def desk():
    w, m = Wire(), Messenger(PC, history=None)
    m.connect(w)
    run(m, lambda: m.conn == Conn.CONNECTED)
    m.request_arm()
    time.sleep(.3)
    w.do(lambda x, y: (x.key(0), x.host_accept(1)))
    run(m, lambda: m.radio.get("armed"))
    yield w, m
    m.disconnect()
    w.stop.set()
    time.sleep(.05)
    w.air.done()


def run(m, until, seconds=20):
    end = time.monotonic() + seconds
    while not until():
        assert time.monotonic() < end, m.status()
        m.process()
        time.sleep(.02)


def text(m, receipt=False, words="Meet at the gate"):
    t = m.find(m.compose(FIELD, words, receipt=receipt))
    m.submit(t.local)
    return t


def ended(t):
    return t.state not in (State.SUBMITTED, State.SENDING)


def test_sent_is_not_delivered(desk):
    w, m = desk
    t = text(m)
    run(m, lambda: ended(t))
    assert t.state == State.SENT and w.do(lambda x, y: x.get("tx_calls")) == 1
    run(m, lambda: False if time.sleep(.2) else m.radio.get("tx_bursts") == 1)
    assert t.state == State.SENT
    t = text(m, receipt=True)
    run(m, lambda: t.state == State.DELIVERED)
    assert w.texts == 2


def test_without_the_receipt_it_stays_sent(desk):
    w, m = desk
    w.do(lambda x, y: y.receipts(0, 0))
    t = text(m, receipt=True)
    run(m, lambda: ended(t))
    end = time.monotonic() + 4
    run(m, lambda: time.monotonic() > end)
    assert t.state == State.SENT


@pytest.mark.parametrize("meanwhile", ["nothing", "the operator's call", "an earlier packet"])
def test_a_text_that_never_reached_the_radio_is_not_sent(desk, meanwhile):
    """The earlier packet waits in the radio for a free channel and goes out while the Messenger waits for its own text."""
    w, m = desk
    if meanwhile == "an earlier packet":
        w.do(lambda x, y: y.ptt(1))
        time.sleep(.6)
        earlier = kiss.encode(kiss.PORT_FULL, kiss.CMD_DATA, kiss.full_packet(make_lsf(FIELD, PC, stream=False, data_type=1), b"\x05earlier\0"))
        w.do(lambda x, y: x.write(earlier))
        time.sleep(.3)
        assert w.do(lambda x, y: x.get("tx_calls")) == 0, "it did not wait"
    w.lose = True
    t = text(m)
    run(m, lambda: w.texts == 1)
    if meanwhile == "the operator's call":
        w.do(lambda x, y: x.ptt(1))
        time.sleep(1)
        w.do(lambda x, y: x.ptt(0))
    if meanwhile == "an earlier packet":
        w.do(lambda x, y: y.ptt(0))
    run(m, lambda: ended(t))
    assert w.do(lambda x, y: x.get("tx_calls")) == (meanwhile != "nothing"), "the control: something else was, or was not, on the air"
    assert t.state == State.FAILED and t.error, (t.state, t.error)
    end = time.monotonic() + 2
    run(m, lambda: time.monotonic() > end)
    assert w.texts == 1, "it was sent again by itself"


@pytest.mark.parametrize("after", [0, 0.1, None], ids=["at its start", "in the middle", "after its end"])
def test_a_text_that_is_cut_on_the_air_is_not_sent(desk, after):
    """S8-80: the radio's operator inhibits it. The radio counted the burst at its start and says later that it was cut. After its end the
    inhibit changes nothing: the control. The text is long (over 0.2 s on the air), so 0.1 s is inside it."""
    w, m = desk
    words = "x" * 80
    assert packet_air_time(len(words) + 1) > .2
    t = text(m, words=words)
    run(m, lambda: w.do(lambda x, y: x.on))
    if after is None:
        run(m, lambda: not w.do(lambda x, y: x.on))
    else:
        time.sleep(after)
    w.do(lambda x, y: x.inhibit(1))
    run(m, lambda: ended(t))
    assert t.state == (State.SENT if after is None else State.FAILED), (t.state, t.error)
    assert bool(t.error) == (after is not None)


def test_three_texts_sent_at_once_all_go_out(desk):
    """S8-80: the next one waits for the end of the one before, not for its start."""
    w, m = desk
    three = [text(m) for _ in range(3)]
    run(m, lambda: all(map(ended, three)))
    assert [t.state for t in three] == [State.SENT] * 3, [(t.state, t.error) for t in three]
    assert w.do(lambda x, y: x.get("tx_calls")) == 3


def test_a_cable_pulled_while_it_is_sent(desk):
    """Whatever the radio did, the computer cannot know: not sent, and nothing is repeated after the cable is back."""
    w, m = desk
    t = text(m)
    run(m, lambda: w.texts == 1)
    w.pulled = True
    run(m, lambda: ended(t))
    assert t.state == State.FAILED, t.state
    w.pulled = False
    run(m, lambda: m.conn == Conn.CONNECTED)
    end = time.monotonic() + 3
    run(m, lambda: time.monotonic() > end)
    assert t.state == State.FAILED and w.texts == 1
