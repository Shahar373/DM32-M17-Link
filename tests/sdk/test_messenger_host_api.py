# SPDX-License-Identifier: MIT
"""Host SDK interfaces R-SDK-1..4 (gateway/docs/integration/DM32_HOST_PATH.md): host-assigned wire ids, explicit receipt
results, on_ack / on_vd hooks and a bounded receipt outbox. SIMULATION only."""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "host", "sdk", "python"))
from m17link import vdata as V  # noqa: E402
from m17link.messenger import (OUTBOX_MAX, RECEIPT_OWED_MAX, Messenger, MessengerError, State)  # noqa: E402

WAIT = 15.0


def run(m, seconds=0.6, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        m.process()
        if until is not None and until():
            return True
        time.sleep(0.005)
    return until() if until is not None else True


def make(tmp_path, **kw):
    m = Messenger("N0CALL", history=str(tmp_path / "h.json"), **kw)
    sim = m.connect_simulation(reply_delay=0.02)
    run(m, 0.1)
    return m, sim


def arm(m, sim):
    m.request_arm()
    assert sim.confirm()
    assert run(m, WAIT, lambda: m.radio.get("armed"))


def test_r_sdk_1_the_host_chooses_the_wire_id(tmp_path):
    m, sim = make(tmp_path)
    arm(m, sim)
    a = m.compose("N0PEER", "from the gateway", receipt=True, wire_id=0x4242)
    assert m.find(a).wire_id == 0x4242
    b = m.compose("N0PEER", "next one", receipt=True)
    assert m.find(b).wire_id != 0x4242                     # the SDK's own counter is untouched by the choice
    m.submit(a)
    assert run(m, WAIT, lambda: m.find(a).state == State.DELIVERED)
    dst, t, data = sim.heard[0]
    assert V.decode(data).id == 0x4242                      # that id is on the air, and the receipt matched it
    m.disconnect()


@pytest.mark.parametrize("bad", [0, -1, 0x10000, "7", 1.5])
def test_r_sdk_1_a_bad_wire_id_is_refused(tmp_path, bad):
    m, _ = make(tmp_path)
    with pytest.raises(MessengerError):
        m.compose("N0PEER", "x", wire_id=bad)
    m.disconnect()


def test_r_sdk_1_repeating_a_message_keeps_its_id(tmp_path):
    m, sim = make(tmp_path)
    arm(m, sim)
    a = m.compose("N0PEER", "again", receipt=False, wire_id=77)
    b = m.compose("N0PEER", "again", receipt=False, wire_id=77)    # the host's own retry: same id, caller owns the retries
    assert m.find(a).wire_id == m.find(b).wire_id == 77
    m.disconnect()


@pytest.mark.parametrize("result", [V.ACK_OK, V.ACK_DUP, V.ACK_REJECT])
def test_r_sdk_2_the_receipt_result_is_on_the_wire(tmp_path, result):
    m, sim = make(tmp_path)
    arm(m, sim)
    r = m.compose_ack("N0PEER", 0x1234, result, wire_id=9)
    assert m.find(r).state == State.QUEUED and sim.heard == []        # waits for the operator like everything else
    m.submit(r)
    assert run(m, WAIT, lambda: m.find(r).state == State.SENT)
    msg = V.decode(sim.heard[0][2])
    assert msg.type == V.ACK and msg.as_ack() == (0x1234, result) and msg.id == 9
    m.disconnect()


def test_r_sdk_2_bad_arguments(tmp_path):
    m, _ = make(tmp_path)
    for kw in ({"acked": -1}, {"acked": 0x10000}, {"acked": 1, "result": 3}, {"acked": 1, "wire_id": 0}):
        with pytest.raises(MessengerError):
            m.compose_ack("N0PEER", **kw)
    m.disconnect()


def test_r_sdk_2_the_default_is_still_ok(tmp_path):
    m, sim = make(tmp_path)
    arm(m, sim)
    r = m.compose_ack("N0PEER", 5)
    m.submit(r)
    assert run(m, WAIT, lambda: m.find(r).state == State.SENT)
    assert V.decode(sim.heard[0][2]).as_ack() == (5, V.ACK_OK)
    m.disconnect()


def test_r_sdk_3_on_ack_reports_every_receipt_with_its_result(tmp_path):
    m, sim = make(tmp_path)
    arm(m, sim)
    acks = []
    m.on_ack(acks.append)
    a = m.compose("N0PEER", "hello", receipt=True)
    m.submit(a)
    assert run(m, WAIT, lambda: m.find(a).state == State.DELIVERED)
    e = acks[0]
    assert e.peer == "N0PEER" and e.acked == m.find(a).wire_id and e.result == V.ACK_OK and not e.dup and e.local == a
    sim.reply_result = V.ACK_REJECT
    b = m.compose("N0PEER", "second", receipt=True)
    m.submit(b)
    assert run(m, WAIT, lambda: any(x.acked == m.find(b).wire_id for x in acks))
    rej = [x for x in acks if x.acked == m.find(b).wire_id][0]
    assert rej.result == V.ACK_REJECT and rej.local is None       # reported, and the message is not called delivered
    assert m.find(b).state == State.SENT
    m.disconnect()


def test_r_sdk_3_on_ack_reports_duplicates_instead_of_dropping_them(tmp_path):
    m, sim = make(tmp_path)
    arm(m, sim)
    acks = []
    m.on_ack(acks.append)
    a = m.compose("N0PEER", "hello", receipt=True)
    m.submit(a)
    assert run(m, WAIT, lambda: m.find(a).state == State.DELIVERED)
    assert m.stats.rx_acks == 1
    assert [x for x in acks if x.dup] and all(x.local is None for x in acks if x.dup)   # the repeat slot: seen, not counted twice
    m.disconnect()


def test_r_sdk_3_on_vd_sees_every_message_before_filtering(tmp_path):
    m, sim = make(tmp_path)
    seen = []
    m.on_vd(seen.append)
    sim.say("over voice+data")
    sim.report_battery(7100, 55)
    assert run(m, WAIT, lambda: {e.msg.type for e in seen} >= {V.TEXT, V.BATTERY})
    assert all(e.peer == "N0PEER" and e.via in ("voice", "packet") for e in seen)
    assert any(e.dup for e in seen)                               # the repeat slot: the Gateway wants to see it
    assert m.stats.rx_vd == 1                                      # the Messenger's own counting did not change
    m.disconnect()


def test_a_failing_hook_does_not_stop_the_client(tmp_path):
    m, sim = make(tmp_path)
    m.on_vd(lambda e: 1 / 0)
    got = []
    m.on("message_in", got.append)
    sim.say("still delivered")
    assert run(m, WAIT, lambda: len(got) == 1)
    m.disconnect()


def test_r_sdk_4_owed_receipts_are_bounded_and_do_not_block_composing(tmp_path):
    """Reproduced first: 40 receipt requests with send_receipts=True left 40 queued receipts and compose() failed with
    'the outbox is full (32)' although the operator composed nothing."""
    m, sim = make(tmp_path, send_receipts=True)
    for i in range(RECEIPT_OWED_MAX + 8):
        sim.say(f"hello {i}", receipt=True, voice=False)
    assert run(m, WAIT, lambda: m.stats.rx_vd >= RECEIPT_OWED_MAX + 8)
    owed = [x for x in m.messages if x.kind == "receipt" and x.state == State.QUEUED]
    expired = [x for x in m.messages if x.kind == "receipt" and x.state == State.CANCELLED]
    assert len(owed) == RECEIPT_OWED_MAX and len(expired) == 8 and "expired" in expired[0].error
    assert expired[0].acked < owed[0].acked                        # the oldest ones expire, the newest stay
    for i in range(OUTBOX_MAX):                                    # the operator's own outbox is still the full 32
        m.compose("N0PEER", f"mine {i}")
    with pytest.raises(MessengerError):
        m.compose("N0PEER", "one too many")
    assert sim.heard == []                                         # and nothing was transmitted by itself
    m.disconnect()


def test_r_sdk_4_an_owed_receipt_still_needs_the_operator(tmp_path):
    m, sim = make(tmp_path, send_receipts=True)
    sim.say("please ack", receipt=True, voice=False)
    assert run(m, WAIT, lambda: any(x.kind == "receipt" for x in m.messages))
    r = next(x for x in m.messages if x.kind == "receipt")
    assert r.state == State.QUEUED and r.ack_result == V.ACK_OK and sim.heard == []
    arm(m, sim)
    m.submit(r.local)
    assert run(m, WAIT, lambda: r.state == State.SENT)
    assert V.decode(sim.heard[0][2]).as_ack() == (r.acked, V.ACK_OK)
    m.disconnect()


def test_existing_callers_are_unchanged(tmp_path):
    m, sim = make(tmp_path)
    a = m.compose("N0PEER", "positional", True, 0)
    assert m.find(a).wire_id >= 1 and m.find(a).kind == "text"
    m.disconnect()
