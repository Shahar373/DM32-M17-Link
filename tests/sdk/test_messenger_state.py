# SPDX-License-Identifier: MIT
"""Message state is monotonic: a verified DELIVERED never goes back, and a receipt is accepted whenever it arrives for a
frame that went to the radio. HOST + SIMULATION; the receipts are injected, so every ordering is deterministic."""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "host", "sdk", "python"))
from m17link import vdata as V  # noqa: E402
from m17link.bearer import encode_callsign  # noqa: E402
from m17link.messenger import Conn, Messenger, State  # noqa: E402

WAIT = 15.0


def run(m, seconds=0.6, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        m.process()
        if until is not None and until():
            return True
        time.sleep(0.005)
    return until() if until is not None else True


@pytest.fixture
def ms(tmp_path):
    m = Messenger("N0CALL", history=str(tmp_path / "messages.json"))
    sim = m.connect_simulation(reply_delay=3600.0)          # the simulated peer never answers: receipts are injected
    run(m, 0.1)
    m.request_arm()
    assert sim.confirm()
    assert run(m, WAIT, lambda: m.radio.get("armed"))
    yield m, sim
    m.disconnect()


def send(m, text="hello"):
    local = m.compose("N0PEER", text, receipt=True)
    m.submit(local)
    return local


def sent(m, local):
    assert run(m, WAIT, lambda: m.find(local).state == State.SENT)
    return m.find(local)


def receipt(m, wire_id, result=V.ACK_OK, dup=False, peer="N0PEER"):
    m._handle_vd(encode_callsign(peer), m.own_addr, V.Message.ack(wire_id, result, id=7), dup, "packet")


def test_receipt_after_tx_completion(ms):
    m, _ = ms
    msg = sent(m, send(m))
    receipt(m, msg.wire_id)
    assert msg.state == State.DELIVERED and m.stats.rx_acks == 1


def test_receipt_before_tx_completion_survives_the_late_status(ms):
    m, _ = ms
    real = m._poll_status
    m._poll_status = lambda now: setattr(m, "_next_status", now)      # the status answer is "not yet"
    local = send(m)
    assert run(m, WAIT, lambda: m.find(local).state == State.SENDING)
    receipt(m, m.find(local).wire_id)
    m._poll_status = real
    run(m, 0.5)
    assert m.find(local).state == State.DELIVERED and m._inflight is None


def test_duplicate_and_repeated_receipts_change_nothing(ms):
    m, _ = ms
    msg = sent(m, send(m))
    receipt(m, msg.wire_id)
    receipt(m, msg.wire_id, dup=True)
    receipt(m, msg.wire_id)
    assert msg.state == State.DELIVERED and m.stats.rx_acks == 1


def test_a_rejecting_receipt_does_not_deliver_and_a_later_good_one_does(ms):
    m, _ = ms
    msg = sent(m, send(m))
    receipt(m, msg.wire_id, V.ACK_REJECT)
    assert msg.state == State.SENT
    receipt(m, msg.wire_id, V.ACK_OK)
    assert msg.state == State.DELIVERED


def test_a_receipt_for_another_station_or_id_is_not_ours(ms):
    m, _ = ms
    msg = sent(m, send(m))
    receipt(m, msg.wire_id, peer="N0ELSE")
    receipt(m, msg.wire_id + 1)
    assert msg.state == State.SENT


def test_delayed_status_after_delivered_cannot_fail_the_message(ms):
    """DELIVERED, then the radio's 'did not report' timeout, a refusal or a link loss for the same in-flight frame."""
    m, _ = ms
    real = m._poll_status
    m._poll_status = lambda now: setattr(m, "_next_status", now)
    local = send(m)
    assert run(m, WAIT, lambda: m.find(local).state == State.SENDING)
    msg = m.find(local)
    receipt(m, msg.wire_id)
    assert msg.state == State.DELIVERED
    m._fail(msg, "the radio did not report the transmission")           # what the timeout path calls
    assert msg.state == State.DELIVERED and msg.error == "" and m._inflight is None
    m._poll_status = real
    m._link_lost("cable unplugged")
    assert msg.state == State.DELIVERED


def test_late_receipt_after_the_host_gave_up(ms):
    m, _ = ms
    local = send(m)
    msg = m.find(local)
    assert run(m, WAIT, lambda: msg.state == State.SENT)
    m._fail(msg, "the radio did not report the transmission")           # the timeout verdict, then the receipt arrives
    assert msg.state == State.FAILED
    receipt(m, msg.wire_id)
    assert msg.state == State.DELIVERED and msg.error == ""


def test_receipt_for_the_first_copy_while_a_resend_waits(ms):
    m, _ = ms
    msg = sent(m, send(m))
    m.resend(msg.local)
    assert msg.state == State.QUEUED
    receipt(m, msg.wire_id)                                             # the peer did hear the first copy
    assert msg.state == State.DELIVERED
    run(m, 0.3)
    assert m.stats.tx_sent == 1                                         # nothing was sent again


def test_a_receipt_cannot_complete_a_message_that_never_went_out(ms):
    m, _ = ms
    local = m.compose("N0PEER", "never sent", receipt=True)
    msg = m.find(local)
    receipt(m, msg.wire_id)
    assert msg.state == State.QUEUED


def test_out_of_order_callbacks_never_lower_the_state(ms):
    m, _ = ms
    msg = sent(m, send(m))
    receipt(m, msg.wire_id)
    for late in (State.SENT, State.SENDING):                            # an old status/poll result replayed
        assert msg.state == State.DELIVERED
        m._inflight = msg
        m._inflight_base = {"tx_bursts": -1}
        m._inflight_t0 = time.monotonic()
        m._inflight_air = 1.0
        m._pump(time.monotonic())
        assert msg.state == State.DELIVERED
    with pytest.raises(Exception):
        m.resend(msg.local)                                             # a delivered message cannot be re-queued
    with pytest.raises(Exception):
        m.cancel(msg.local)
    assert msg.state == State.DELIVERED


def test_reconnect_with_a_stale_status_does_not_invent_a_transmission(tmp_path):
    m = Messenger("N0CALL", history=str(tmp_path / "messages.json"))
    sim = m.connect_simulation(reply_delay=3600.0)
    run(m, 0.1)
    m.request_arm()
    assert sim.confirm()
    assert run(m, WAIT, lambda: m.radio.get("armed"))
    try:
        msg = sent(m, send(m))
        m.reconnect_backoff = 0.05
        m._link_lost("cable unplugged")
        assert run(m, WAIT, lambda: m.conn == Conn.CONNECTED)
        assert msg.state == State.SENT                                  # unchanged by the reconnect
        local2 = m.compose("N0PEER", "after", receipt=True)
        m.request_arm()
        sim2 = m._client.t.tnc if hasattr(m._client, "t") and hasattr(m._client.t, "tnc") else sim
        sim2.confirm()
        run(m, WAIT, lambda: m.radio.get("armed"))
        m.submit(local2)
        assert run(m, WAIT, lambda: m.find(local2).state == State.SENT)
        assert m.stats.tx_sent == 2                                     # one real transmission per message
        receipt(m, msg.wire_id)
        assert msg.state == State.DELIVERED and m.find(local2).state == State.SENT
    finally:
        m.disconnect()


def test_receipt_after_restart(tmp_path):
    path = str(tmp_path / "messages.json")
    m = Messenger("N0CALL", history=path)
    sim = m.connect_simulation(reply_delay=3600.0)
    run(m, 0.1)
    m.request_arm()
    assert sim.confirm()
    assert run(m, WAIT, lambda: m.radio.get("armed"))
    msg = sent(m, send(m))
    wire, local = msg.wire_id, msg.local
    m.save()
    m.disconnect()
    m2 = Messenger("N0CALL", history=path)                              # a restart: history only
    m2.connect_simulation(reply_delay=3600.0)
    try:
        old = m2.find(local)
        assert old is not None and old.state == State.SENT and old.wire_id == wire and old.sent_count == 1
        receipt(m2, wire)
        assert old.state == State.DELIVERED
        m2.save()
    finally:
        m2.disconnect()
    m3 = Messenger("N0CALL", history=path)
    assert m3.find(local).state == State.DELIVERED                      # and it stays delivered across another restart
