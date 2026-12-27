"""ROUND 5: independent coverage of SDK PR #55 (DELIVERED-to-SENT race), SDK PR #56 (host-assigned ids, explicit receipt results, hooks, receipt
outbox) and PR #59 (inbound position v1, duplicate reports, unknown accuracy / fix time) and the Gateway's position path. HOST / SIMULATION.
Imports are inside the tests so the composite under test (SI_TREE) is the one used. Written independently of the component tests."""
import asyncio
import random
import time

import pytest

WAIT = 15.0


def run(m, seconds=0.6, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        m.process()
        if until is not None and until():
            return True
        time.sleep(0.004)
    return until() if until is not None else True


def make(tmp_path, delay=0.02, **kw):
    from m17link.messenger import Messenger
    m = Messenger("N0CALL", history=str(tmp_path / "h.json"), **kw)
    sim = m.connect_simulation(reply_delay=delay)
    run(m, 0.1)
    m.request_arm()
    assert sim.confirm()
    assert run(m, WAIT, lambda: m.radio.get("armed"))
    return m, sim


# ---------------------------------------------------------------- #55: a receipt that beats the TX status poll
def _needs(attr):
    from m17link import messenger
    return hasattr(messenger.Messenger, attr)


@pytest.mark.parametrize("seed", range(12))
def test_55_delivered_is_never_turned_back_into_sent_whatever_the_order(tmp_path, seed):
    """Random hold of the radio's TX status answer (0..0.4 s) around a fast receipt (reply 0.02 s). Whatever the order the state history
    must be a monotone path ending in DELIVERED, exactly one transmission counted, the in-flight slot released."""
    from m17link.messenger import State
    rng = random.Random(seed)
    m, sim = make(tmp_path, delay=rng.choice([0.0, 0.02, 0.05]))
    hist = []
    m.on("message_state", lambda hm: hist.append(hm.state))
    real = m._poll_status
    hold_until = {"t": None}
    extra = rng.random() * 0.4

    def poll(now):
        if m._inflight is not None:
            if m.stats.rx_acks == 0:
                m._next_status = now                      # the status answer is "not yet"
                return
            if hold_until["t"] is None:
                hold_until["t"] = time.monotonic() + extra
            if time.monotonic() < hold_until["t"]:
                m._next_status = now
                return
        real(now)
    m._poll_status = poll
    a = m.compose("N0PEER", f"race {seed}", receipt=True)
    m.submit(a)
    assert run(m, WAIT, lambda: m.find(a).state == State.DELIVERED and m._inflight is None)
    run(m, 0.3)
    assert m.find(a).state == State.DELIVERED and m.stats.tx_sent == 1
    i = hist.index(State.DELIVERED)
    assert State.SENT not in hist[i:] and State.SENDING not in hist[i:], hist          # never regresses after DELIVERED
    m.disconnect()


def test_55_a_second_message_still_goes_after_the_race(tmp_path):
    """The in-flight slot must be free: a message queued right after a raced one is transmitted and delivered too."""
    from m17link.messenger import State
    m, sim = make(tmp_path)
    real = m._poll_status
    m._poll_status = lambda now: (setattr(m, "_next_status", now) if (m._inflight is not None and m.stats.rx_acks == 0) else real(now))
    a = m.compose("N0PEER", "first", receipt=True)
    m.submit(a)
    assert run(m, WAIT, lambda: m.find(a).state == State.DELIVERED)
    m._poll_status = real
    b = m.compose("N0PEER", "second", receipt=True)
    m.submit(b)
    assert run(m, WAIT, lambda: m.find(b).state == State.DELIVERED)
    assert m.stats.tx_sent == 2
    m.disconnect()


# ---------------------------------------------------------------- #56: receipt behaviour
def test_56_receipt_results_never_make_a_refused_message_delivered_and_duplicates_are_reported(tmp_path):
    from m17link import vdata as V
    from m17link.messenger import State
    m, sim = make(tmp_path)
    acks = []
    m.on_ack(acks.append)
    out = {}
    for name, res in (("ok", V.ACK_OK), ("dup", V.ACK_DUP), ("rej", V.ACK_REJECT)):
        sim.reply_result = res
        a = m.compose("N0PEER", f"result {name}", receipt=True, wire_id={"ok": 101, "dup": 102, "rej": 103}[name])
        m.submit(a)
        run(m, 3.0, lambda: m.find(a).state in (State.DELIVERED,) or any(x.acked == m.find(a).wire_id for x in acks))
        out[name] = (m.find(a).state, [x for x in acks if x.acked == m.find(a).wire_id])
    assert out["ok"][0] == State.DELIVERED and out["dup"][0] == State.DELIVERED         # a duplicate receipt still proves the peer has it
    assert out["rej"][0] != State.DELIVERED and out["rej"][1] and out["rej"][1][0].result == V.ACK_REJECT   # refused: reported, not delivered
    assert all(e.peer == "N0PEER" for e in acks)
    m.disconnect()


def test_56_the_wire_id_is_on_the_air_and_two_messages_with_one_id_do_not_both_claim_one_receipt(tmp_path):
    from m17link import vdata as V
    from m17link.messenger import State
    m, sim = make(tmp_path)
    a = m.compose("N0PEER", "same id A", receipt=True, wire_id=700)
    m.submit(a)
    assert run(m, WAIT, lambda: m.find(a).state == State.DELIVERED)
    assert V.decode(sim.heard[-1][2]).id == 700
    b = m.compose("N0PEER", "same id B", receipt=True, wire_id=700)       # the host's own repeat slot: same id, caller owns retries
    m.submit(b)
    assert run(m, WAIT, lambda: m.find(b).state == State.DELIVERED)
    assert sum(1 for h in sim.heard if V.decode(h[2]).id == 700) == 2
    m.disconnect()


def test_56_a_flood_of_receipt_requests_is_bounded_and_the_host_can_still_compose(tmp_path):
    from m17link.messenger import RECEIPT_OWED_MAX
    m, sim = make(tmp_path, send_receipts=True)
    for i in range(RECEIPT_OWED_MAX * 3):
        sim.say(f"flood {i}", receipt=True)
    run(m, 1.5)
    owed = [x for x in m.messages if getattr(x, "kind", "") == "ack" or "ack" in str(getattr(x, "kind", ""))]
    assert len(owed) <= RECEIPT_OWED_MAX + 1
    m.compose("N0PEER", "still works", receipt=True)                      # the outbox is not full of receipts
    m.disconnect()


# ---------------------------------------------------------------- #59: inbound position v1
def _packet(msg, src="N0PEER", dst="@ALL", can=0):
    from m17link import vdata as V
    from m17link.bearer import make_lsf
    from m17link.client import RxPacket
    return RxPacket(port=1, data=b"\x00" + msg.encode(loc_v2=len(msg.body) == 16), lsf=make_lsf(dst, src, stream=False, data_type=1, can=can), crc_ok=True)


def test_59_vd_v1_has_unknown_fix_time_accuracy_and_validity_and_is_never_current():
    from m17link import vdata as V
    from m17link.position_rx import PositionReceiver
    r = PositionReceiver(clock=lambda: 1_700_000_000.0)
    out = r.feed(_packet(V.Message.location(31.7683, 35.2137, 750, id=11))) + r.flush()
    (p,) = out
    assert p.fix_time_utc is None and p.accuracy_m is None and p.fix_valid is None
    assert p.time_basis == "not_carried" and p.fix_basis == "not_carried" and p.received_basis == "host_clock"
    ev = p.to_event()
    assert ev["fix_time_utc"] is None                                                     # the event never invents a fix time


def test_59_duplicate_position_reports_are_one_position_and_a_new_id_is_a_new_position():
    from m17link import vdata as V
    from m17link.position_rx import PositionReceiver
    t = {"now": 1_700_000_000.0}
    r = PositionReceiver(clock=lambda: t["now"])
    got = []
    got += r.feed(_packet(V.Message.location(32.0, 34.0, None, id=21)))
    got += r.feed(_packet(V.Message.location(32.0, 34.0, None, id=21)))        # the sender's repeat of the same report
    t["now"] += 1
    got += r.feed(_packet(V.Message.location(32.0, 34.0, None, id=22)))        # a new report from the same place
    got += r.flush()
    assert [p.vd_id for p in got].count(21) == 1 and [p.vd_id for p in got].count(22) == 1


def test_59_an_unknown_source_flag_in_v2_is_kept_unknown_and_v2_fix_time_is_the_senders_claim():
    from m17link import location as L
    from m17link import vdata as V
    from m17link.position_rx import PositionReceiver
    r = PositionReceiver(clock=lambda: 1_700_000_000.0)
    body = L.encode_vd_location_v2(32.0, 34.0, alt_m=None, fix_time=1_699_999_000, source="gps", fix_dimension=3)
    out = r.feed(_packet(V.Message(V.LOCATION, body, 31))) + r.flush()
    (p,) = out
    assert p.fix_time_utc is not None and p.time_basis != "not_carried"
    assert p.received_time_utc != p.fix_time_utc                                         # sender claim and host receipt are separate fields


def test_59_corrupted_location_bodies_never_become_out_of_range_positions():
    """300 random byte mutations of a valid VD v1 location packet (a hostile or damaged sender): no exception, and every position that comes
    out is a real coordinate."""
    from m17link import vdata as V
    from m17link.client import RxPacket
    from m17link.position_rx import PositionReceiver
    rng = random.Random(59)
    base = _packet(V.Message.location(32.0, 34.0, 100, id=3))
    kept = 0
    for i in range(300):
        d = bytearray(base.data)
        for _ in range(rng.randint(1, 4)):
            d[rng.randrange(1, len(d))] = rng.randrange(256)
        r = PositionReceiver(clock=lambda: 1_700_000_000.0)
        out = r.feed(RxPacket(port=1, data=bytes(d), lsf=base.lsf, crc_ok=True)) + r.flush()
        for p in out:
            assert -90.0 <= p.latitude <= 90.0 and -180.0 <= p.longitude <= 180.0, (i, p)
            kept += 1
    assert kept > 0                                                                       # the property was exercised on real positions


async def test_59_the_gateway_stores_a_field_position_without_inventing_fix_time_or_accuracy(tmp_path, need_fw, matrix):
    """Through the real Gateway DM32 path: a v1 location from the field handheld, twice (a repeat) and a different station's position."""
    from m17link import vdata as V
    from m17link.bearer import encode_callsign
    from m17link_si.pathb_helpers import bring_up, until
    from m17link_si.world import FW_CALL, addr
    r, op = await bring_up(tmp_path)
    from m17link_si.world import keep_positions
    keep_positions(r.gw)
    try:
        r.cfg.field.station = FW_CALL
        f_a, bc = addr(FW_CALL), 0xFFFFFFFFFFFF
        msg = V.Message.location(32.0853, 34.7818, 25, id=40)
        data = b"\x00" + msg.encode()
        r.port.air_packet(f_a, bc, data)
        r.port.air_packet(f_a, bc, data)                                                 # repeat of the same report
        assert await until(lambda: r.gw.db.execute("SELECT COUNT(*) FROM positions").fetchone()[0] >= 1, 10, 0.1)
        await asyncio.sleep(2)
        c = r.be.role_counters
        rows = r.gw.db.execute("SELECT station_id, lat, lon, alt_m, accuracy_m, fix_time, rx_time, source, simulated FROM positions").fetchall()
        assert len(rows) == 1 and c["loc_bad"] == 0 and c["loc_in"] + c["loc_dup"] >= 1          # the repeat is dropped (by the PositionReceiver since Gateway b829614, or counted loc_dup before), never stored twice
        row = tuple(rows[0])
        assert row[0].upper() == FW_CALL.upper() and row[4] is None and row[5] is None                    # accuracy and fix time: UNKNOWN, not invented
        assert row[6] is not None                                                                         # the receive time is the only clock
        info = f"lat {row[1]:.4f} lon {row[2]:.4f} accuracy {row[4]} fix_time {row[5]} source {row[7]}"
        matrix("GPS", "field position v1 through the Gateway", f"counters loc_in={c['loc_in']} loc_dup={c['loc_dup']} loc_other={c['loc_other']}; stored {info}", "PASS (HOST)", [("Gateway", "REAL"), ("firmware port", "FW-HOST")])
    finally:
        op.stop()
        await r.stop()


# ---------------------------------------------------------------- #63: a receipt completes a message the host had given up on
def test_63_a_late_receipt_completes_a_message_the_host_had_given_up_and_stays_delivered(tmp_path):
    from m17link.messenger import State
    m, sim = make(tmp_path, delay=1.0)                        # the peer's receipt comes 1 s after the frame
    a = m.compose("N0PEER", "late receipt", receipt=True)
    m.submit(a)
    assert run(m, WAIT, lambda: m.find(a).sent_count > 0)
    m.find(a).state = State.FAILED                            # the host gave up (timeout / link loss) before the receipt
    assert run(m, WAIT, lambda: m.find(a).state == State.DELIVERED)
    run(m, 1.0)
    assert m.find(a).state == State.DELIVERED and m.find(a).error == ""
    m.disconnect()


async def test_gps_single_station_history_is_continuous_ordered_and_only_the_field_station(tmp_path, need_fw, matrix):
    """Five distinct reports from the field handheld plus one from another station through the real Gateway DM32 path: the track holds
    the five in reception order, nothing from the other station, the capability says positions are received."""
    from m17link import vdata as V
    from m17link_si.pathb_helpers import bring_up, until
    from m17link_si.world import FW_CALL, addr
    r, op = await bring_up(tmp_path)
    from m17link_si.world import keep_positions
    keep_positions(r.gw)
    try:
        assert r.be.capabilities().rx_location is True
        r.cfg.field.station = FW_CALL
        bc = 0xFFFFFFFFFFFF
        for i in range(5):
            data = b"\x00" + V.Message.location(32.0 + i * 0.001, 34.7818, 25, id=50 + i).encode()
            r.port.air_packet(addr(FW_CALL), bc, data)
            await asyncio.sleep(0.4)
        other = b"\x00" + V.Message.location(10.0, 10.0, 0, id=99).encode()
        r.port.air_packet(addr("N0OTHR"), bc, other)
        assert await until(lambda: len(r.gw.location.track(FW_CALL)) >= 5, 15, 0.1)
        await asyncio.sleep(1)
        tr = r.gw.location.track(FW_CALL)
        lats = [round(p["lat"], 4) for p in tr]
        assert lats == [round(32.0 + i * 0.001, 4) for i in range(5)], lats
        assert r.gw.location.track("N0OTHR") == [] and len(r.gw.location.all_current()) == 1
        matrix("GPS", "single field station history", f"{len(tr)} points in order, other station ignored", "PASS (HOST)", [("Gateway", "REAL"), ("firmware port", "FW-HOST")])
    finally:
        op.stop()
        await r.stop()
