# SPDX-License-Identifier: MIT
"""Router states, evidence, idempotency, limits, loops, expiry, cancel/retry, store and forward across restarts.
Everything runs against the SIMULATED radio network (m17link.peer_sim); nothing is transmitted."""
import time

import pytest

from .conftest import Harness
from m17link_gateway import core as K
from m17link_gateway.simworld import SimWorld


def send_from(h, call, text, receipt=True):
    with h.core.lock:
        return h.core.sim.station(call).send(h.cfg.gateway.callsign, text, receipt=receipt)


def received(h, n=1):
    return h.until(lambda: h.core.db.scalar("SELECT COUNT(*) FROM messages WHERE direction = 'in' AND kind = 'text'")
                   >= n)


def test_radio_to_gateway_hebrew_and_owed_receipt(gw):
    gw.connected()
    send_from(gw, "4X1AAA", "שלום מהשטח 73")
    assert received(gw)
    m = gw.core.list_messages(direction="in")[0]
    assert m["text"] == "שלום מהשטח 73" and m["state"] == K.RECEIVED and m["src_ref"] == "4X1AAA"
    assert m["simulated"] is True
    # the receipt the gateway owes is a transmission too: it waits for a person
    assert gw.until(lambda: any(q["kind"] == "receipt" for q in gw.core.queue()))
    r = [q for q in gw.core.queue() if q["kind"] == "receipt"][0]
    assert r["state"] == K.WAITING_FOR_AUTHORIZATION
    # heard is recorded, but a heard station is not "online"
    c = gw.core.contacts()[0]
    assert c["callsign"] == "4X1AAA" and c["last_heard"] and "online" not in c


def test_full_round_trip_evidence_states(gw):
    gw.connected()
    m, created = gw.core.submit_message("web", "op", "radio", "4x1aaa", "תודה, התקבל", actor="t")
    assert created and m["dst_ref"] == "4X1AAA" and m["state"] == K.QUEUED and m["queued_at"]
    assert gw.until(lambda: gw.state(m["id"]) == K.WAITING_FOR_AUTHORIZATION)
    time.sleep(0.05)
    for _ in range(20):
        gw.core.step()
    assert gw.state(m["id"]) == K.WAITING_FOR_AUTHORIZATION, "never transmitted without an authorization"
    gw.core.authorize(m["id"], "t")
    # authorized by the gateway, but the radio is not armed: it waits for the radio's operator; nothing goes to air
    assert gw.until(lambda: "confirm Host TX" in gw.core.get_message(m["id"])["detail"])
    msg = gw.core.get_message(m["id"])
    assert msg["state"] == K.WAITING_FOR_AUTHORIZATION and msg["authorized_by"] == "t" and not msg["submitted_at"]
    with gw.core.lock:
        gw.core.request_arm("t")
    assert gw.until(lambda: gw.core.sim.gateway_radio.arm_pending)
    with gw.core.lock:
        assert gw.core.sim.confirm_gateway_tx()
    assert gw.until(lambda: gw.state(m["id"]) == K.DELIVERED, 8)
    msg = gw.core.get_message(m["id"])
    assert msg["sent_at"] and msg["delivered_at"] and msg["submitted_at"] <= msg["sent_at"] <= msg["delivered_at"]
    assert gw.core.db.scalar("SELECT COUNT(*) FROM delivery_receipts WHERE message_id = ?", (m["id"],)) == 1
    assert any("תודה, התקבל" in str(r) for r in gw.core.sim.station("4X1AAA").log.received)


def test_sent_without_receipt_is_not_delivered(tmp_path):
    h = Harness(tmp_path, authorization={"mode": "simulated-auto"})
    try:
        h.connected()
        st = h.core.sim.station("4X1BBB")
        st.auto_receipts = False
        m, _ = h.core.submit_message("web", "op", "radio", "4X1BBB", "no receipt please", actor="t", receipt=True)
        assert h.until(lambda: h.state(m["id"]) == K.AWAITING_ACK, 8)
        h.core.step()
        assert h.state(m["id"]) == K.AWAITING_ACK  # never inferred
    finally:
        h.close()


