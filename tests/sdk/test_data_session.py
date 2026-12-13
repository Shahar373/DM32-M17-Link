# SPDX-License-Identifier: MIT
"""DATA ONLY application session over the two-peer simulator (threads, real time). SIMULATION only."""
import json
import pathlib
import sys
import threading
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import payloads as PL  # noqa: E402
from m17link.data_session import DataOnlySession, SessionError, SimOptions, XState  # noqa: E402
from m17link.ports import PortBusy, PortRegistry  # noqa: E402


def wait(cond, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def session():
    events = []
    s = DataOnlySession(on_event=lambda k, d: events.append((k, d)), registry=PortRegistry(), auth_timeout_s=3.0)
    s.events = events
    s.connect("simulation", "N0AAA", 0, SimOptions(seed=5))
    assert wait(lambda: s.snapshot()["connection"] == "connected", 5)
    yield s
    assert s.shutdown(5)


def arm(s):
    s.request_arm()
    assert wait(lambda: s.snapshot()["arm_pending"] or s.snapshot()["armed"], 3)
    s.sim_confirm()
    assert wait(lambda: s.snapshot()["armed"], 3)


def final(s, xid, timeout=20):
    assert wait(lambda: s.find(xid).state in ("SUBMITTED", "FAILED", "CANCELLED", "TIMEOUT", "DELIVERED"), timeout)
    return s.find(xid)


def test_connection_snapshot_reports_simulation(session):
    snap = session.snapshot()
    assert snap["simulated"] and snap["label"] == "SIMULATION"
    assert "SIMULATION" in snap["capabilities"] and "TX stream" in snap["capabilities"]
    # the default simulated radio answers like the base firmware: no status extension, so inhibit is not reported
    assert snap["mtu"] == 3836 and snap["status_ext"] is None and snap["tx_inhibit"] is None
    assert snap["armed"] is False


def test_a_v2_simulated_radio_reports_inhibit_result_and_its_channel_can():
    s = DataOnlySession(on_event=lambda k, d: None, registry=PortRegistry(), auth_timeout_s=3.0)
    s.connect("simulation", "N0AAA", 5, SimOptions(seed=5, status_ext=2))
    try:
        assert wait(lambda: s.snapshot()["status_ext"] == 2, 5)
        snap = s.snapshot()
        assert snap["tx_inhibit"] is False and snap["last_result"] == "none" and snap["result_seq"] == 0
        assert snap["channel_can"] == 5 and snap["can"] == 5
    finally:
        assert s.shutdown(5)


def test_hebrew_text_reaches_the_peer_and_stops_at_submitted(session):
    arm(session)
    text = "אני בדרך לנקודה 12"
    xid = session.send("N0PEER", PL.make("hebrew", text))
    r = final(session, xid)
    assert r.state == "SUBMITTED", r.error
    assert set(r.milestones) == {"accepted", "sdk_submitted", "radio_accepted", "radio_submitted", "radio_eos",
                                 "radio_completed"}
    assert r.completion == "estimated" and r.pacing["frames"] == r.frames
    assert "remote_confirmed" not in r.milestones
    assert r.radio_delta["tx_bursts"] == 1 and r.radio_delta["tx_refused"] == 0
    assert r.bytes_submitted == r.size == len(text.encode()) and r.frames_submitted == r.frames
    assert wait(lambda: len(session.peer_received) == 1, 3)
    states = [d["state"] for k, d in session.events if k == "transfer" and d["id"] == xid]
    assert states[0] == "QUEUED" and states[-1] == "SUBMITTED" and "TRANSMITTING" in states
    assert "DELIVERED" not in states


def test_waits_for_authorization_then_times_out(session):
    xid = session.send("N0PEER", PL.make("text", "hello"))
    assert wait(lambda: session.find(xid).state == "WAITING_FOR_AUTHORIZATION", 3)
    r = final(session, xid, 8)
    assert r.state == "TIMEOUT" and "not confirmed" in r.error
    assert session.sim[1].c.tx_bursts == 0                       # nothing was keyed


def test_authorization_given_while_waiting_then_sends(session):
    xid = session.send("N0PEER", PL.make("text", "hello"))
    assert wait(lambda: session.find(xid).state == "WAITING_FOR_AUTHORIZATION", 3)
    arm(session)
    assert final(session, xid).state == "SUBMITTED"


def test_validation_empty_oversize_bad_destination_broadcast(session):
    with pytest.raises(SessionError):
        session.send("N0PEER", PL.Payload("text", b""))
    with pytest.raises(SessionError):
        session.send("N0PEER", PL.Payload("binary-file", bytes(3837)))
    with pytest.raises(SessionError):
        session.send("not a call!", PL.make("text", "x"))
    with pytest.raises(SessionError, match="broadcast"):
        session.send("@ALL", PL.make("text", "x"))
    xid = session.send("@ALL", PL.make("text", "x"), confirm_broadcast=True)
    assert session.find(xid).dst == "@ALL"


def test_no_duplicate_send_while_active(session):
    xid = session.send("N0PEER", PL.make("text", "one"))
    with pytest.raises(SessionError, match="still"):
        session.send("N0PEER", PL.make("text", "two"))
    session.cancel()
    assert final(session, xid).state == "CANCELLED"


def test_cancel_during_transmission_aborts_the_radio(session):
    arm(session)
    xid = session.send("N0PEER", PL.Payload("binary-file", bytes(range(256)) * 10))
    assert wait(lambda: session.find(xid).state == "TRANSMITTING" and session.find(xid).bytes_submitted > 200, 5)
    session.cancel()
    r = final(session, xid)
    assert r.state == "CANCELLED"
    assert session.sim[1].c.aborts == 1
    time.sleep(0.5)
    assert session.peer_received == []                          # nothing partial delivered


def test_tx_inhibit_and_busy_channel_fail_without_retry(session):
    arm(session)
    session.sim_control("busy", 5.0)
    time.sleep(0.1)
    xid = session.send("N0PEER", PL.make("text", "busy?"))
    r = final(session, xid)
    assert r.state == "FAILED" and "refused" in r.error
    assert sum(1 for k, d in session.events if k == "transfer" and d["state"] == "TRANSMITTING") == 1
    session.sim_control("inhibit", True)
    time.sleep(0.1)
    xid = session.send("N0PEER", PL.make("text", "inhibited"))
    r = final(session, xid, 8)
    assert r.state in ("TIMEOUT", "FAILED")                    # inhibit disarms: waits, then times out


def test_unplug_during_transfer_fails_and_reports_link_loss(session):
    arm(session)
    xid = session.send("N0PEER", PL.Payload("binary-file", bytes(2000)))
    assert wait(lambda: session.find(xid).state == "TRANSMITTING", 5)
    session.sim_control("unplug", True)
    r = final(session, xid)
    assert r.state in ("FAILED", "TIMEOUT")
    assert wait(lambda: session.snapshot()["connection"] == "error", 10)
    assert session.snapshot()["last_error"]


def test_manual_retry_counts_and_export_log(session):
    arm(session)
    xid = session.send("N0PEER", PL.make("json", '{"a": 1, "b": [1,2]}'))
    assert final(session, xid).state == "SUBMITTED"
    x2 = session.retry(xid)
    r2 = final(session, x2)
    assert r2.retry_count == 1 and r2.state == "SUBMITTED"
    log = json.loads(session.export_log())
    assert log["label"] == "SIMULATION" and [t["id"] for t in log["transfers"]] == [xid, x2]


def test_receive_from_peer_and_rejects(session):
    session.sim_control("peer_send", "Radio A התקבל בשעה 18:30".encode())
    assert wait(lambda: len(session.received) == 1, 5)
    r = session.received[0]
    assert r["src"] == "N0PEER" and r["text"] == "Radio A התקבל בשעה 18:30" and r["kind"] == "hebrew"
    assert wait(lambda: session.sim[2].burst is None, 3)     # the peer radio finished its burst
    session.sim_control("channel", {"corrupt": 1.0})
    session.sim_control("peer_send", b"corrupted on air")
    assert wait(lambda: session.snapshot()["rx_rejected"] >= 1, 5)
    assert len(session.received) == 1


def test_port_ownership_is_exclusive():
    reg = PortRegistry()
    reg.claim("COM4", "Conversations")
    s = DataOnlySession(registry=reg)
    try:
        with pytest.raises(PortBusy, match="Conversations"):
            s.connect("com4", "N0AAA")
        assert s.snapshot()["connection"] == "disconnected"
        reg.release("COM4", "Conversations")
        s.connect("COM4", "N0AAA")              # no such port here: fails and releases the claim
        assert wait(lambda: s.snapshot()["connection"] == "error", 5)
        assert reg.owner("COM4") is None
    finally:
        assert s.shutdown(5)


def test_repeated_connect_disconnect_leaks_no_threads():
    before = threading.active_count()
    s = DataOnlySession(registry=PortRegistry())
    for i in range(10):
        s.connect("simulation", "N0AAA", 0, SimOptions(seed=i))
        assert wait(lambda: s.snapshot()["connection"] == "connected", 5)
        s.disconnect()
        assert wait(lambda: s.snapshot()["connection"] == "disconnected", 5)
    t0 = time.monotonic()
    assert s.shutdown(5)
    assert time.monotonic() - t0 < 2.0
    assert wait(lambda: threading.active_count() <= before, 5), threading.enumerate()


def test_shutdown_during_transfer_is_safe():
    s = DataOnlySession(registry=PortRegistry())
    s.connect("simulation", "N0AAA")
    assert wait(lambda: s.snapshot()["connection"] == "connected", 5)
    s.request_arm()
    time.sleep(0.2)
    s.sim_confirm()
    assert wait(lambda: s.snapshot()["armed"], 3)
    xid = s.send("N0PEER", PL.Payload("binary-file", bytes(3000)))
    assert wait(lambda: s.find(xid).state == "TRANSMITTING", 5)
    t0 = time.monotonic()
    assert s.shutdown(5)
    assert time.monotonic() - t0 < 3.0
    assert s.find(xid).state == "CANCELLED"
