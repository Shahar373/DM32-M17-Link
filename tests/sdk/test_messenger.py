# SPDX-License-Identifier: MIT
"""Host Messenger client (host/sdk/python/m17link/messenger.py) against SimRadio. SIMULATION only."""
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "host", "sdk", "python"))
from m17link import vdata as V  # noqa: E402
from m17link.messenger import Conn, Messenger, MessengerError, State  # noqa: E402


# Upper bound for waits on a condition that must become true. run() returns as soon as the condition holds,
# so a generous bound costs nothing on a healthy run; it only keeps a busy CI runner from failing the test
# (a 3 s budget was missed once on a loaded GitHub runner while the same commit passed in a parallel run).
# Windows in which nothing may happen (run(m, 0.3) without an assert) keep their short duration.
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
    sim = m.connect_simulation(reply_delay=0.05)
    run(m, 0.1)
    yield m, sim
    m.disconnect()


def arm(m, sim):
    m.request_arm()
    assert sim.confirm()                      # the operator's answer on the radio
    assert run(m, WAIT, lambda: m.radio.get("armed"))


def test_compose_checks(ms):
    m, _ = ms
    with pytest.raises(MessengerError):
        m.compose("N0PEER", "x" * (V.TEXT_MAX + 1))
    with pytest.raises(ValueError):
        m.compose("not a call!", "hi")
    with pytest.raises(MessengerError):
        m.compose("N0PEER", "")
    for i in range(32):
        m.compose("N0PEER", f"m{i}")
    with pytest.raises(MessengerError):
        m.compose("N0PEER", "one too many")


def test_nothing_goes_out_without_the_operator(ms):
    m, sim = ms
    local = m.compose("N0PEER", "waits for submit")
    run(m, 0.3)
    assert m.find(local).state == State.QUEUED and sim.heard == []
    assert not sim.arm_pending and not sim.armed          # connecting never asks the radio to arm
    m.submit(local)
    run(m, WAIT, lambda: m.find(local).state == State.FAILED)
    assert m.find(local).state == State.FAILED and "not armed" in m.find(local).error
    assert sim.heard == [] and sim.counters.tx_bursts == 0
    # asking is not arming: only the radio's own confirmation arms it
    m.request_arm()
    run(m, 0.3)
    assert sim.arm_pending and not m.radio.get("armed")


def test_receipt_rides_back_on_the_peers_voice(ms):
    m, sim = ms
    arm(m, sim)
    states = []
    m.on("message_state", lambda x: states.append(x.state))
    local = m.compose("N0PEER", "Meet at 6", receipt=True)
    m.submit(local)
    assert run(m, WAIT, lambda: m.find(local).state == State.DELIVERED)
    # the receipt may be read before the status that says "sent": then "delivered" stands, and "sent" is never shown (S8-73)
    assert [s for i, s in enumerate(states) if s != State.QUEUED and s not in states[:i]] in (
        [State.SUBMITTED, State.SENDING, State.SENT, State.DELIVERED], [State.SUBMITTED, State.SENDING, State.DELIVERED])
    assert run(m, WAIT, lambda: m.stats.tx_sent == 1) and m.find(local).state == State.DELIVERED
    dst, t, data = sim.heard[0]
    assert dst == "N0PEER" and t == 0x00 and V.decode(data).as_text() == "Meet at 6"
    assert m.stats.rx_acks == 1


def test_a_receipt_before_the_status_poll_stays_delivered(ms):
    """The order that failed once in CI (run 52150792576), made certain: the receipt comes at once, the status polls are slow."""
    m, sim = ms
    arm(m, sim)
    sim.reply_delay, m.status_interval = 0, 1.0
    states = []
    m.on("message_state", lambda x: states.append(x.state))
    local = m.compose("N0PEER", "quick", receipt=True)
    m.submit(local)
    assert run(m, WAIT, lambda: m.stats.tx_sent == 1 and m.find(local).state == State.DELIVERED)
    run(m, 1.2)
    assert m.find(local).state == State.DELIVERED and State.SENT not in states and len(sim.heard) == 1