def test_long_running_maps_stay_bounded(tmp_path):
    """A gateway runs for months: a message with no receipt is final at SENT and must not stay in the SDK id map,
    and the periodic trim keeps only ids the bounded SDK history still knows."""
    h = Harness(tmp_path, authorization={"mode": "simulated-auto"})
    try:
        h.connected()
        ids = []
        for i in range(5):
            m, _ = h.core.submit_message("web", "op", "radio", "4X1AAA", f"no receipt {i}", actor="t", receipt=False)
            ids.append(m["id"])
        assert h.until(lambda: all(h.state(x) == K.SENT for x in ids), 20)
        assert not any(v in ids for v in h.core._sdk_map.values())
        known = h.core.radio.known_locals()
        for n in range(1300):                       # stale ids the SDK no longer remembers
            h.core._sdk_map[10_000_000 + n] = "gone"
        h.core._trim_maps()
        assert len(h.core._sdk_map) <= len(known) + 1
    finally:
        h.close()


def test_idempotency_and_validation(gw):
    a, c1 = gw.core.submit_message("web", "op", "radio", "4X1AAA", "one", actor="t", idempotency_key="k1")
    b, c2 = gw.core.submit_message("web", "op", "radio", "4X1AAA", "one", actor="t", idempotency_key="k1")
    assert c1 and not c2 and a["id"] == b["id"]
    assert gw.core.db.scalar("SELECT COUNT(*) FROM messages") == 1
    with pytest.raises(K.GatewayError, match="too long"):
        gw.core.submit_message("web", "op", "radio", "4X1AAA", "א" * 41, actor="t")
    with pytest.raises(K.GatewayError, match="callsign"):
        gw.core.submit_message("web", "op", "radio", "not a call!", "x", actor="t")
    with pytest.raises(K.GatewayError, match="empty"):
        gw.core.submit_message("web", "op", "radio", "4X1AAA", "   ", actor="t")
    with pytest.raises(K.GatewayError, match="NUL"):
        gw.core.submit_message("web", "op", "radio", "4X1AAA", "a\x00b", actor="t")


def test_tag_prefix_counts_toward_limit(gw):
    m, _ = gw.core.submit_message("telegram", "dana", "radio", "4X1AAA", "hi", actor="t")
    assert m["text"] == "GW/dana: hi"
    with pytest.raises(K.GatewayError, match="after the sender tag"):
        gw.core.submit_message("telegram", "dana", "radio", "4X1AAA", "x" * 75, actor="t")


def test_loops_blocked(gw):
    with pytest.raises(K.GatewayError, match="loop"):
        gw.core.submit_message("radio", "4X1AAA", "telegram", "1", "x", actor="t", hops=2)
    with pytest.raises(K.GatewayError, match="no route"):
        gw.core.submit_message("radio", "4X1AAA", "radio", "4X1BBB", "x", actor="t")
    assert gw.core.counters["loops_blocked"] == 2


def test_queue_limits_backpressure(tmp_path):
    h = Harness(tmp_path, messages={"queue_limit": 5, "per_destination_limit": 3})
    try:
        for i in range(3):
            h.core.submit_message("web", "op", "radio", "4X1AAA", f"m{i}", actor="t")
        with pytest.raises(K.QueueFull):
            h.core.submit_message("web", "op", "radio", "4X1AAA", "m3", actor="t")
        h.core.submit_message("web", "op", "radio", "4X1BBB", "b0", actor="t")
        h.core.submit_message("web", "op", "radio", "4X1BBB", "b1", actor="t")
        with pytest.raises(K.QueueFull) as e:
            h.core.submit_message("web", "op", "radio", "4X1BBB", "b2", actor="t")
        assert e.value.status == 429
    finally:
        h.close()


def test_expiry(gw):
    m, _ = gw.core.submit_message("web", "op", "radio", "4X1AAA", "short life", actor="t", ttl_s=1)
    time.sleep(1.2)
    gw.core._next_expire = 0
    gw.core.step()
    assert gw.state(m["id"]) == K.EXPIRED


def test_cancel_and_manual_retry_needs_new_authorization(gw):
    gw.connected()
    m, _ = gw.core.submit_message("web", "op", "radio", "4X1AAA", "cancel me", actor="t")
    gw.core.authorize(m["id"], "t")
    gw.core.cancel(m["id"], "t") if gw.state(m["id"]) in K.PENDING_RADIO else None
    gw.until(lambda: gw.state(m["id"]) in K.FINAL or gw.state(m["id"]) == K.SUBMITTED)
    if gw.state(m["id"]) == K.SUBMITTED:
        gw.core.cancel(m["id"], "t")
    assert gw.state(m["id"]) == K.CANCELLED
    with pytest.raises(K.Conflict):
        gw.core.cancel(m["id"], "t")
    r = gw.core.retry(m["id"], "t")
    assert r["state"] == K.QUEUED and r["authorized_by"] is None
    assert gw.core.db.scalar("SELECT COUNT(*) FROM audit_events WHERE action = 'message.retry'") == 1


