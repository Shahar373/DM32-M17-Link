# SPDX-License-Identifier: MIT
"""SIMULATION. The SDK's Messenger (Studio's) against a whole radio, the firmware's own C code: SENT only for the packet that
went out. M17LINK_RADIO_LIB as for tests/fp31_timing."""
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if not os.environ.get("M17LINK_RADIO_LIB"):
    pytest.skip("needs a whole radio (M17LINK_RADIO_LIB)", allow_module_level=True)
sys.path.insert(0, str(ROOT / "tests" / "fp31_timing"))

from test_break_in_gateway import RealRadio, kiss, rig  # noqa: E402

from m17link.messenger import Messenger, State  # noqa: E402
from m17link.transport import SimTransport  # noqa: E402


class Wired(RealRadio):
    lose = False                                           # the packet the host writes does not arrive

    def write(self, b):
        if self.lose and any(f.port == kiss.PORT_FULL and f.cmd == kiss.CMD_DATA for f in kiss.Decoder().feed(b)):
            return None
        return super().write(b)

    def read(self):
        self.tick()
        return super().read()


@pytest.fixture
def pair(tmp_path):
    radio = Wired()
    m = Messenger(rig.CALL, history=str(tmp_path / "h.json"))
    m.connect(lambda: SimTransport(radio), simulated=True)
    run(m, 1.5)
    yield m, radio
    m.disconnect()
    radio.close()


def run(m, seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        m.process()
        time.sleep(.01)


def arm(m, radio):
    m.request_arm()
    run(m, .5)
    radio.operator_says_yes()
    run(m, 5, lambda: m.radio.get("armed"))
    assert m.radio.get("armed"), m.radio


def send(m, text, receipt=False, seconds=20):
    local = m.compose(rig.FIELD, text, receipt=receipt)
    m.submit(local)
    x = m.find(local)
    run(m, seconds, lambda: x.state not in (State.SUBMITTED, State.SENDING) and (not receipt or x.state != State.SENT))
    return x


def test_two_texts_are_sent_and_a_lost_one_is_not(pair):
    m, radio = pair
    arm(m, radio)
    first = send(m, "one")
    assert first.state == State.SENT, first.error
    assert send(m, "two").state == State.SENT
    before = m.stats.tx_sent
    radio.lose = True                                      # the radio goes on saying "sent" about the one before
    lost = send(m, "three")
    assert lost.state == State.FAILED and "unknown" in lost.error and m.stats.tx_sent == before, (lost.state, lost.error)
    radio.lose = False
    assert send(m, "four").state == State.SENT and lost.state == State.FAILED


def test_the_operators_own_call_does_not_say_that_a_lost_packet_went(pair):
    m, radio = pair
    arm(m, radio)
    assert send(m, "one").state == State.SENT
    before = m.stats.tx_sent
    radio.lose = True
    local = m.compose(rig.FIELD, "lost", receipt=False)
    m.submit(local)
    run(m, .5)
    keyed, counted = len(radio.x.bursts), m.radio["tx_bursts"]
    with radio.lock:
        radio.x.ptt(1)
    run(m, 1.5)
    with radio.lock:
        radio.x.ptt(0)
    run(m, 20, lambda: m.find(local).state != State.SENDING)
    assert len(radio.x.bursts) > keyed                      # the radio did transmit, something else
    assert m.radio["tx_bursts"] == counted                  # and does not count its operator's call as the computer's
    assert m.find(local).state == State.FAILED and m.stats.tx_sent == before, (m.find(local).state, m.find(local).error)