def test_plain_sms_and_one_transmission_at_a_time(ms):
    m, sim = ms
    arm(m, sim)
    a = m.compose("N0PEER", "first", receipt=False)
    b = m.compose("@ALL", "second to all")
    m.submit(a)
    m.submit(b)
    assert run(m, WAIT, lambda: m.find(b).state == State.SENT)
    assert m.find(a).state == State.SENT and m.find(a).kind == "sms"
    assert [h[1] for h in sim.heard] == [0x05, 0x05] and sim.heard[1][0] == "@ALL"
    assert not m.find(b).receipt                           # no receipts from a broadcast


def test_incoming_voice_packet_and_stations(ms):
    m, sim = ms
    got = []
    m.on("message_in", got.append)
    sim.say("over voice+data")
    sim.say("over packet", voice=False)
    sim.report_battery(7100, 55)
    assert run(m, WAIT, lambda: len(got) == 2 and m.contacts.get("N0PEER") and m.contacts["N0PEER"].battery_mv)
    assert {g.via for g in got} == {"voice", "sms"} and m.unread() == 2
    m.mark_read(got[0].local)
    assert m.unread() == 1
    c = m.contacts["N0PEER"]
    assert c.battery_mv == 7100 and c.battery_pct == 55 and not c.saved


def test_receipts_we_owe_wait_for_the_operator(tmp_path):
    m = Messenger("N0CALL", send_receipts=True)
    sim = m.connect_simulation(reply_delay=0.05)
    arm(m, sim)
    sim.say("please confirm", receipt=True)
    assert run(m, WAIT, lambda: any(x.kind == "receipt" for x in m.messages))
    r = next(x for x in m.messages if x.kind == "receipt")
    run(m, 0.3)
    assert r.state == State.QUEUED and sim.heard == []     # queued, not sent
    m.submit(r.local)
    assert run(m, WAIT, lambda: r.state == State.SENT)
    incoming = next(x for x in m.messages if x.direction == "in")
    msg = V.decode(sim.heard[0][2])
    assert sim.heard[0][1] == 0x00 and msg.type == V.ACK and msg.as_ack()[0] == incoming.wire_id
    m.disconnect()


def test_history_and_contacts_persist_without_resending(tmp_path):
    path = str(tmp_path / "h.json")
    m = Messenger("N0CALL", history=path)
    sim = m.connect_simulation()
    m.add_contact("AB1CD", "Dana", "club")
    a = m.compose("AB1CD", "kept")
    m.compose("AB1CD", "submitted then restarted")
    m.submit(m.messages[-1].local)
    m.save()
    m.disconnect()
    d = json.load(open(path))
    assert d["version"] == 2 and len(d["messages"]) == 2 and len(d["sha256"]) == 64
    m2 = Messenger("N0CALL", history=path)
    assert m2.contacts["AB1CD"].name == "Dana" and m2.contacts["AB1CD"].saved
    assert m2.find(a).text == "kept"
    s = m2.messages[-1]
    assert s.state == State.QUEUED and "submit again" in s.error   # never transmitted on its own after a restart
    assert m2.compose("AB1CD", "new") > max(x.local for x in m2.messages[:-1])
    m2.remove_contact("AB1CD")
    assert "AB1CD" not in m2.contacts
    assert sim.heard == []


def test_damaged_history_is_kept_and_reported(tmp_path):
    path = tmp_path / "h.json"
    path.write_text("{not json")
    m = Messenger("N0CALL", history=str(path))
    assert m.messages == [] and "not loaded" in m.last_error
    aside = list(tmp_path.glob("h.json.damaged-*"))
    assert len(aside) == 1 and aside[0].read_text() == "{not json"
    m.compose("AB1CD", "new start")
    m.save()                                        # writes a new file; the damaged one stays aside
    assert aside[0].read_text() == "{not json" and json.loads(path.read_text())["version"] == 2


def _history_with(path, texts):
    m = Messenger("N0CALL", history=str(path))
    for t in texts:
        m.compose("AB1CD", t)
    m.save()
    return m