def test_illegal_transition_refused(gw):
    m, _ = gw.core.submit_message("web", "op", "radio", "4X1AAA", "x", actor="t")
    with pytest.raises(K.Conflict):
        gw.core._set_state(m["id"], K.DELIVERED, "made up")


def test_store_and_forward_survives_restart_without_auto_transmit(tmp_path):
    h = Harness(tmp_path, authorization={"mode": "manual"})
    try:
        h.connected()
        m, _ = h.core.submit_message("web", "op", "radio", "4X1BBB", "after the restart", actor="t")
        h.core.authorize(m["id"], "t")
        assert h.core.get_message(m["id"])["authorized_by"] == "t"
        core = h.restart()
        msg = core.get_message(m["id"])
        assert msg["text"] == "after the restart"
        assert msg["authorized_by"] is None, "authorization does not survive a restart"
        h.connected()
        for _ in range(30):
            core.step()
        assert h.state(m["id"]) == K.WAITING_FOR_AUTHORIZATION
        assert core.sim.gateway_radio.c.__dict__.get("tx_packets", 0) == 0 if hasattr(core.sim.gateway_radio, "c") else True
        assert core.db.scalar("SELECT COUNT(*) FROM system_events WHERE kind = 'recovery'") == 1
    finally:
        h.close()


def test_in_flight_at_crash_needs_new_authorization(tmp_path):
    h = Harness(tmp_path)
    try:
        m, _ = h.core.submit_message("web", "op", "radio", "4X1AAA", "x", actor="t")
        with h.core.db.tx() as c:  # as if the gateway died right after handing it to the SDK
            c.execute("UPDATE messages SET state = 'SUBMITTED', authorized_by = 't', sdk_local = 5 WHERE id = ?",
                      (m["id"],))
            c.execute("DELETE FROM message_queue WHERE message_id = ?", (m["id"],))
        core = h.restart()
        msg = core.get_message(m["id"])
        assert msg["state"] == K.WAITING_FOR_AUTHORIZATION and "interrupted" in msg["detail"]
        assert core.db.scalar("SELECT COUNT(*) FROM message_queue WHERE message_id = ?", (m["id"],)) == 1
        assert [q["id"] for q in core.queue()] == [m["id"]]
    finally:
        h.close()


def test_radio_unplug_message_waits_then_reconnects(tmp_path):
    h = Harness(tmp_path, authorization={"mode": "simulated-auto"})
    try:
        h.connected()
        with h.core.lock:
            h.core.sim.unplug_gateway(True)
        assert h.until(lambda: not h.core.radio.connected, 5)
        m, _ = h.core.submit_message("web", "op", "radio", "4X1AAA", "while unplugged", actor="t")
        assert h.until(lambda: h.state(m["id"]) == K.WAITING_FOR_RADIO)
        with h.core.lock:
            h.core.sim.unplug_gateway(False)
        assert h.until(lambda: h.core.radio.connected, 8)
        assert h.until(lambda: h.state(m["id"]) in (K.AWAITING_ACK, K.DELIVERED), 10)
        ev = [r["state"] for r in h.core.db.query("SELECT state FROM connection_events WHERE channel = 'radio'")]
        assert "connected" in ev and len(ev) >= 3
    finally:
        h.close()


def test_tx_inhibit_reported_and_refused(tmp_path):
    h = Harness(tmp_path, authorization={"mode": "simulated-auto"})
    try:
        h.connected()
        with h.core.lock:
            h.core.sim.set_inhibit(True)
        assert h.until(lambda: h.core.radio.tx_inhibit is True, 3)
        m, _ = h.core.submit_message("web", "op", "radio", "4X1AAA", "inhibited", actor="t")
        # authorized (simulated-auto), but the radio's TX inhibit holds it: only the radio's operator can lift it
        assert h.until(lambda: "TX inhibit" in h.core.get_message(m["id"])["detail"], 5)
        assert h.state(m["id"]) == K.WAITING_FOR_AUTHORIZATION
        assert h.core.radio_view()["tx_inhibit"] is True
    finally:
        h.close()


def test_legacy_tnc_is_unsupported_not_used(tmp_path):
    from .conftest import make_cfg
    from m17link_gateway.core import GatewayCore, wait_until
    cfg = make_cfg(tmp_path)
    world = SimWorld("4X1GW", ["4X1AAA"], gateway_radio={"control_ext": False})
    core = GatewayCore(cfg, sim_world=world)
    try:
        assert wait_until(lambda: core.radio.state.connection == "unsupported", 6, step=core.step, interval=0.005)
        m, _ = core.submit_message("web", "op", "radio", "4X1AAA", "x", actor="t")
        for _ in range(10):
            core.step()
        assert core.get_message(m["id"])["state"] == K.WAITING_FOR_RADIO
    finally:
        core.stop()


