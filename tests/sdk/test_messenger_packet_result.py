# SPDX-License-Identifier: MIT
"""SIMULATION. The Messenger says SENT only on the radio's own word about this packet: the radio's packet number moved by
exactly one and the result under it is that it went out. A transmission of somebody else moves counters, not that word."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "host", "sdk", "python"))
from m17link import kiss as K  # noqa: E402
from m17link import vdata as V  # noqa: E402
from m17link.messenger import Messenger, State  # noqa: E402


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


class Link:
    def __init__(self, tmp_path):
        self.clock = Clock()
        self.m = Messenger("N0CALL", history=str(tmp_path / "h.json"), mono=self.clock)
        self.sim = self.m.connect_simulation(reply_delay=3600.0)
        self.real_tx = self.sim._tx_packet
        self.run(1)
        self.m.request_arm()
        assert self.sim.confirm()
        self.run(1)

    def run(self, seconds):
        for _ in range(int(seconds * 10)):
            self.clock.t += .1
            self.m.process()

    def send(self, text="hi", receipt=False):
        local = self.m.compose("N0PEER", text, receipt=receipt)
        self.m.submit(local)
        self.run(1)
        return self.m.find(local)

    def radio_does(self, fn=lambda sim: None):
        """From now on the radio does not take what the host sends; ``fn`` is what happens in it meanwhile."""
        self.sim._tx_packet = lambda lsf, data: fn(self.sim)


@pytest.fixture
def link(tmp_path):
    x = Link(tmp_path)
    yield x
    x.m.disconnect()


def burst(n=1):
    def fn(sim):
        sim.counters.tx_bursts += n
    return fn


def number(by, result, bursts=1):
    def fn(sim):
        sim._packet_id = (sim._packet_id + by) & 0xFF
        sim._packet_result = result
        sim.counters.tx_bursts += bursts
    return fn


def unknown(x, m):
    x.run(30)
    assert m.state == State.FAILED and "refused" not in m.error, (m.state, m.error)
    assert x.m.stats.tx_sent == x.sent_before


def before(x, result=None):
    """One packet that went out, so that the status goes on saying "sent" about a packet that is not the next one."""
    assert x.send("first").state == State.SENT
    x.sent_before = x.m.stats.tx_sent
    if result is not None:
        x.sim._packet_result = result


@pytest.mark.parametrize("what", [burst(1), burst(5), lambda sim: None, number(2, K.RESULT_SENT), number(40, K.RESULT_SENT),
                                  number(0, K.RESULT_SENT, 0)],
                         ids=["another-burst", "five-bursts", "nothing", "moved-by-two", "moved-by-many", "not-moved"])
def test_a_packet_the_radio_did_not_take_is_not_sent(link, what):
    before(link)
    link.radio_does(what)
    m = link.send("lost")
    unknown(link, m)
    link.run(5)
    assert link.sim.heard[-1][2] != b"lost" and m.sent_count == 1                   # never again by itself


def test_somebody_elses_refusal_says_nothing_about_this_packet(link):
    before(link)

    def refusal(sim):
        sim.counters.tx_refused += 1
    link.radio_does(refusal)
    unknown(link, link.send("lost"))


def test_the_packet_number_and_the_counters_wrap(link):
    link.sim._packet_id, link.sim.counters.tx_bursts = 255, 0xFFFFFFFF
    m = link.send("over the top")
    assert m.state == State.SENT and link.sim._packet_id == 0
    link.sim._packet_id = 254
    assert [link.send(t).state for t in ("a", "b", "c")] == [State.SENT] * 3


def test_two_texts_one_after_the_other(link):
    a, b = link.m.compose("N0PEER", "one", receipt=False), link.m.compose("N0PEER", "two", receipt=False)
    link.m.submit(a), link.m.submit(b)
    link.run(3)
    assert [link.m.find(i).state for i in (a, b)] == [State.SENT] * 2
    before_two = link.sim._packet_id
    link.radio_does()                                       # the second of a pair is lost: the first's "sent" is still there
    link.sent_before = link.m.stats.tx_sent
    c = link.send("three")
    unknown(link, c)
    assert link.sim._packet_id == before_two


def test_a_restart_of_the_radio_with_the_packet_in_flight(link):
    before(link)

    def restart(sim):
        sim._packet_id, sim._packet_result, sim.counters.tx_bursts = 0, K.RESULT_NONE, 0
    link.radio_does(restart)
    unknown(link, link.send("lost"))


def test_a_link_lost_and_found_with_the_packet_in_flight(link):
    before(link)
    link.radio_does()
    m = link.send("lost")
    assert m.state == State.SENDING
    link.sim.lose_link(True)
    link.run(2)
    assert m.state == State.FAILED
    link.sim.lose_link(False)
    link.sim._packet_id = (link.sim._packet_id + 1) & 0xFF      # whatever the radio says after it, it is not this packet's end
    link.sim._packet_result = K.RESULT_SENT
    link.run(10)
    assert m.state == State.FAILED and m.sent_count == 1 and link.m.stats.tx_sent == link.sent_before


def test_a_status_read_long_ago_is_not_the_one_to_compare_with(link):
    before(link)
    link.sim._packet_id = (link.sim._packet_id + 7) & 0xFF      # another program sent since this one last asked
    assert link.send("next").state == State.SENT


@pytest.mark.parametrize("end", [K.RESULT_SENT, K.RESULT_NONE], ids=["then-the-radio-says-sent", "and-the-radio-says-nothing"])
def test_a_receipt_before_the_status_stays_delivered(link, end):
    link.radio_does()
    local = link.m.compose("N0PEER", "hello", receipt=True)
    link.m.submit(local)
    link.run(.3)
    m = link.m.find(local)
    assert m.state == State.SENDING
    link.sim._due.append((0.0, "voice", V.Message.ack(m.wire_id, V.ACK_OK, id=900, dst=link.m.own_addr)))
    link.run(1)
    assert m.state == State.DELIVERED
    number(1, end)(link.sim)
    link.run(30)
    assert m.state == State.DELIVERED


@pytest.mark.parametrize("valid,result,expect", [
    (0x5F, K.RESULT_PACKET_QUEUED, State.FAILED),      # taken over is not sent where the firmware reports the end
    (0x1F, K.RESULT_PACKET_QUEUED, State.FAILED),      # an older one says no more than this: not confirmed
    (0x5F, K.RESULT_ABORTED, State.FAILED), (0x5F, K.RESULT_RADIO_ENDED, State.FAILED), (0x5F, K.RESULT_SENT, State.SENT)],
    ids=["queued-only", "older-firmware", "taken-back", "cut", "sent"])
def test_what_the_radio_says_under_this_packets_number(link, valid, result, expect):
    real = link.m._client.get_status
    link.m._client.get_status = lambda *a, **k: dict(real(*a, **k), valid=valid)
    link.radio_does(number(1, result))
    m = link.send("x")
    link.run(30)
    assert m.state == expect, (m.state, m.error)


def test_a_refusal_of_this_packet_is_a_refusal(link):
    link.radio_does(number(1, K.RESULT_REFUSED, 0))
    m = link.send("x")
    assert m.state == State.FAILED and m.error.startswith("refused by the radio")


def test_a_status_without_a_packet_number_is_unknown(link):
    real = link.m._client.get_status
    link.m._client.get_status = lambda *a, **k: {n: v for n, v in real(*a, **k).items() if n != "packet_id"}
    m = link.send("x")
    link.run(30)
    assert m.state == State.FAILED and "unknown" in m.error and link.sim.heard       # it went, and the radio cannot say so


def old_image(link):
    real = link.m._client.get_status
    link.m._client.get_status = lambda *a, **k: dict(real(*a, **k), valid=0x1F)


@pytest.mark.parametrize("bursts", [1, 2], ids=["its-own-hand-over", "and-the-operators-call"])
def test_an_older_firmware_never_says_sent(link, bursts):
    old_image(link)
    link.radio_does(number(1, K.RESULT_PACKET_QUEUED, bursts))
    m = link.send("x")
    link.run(30)
    assert m.state == State.FAILED and "not confirmed by the radio" in m.error and link.m.stats.tx_sent == 0 and m.sent_count == 1


def test_a_text_cut_on_the_air_is_not_sent_and_the_next_waits_for_its_end(link):
    real = link.m._client.get_status
    link.m._client.get_status = lambda *a, **k: dict(real(*a, **k), valid=0x5F)
    link.radio_does(number(1, K.RESULT_PACKET_QUEUED))
    a, b = link.m.compose("N0PEER", "one", receipt=False), link.m.compose("N0PEER", "two", receipt=False)
    link.m.submit(a), link.m.submit(b)
    link.run(3)
    assert [link.m.find(i).state for i in (a, b)] == [State.SENDING, State.SUBMITTED]      # the second is not written over the first
    link.sim._packet_result = K.RESULT_RADIO_ENDED
    link.run(.3)
    assert link.m.find(a).state == State.FAILED and "a part of it may have been on air" in link.m.find(a).error


def test_a_stale_status_answer_completes_nothing(link):
    before(link)
    stale = link.m._client.get_status()
    link.m._client.get_status = lambda *a, **k: dict(stale)
    link.radio_does(burst(1))
    unknown(link, link.send("lost"))


def test_sent_does_not_become_delivered_without_the_other_stations_receipt(link):
    m = link.send("hello", receipt=True)
    link.run(60)
    assert m.state == State.SENT