def test_history_backup_checksum_and_power_cut(tmp_path):
    path = tmp_path / "h.json"
    _history_with(path, ["one"])
    _history_with(path, ["two"])                    # loads "one", adds "two": .bak holds the first file
    assert (tmp_path / "h.json.bak").exists()
    assert [x.text for x in Messenger("N0CALL", history=str(path)).messages] == ["one", "two"]

    # a flipped byte that is still valid JSON: the checksum catches it and the backup copy is used
    d = json.loads(path.read_text())
    d["messages"][0]["text"] = "onE"
    path.write_text(json.dumps(d))
    m = Messenger("N0CALL", history=str(path))
    assert [x.text for x in m.messages] == ["one"] and "backup" in m.last_error and "checksum" in m.last_error

    # a cut between the two renames: no main file, only the .bak
    _history_with(path, ["three"])
    os.replace(path, str(path) + ".bak")
    assert [x.text for x in Messenger("N0CALL", history=str(path)).messages][-1] == "three"

    # a cut while the temporary file was written: a stray .messages-* is ignored
    (tmp_path / ".messages-x").write_text('{"version": 2, "mess')
    assert Messenger("N0CALL", history=str(path)).messages[-1].text == "three"


def test_history_schema_migration_and_newer_file(tmp_path):
    path = tmp_path / "h.json"
    v1 = {"version": 1, "own": "N0CALL", "next_local": 5, "next_wire": 9,
          "messages": [{"local": 4, "direction": "out", "peer": "AB1CD", "text": "old file", "state": "SENT"}],
          "contacts": [{"callsign": "AB1CD", "name": "Dana"}]}
    path.write_text(json.dumps(v1))
    m = Messenger("N0CALL", history=str(path))
    assert [x.text for x in m.messages] == ["old file"] and m.contacts["AB1CD"].name == "Dana" and not m.last_error
    m.save()
    d = json.loads(path.read_text())
    assert d["version"] == 2 and "sha256" in d

    newer = {"version": 9, "own": "N0CALL", "messages": [], "contacts": [], "future": 1}
    path.write_text(json.dumps(newer))
    m = Messenger("N0CALL", history=str(path))
    assert "newer" in m.last_error
    m.compose("AB1CD", "x")
    m.save()                                        # refused: the newer file is not written over
    assert json.loads(path.read_text()) == newer


def test_link_loss_fails_the_transmission_and_recovers(ms):
    m, sim = ms
    arm(m, sim)
    conns = []
    m.on("connection", conns.append)
    sim.reply_delay = 5.0
    local = m.compose("N0PEER", "cut off")
    m.submit(local)
    run(m, WAIT, lambda: m.find(local).state in (State.SENDING, State.SENT))
    sim.lose_link()
    assert run(m, WAIT, lambda: m.conn == Conn.RECONNECTING)
    assert m.stats.link_losses >= 1
    sim.lose_link(False)
    m.reconnect_backoff = 0.05
    assert run(m, WAIT, lambda: m.conn == Conn.CONNECTED)
    assert Conn.RECONNECTING in conns and m.stats.reconnects >= 1
    assert m.find(local).state in (State.SENT, State.FAILED)  # never silently resent
    with pytest.raises(MessengerError):
        m.submit(local)


def test_cancel_resend_delete(ms):
    m, sim = ms
    a = m.compose("N0PEER", "cancel me")
    m.cancel(a)
    assert m.find(a).state == State.CANCELLED
    m.resend(a)
    assert m.find(a).state == State.QUEUED
    m.delete(a)
    assert m.find(a) is None
    assert m.status()["label"] == "SIMULATION"


def test_a_receipt_that_beats_the_status_poll_is_not_overwritten(ms):
    """The peer's receipt can arrive before the host has seen the radio's TX counter move (a stalled host, a busy runner).
    The message is then DELIVERED already; the late TX counter must not turn it back into SENT, or the receipt is lost for good
    (it is a duplicate when the peer repeats it). Deterministic: the status answer is held back until the receipt was handled."""
    m, sim = ms
    arm(m, sim)
    real = m._poll_status
    held = {"n": 0}

    def late_poll(now):
        if m.stats.rx_acks == 0 and m._inflight is not None:
            held["n"] += 1
            m._next_status = now           # the answer is "not yet" (as if the status reply were slow)
            return
        real(now)

    m._poll_status = late_poll
    local = m.compose("N0PEER", "Meet at 6", receipt=True)
    m.submit(local)
    assert run(m, WAIT, lambda: m.stats.rx_acks == 1)           # the receipt was handled while the message was still SENDING
    assert held["n"] > 0
    run(m, 0.5)                                                  # the radio's counter is now read
    assert m.find(local).state == State.DELIVERED
    assert m._inflight is None and m.stats.tx_sent == 1