def test_radio_restart_detected(tmp_path):
    h = Harness(tmp_path)
    try:
        h.connected()
        assert h.until(lambda: h.core.radio.state.status is not None, 3)
        with h.core.lock:
            h.core.sim.restart_gateway_radio()
        assert h.until(lambda: h.core.db.scalar("SELECT COUNT(*) FROM radio_events WHERE kind = 'restart'") >= 1
                       or h.core.db.scalar("SELECT COUNT(*) FROM connection_events WHERE state != 'connected'") >= 1, 6)
    finally:
        h.close()


def test_duplicate_radio_message_suppressed(gw):
    from types import SimpleNamespace
    gw.connected()
    hm = SimpleNamespace(peer="4X1AAA", text="dup", wire_id=42, kind="text", via="packet", receipt=False)
    with gw.core.lock:
        gw.core._on_radio_message(hm)
        gw.core._on_radio_message(hm)
    assert gw.core.db.scalar("SELECT COUNT(*) FROM messages WHERE text = 'dup'") == 1
    assert gw.core.counters["duplicates"] == 1
    sms = SimpleNamespace(peer="4X1AAA", text="sms", wire_id=0, kind="sms", via="packet", receipt=False)
    with gw.core.lock:
        gw.core._on_radio_message(sms)
        gw.core._on_radio_message(sms)
    assert gw.core.db.scalar("SELECT COUNT(*) FROM messages WHERE text = 'sms'") == 2


def test_search_escapes_wildcards(gw):
    gw.core.submit_message("web", "op", "radio", "4X1AAA", "100% done", actor="t")
    gw.core.submit_message("web", "op", "radio", "4X1AAA", "100 done", actor="t")
    assert [m["text"] for m in gw.core.list_messages(q="100%")] == ["100% done"]
    assert len(gw.core.list_messages(q="done", limit=1)) == 1


def test_authorized_message_after_reconnect_is_transmitted_exactly_once(tmp_path):
    """Regression (found by tools/gateway_stress.py): an authorized message that waited for the radio was handed to
    the SDK, then the WAITING_FOR_RADIO -> SUBMITTED change was refused, so every pump pass transmitted it again."""
    h = Harness(tmp_path)
    try:
        h.connected()
        with h.core.lock:
            h.core.request_arm("t")
        assert h.until(lambda: h.core.sim.gateway_radio.arm_pending)
        with h.core.lock:
            assert h.core.sim.confirm_gateway_tx()
        assert h.until(lambda: h.core.radio.armed)
        with h.core.lock:
            h.core.sim.unplug_gateway(True)
        assert h.until(lambda: not h.core.radio.connected, 5)
        m, _ = h.core.submit_message("web", "op", "radio", "4X1AAA", "once only", actor="t")
        assert h.until(lambda: h.state(m["id"]) == K.WAITING_FOR_RADIO)
        h.core.authorize(m["id"], "t")
        assert h.core.get_message(m["id"])["authorized_by"] == "t"
        with h.core.lock:
            h.core.sim.unplug_gateway(False)
        assert h.until(lambda: h.core.radio.connected, 8)
        assert h.until(lambda: h.state(m["id"]) == K.DELIVERED, 10), h.core.get_message(m["id"])["detail"]
        for _ in range(200):
            h.core.step()
        got = [r["text"] for r in h.core.sim.station("4X1AAA").log.received if "once only" in r["text"]]
        assert len(got) == 1, got
        assert h.core.get_message(m["id"])["attempts"] == 1
        assert h.core.loop_errors == 0
    finally:
        h.close()


def test_submit_refused_by_state_machine_never_reaches_the_radio(tmp_path):
    h = Harness(tmp_path)
    try:
        h.connected()
        m, _ = h.core.submit_message("web", "op", "radio", "4X1AAA", "never on air", actor="t")
        h.core.cancel(m["id"], "t")
        sent_before = h.core.sim.gateway_radio.c.__dict__.copy()
        with h.core.lock:
            h.core._submit_to_sdk(h.core.get_message(m["id"]))     # a CANCELLED message
        assert h.state(m["id"]) == K.CANCELLED
        for _ in range(100):
            h.core.step()
        assert not any("never on air" in r["text"] for r in h.core.sim.station("4X1AAA").log.received)
        assert h.core.sim.gateway_radio.c.__dict__.get("tx_bursts") == sent_before.get("tx_bursts")
    finally:
        h.close()
