"""Reliable messaging across the composite tree. REAL: firmware messenger (m17l_msgr.c, reliable and legacy builds, host
shim), Gateway Reliable/AckResponder/MessageService, Gateway modulator/demodulator, SDR decoder, SDK vdata.
DOUBLES (named): the radio under the firmware (fwnode.c: slot, TX result, busy), the Gateway simulator backend (no
physical backend can send VD text/ack yet), virtual firmware clock = wall x 4.
Interfaces that were missing in round 2 and are CLOSED in round 3 (verified, not assumed):
  I-1 RxFrame.ackreq/text_crc from a decoded VD packet   closed (SDR vd_ack_requested/vd_crc + Gateway)
  I-2 / R-SDR-1 a VD ACK (type 6) decoded and handed over  closed (SDR PR #48 on_ack, Gateway 9f303ee); the D7 glue is now redundant
  I-3 / R-TX-1  physical Gateway backends transmit VD text/ack  closed in the Gateway (M17Modulator.frame_baseband, allow_physical
                default OFF); still unverified on a radio
Label: HOST + SIMULATION + SYNTHETIC."""
import asyncio
import time

import pytest

from m17link_si import world
from m17link_si.world import FW_CALL, GW_CALL

pytestmark = pytest.mark.usefixtures("need_fw")


async def until(pred, timeout=12.0, step=0.05):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        if pred():
            return True
        await asyncio.sleep(step)
    return pred()


def missed(rig, mid):
    """The Gateway's own verdict after its last window: state stays TRANSMITTED, evidence says receipt_missing."""
    return lambda: gw_msg(rig, mid)["state"] == "ACKNOWLEDGED" or gw_msg(rig, mid)["evidence"].get("delivery") == "receipt_missing"


def text_frames(rig):
    return [f for f in rig.gw_tx if f.kind == "text" and f.vd_id is not None]


def gw_msg(rig, mid):
    return rig.gw.messages.get(mid)


async def rig_(tmp_path, **kw):
    r = world.ReliableRig(tmp_path, **kw)
    await r.start()
    return r


# ---- firmware -> Gateway --------------------------------------------------------------------------------------------
async def test_fw_to_gateway_real_path_acked_without_any_glue(tmp_path):
    """REAL PATH, no glue: the DM32 asks for a receipt; the real SDR decoder (`vd_ack_requested`) and the Gateway demodulator
    carry ACKREQ, the Gateway's AckResponder answers over its real TX adapter, the firmware ends DELIVERED in one attempt and
    the Gateway shows the text once. (Interface I-1: closed by Gateway 0fa6d20 + SDR d92c47d; on an older tree this test
    reports XFAIL.)"""
    r = await rig_(tmp_path)
    try:
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "receipt please")
        assert await until(lambda: r.fw.last_sent()["state"] in ("UNKNOWN", "DELIVERED", "FAILED", "EXPIRED"), 40)
        if not any(f.ackreq for f in r.gw_rx):
            pytest.xfail("I-1 open in this tree: the demodulated frame carries no ACKREQ (owner: Gateway modem.py / SDR decoder)")
        assert r.fw.last_sent()["state"] == "DELIVERED" and r.fw.last_sent()["tries"] == 1
        assert [m["text"] for m in r.gw.messages.list(direction="in")] == ["receipt please"]
        assert r.glued_rx == 0
    finally:
        await r.stop()


async def test_fw_to_gateway_with_glue_delivered_once(tmp_path):
    """GLUE I-1 (RxFrame.ackreq/text_crc from the decoded payload): ack returns over the air, one attempt, DELIVERED."""
    r = await rig_(tmp_path, glue_rx_fields=True)
    try:
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "hello gateway")
        assert await until(lambda: r.fw.last_sent()["state"] == "DELIVERED")
        assert r.fw.last_sent()["tries"] == 1 and r.fw.counter("retries") == 0
        assert len([m for m in r.gw.messages.list(direction="in")]) == 1
        acks = [f for f in r.gw_tx if f.kind == "ack"]
        assert len(acks) == 1 and acks[0].payload == b"\x00"
    finally:
        await r.stop()


async def test_fw_to_gateway_lost_ack_firmware_retries_gateway_shows_once(tmp_path):
    """The Gateway's ack is lost on air: the firmware resends (attempt 2), the Gateway re-acks with result 1 (duplicate)
    and shows the text ONCE (duplicate suppression, key includes the CRC)."""
    r = await rig_(tmp_path, glue_rx_fields=True)
    try:
        r.air.drop_next = ["ack"]
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "ack will be lost")
        assert await until(lambda: r.fw.last_sent()["state"] == "DELIVERED", 40)
        assert r.fw.last_sent()["tries"] == 2
        assert [m["text"] for m in r.gw.messages.list(direction="in")] == ["ack will be lost"]
        assert [f.payload for f in r.gw_tx if f.kind == "ack"] == [b"\x00", b"\x01"]   # ok, then duplicate
    finally:
        await r.stop()


async def test_fw_to_gateway_lost_data_then_delivered(tmp_path):
    r = await rig_(tmp_path, glue_rx_fields=True)
    try:
        r.air.drop_next = ["data"]
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "first copy lost")
        assert await until(lambda: r.fw.last_sent()["state"] == "DELIVERED", 40)
        assert r.fw.last_sent()["tries"] == 2
        assert len(r.gw.messages.list(direction="in")) == 1
    finally:
        await r.stop()


async def test_fw_to_gateway_everything_lost_stops_at_three_attempts(tmp_path):
    r = await rig_(tmp_path, glue_rx_fields=True)
    try:
        r.air.drop_next = ["data"] * 10
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "into the void")
        assert await until(lambda: r.fw.last_sent()["state"] in ("UNKNOWN", "EXPIRED", "FAILED", "DELIVERED"), 60)
        s = r.fw.last_sent()
        assert s["state"] != "DELIVERED" and s["tries"] == 3
        assert len([d for d in r.fw_tx if d[1] == 0]) == 3                      # exactly three copies on air
        assert r.gw.messages.list(direction="in") == []
    finally:
        await r.stop()


async def test_fw_to_gateway_late_ack_turns_unknown_into_delivered(tmp_path):
    """Firmware contract section 6: a late ack after the last window moves UNKNOWN to DELIVERED."""
    r = await rig_(tmp_path, glue_rx_fields=True)
    try:
        r.air.drop_next = ["ack", "ack", "ack"]
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "late ack")
        assert await until(lambda: r.fw.last_sent()["state"] == "UNKNOWN", 60)
        from m17link import vdata
        ack = vdata.Message.ack(r.fw.last_sent()["wire"], 0, id=9).encode()
        r.fw.set_now(r.vnow())
        r.fw.rx_packet(r.gw_addr, r.fw_addr, ack)
        assert r.fw.last_sent()["state"] == "DELIVERED" and r.fw.counter("late_acks") == 1
        assert len(r.gw.messages.list(direction="in")) == 1                     # still once
    finally:
        await r.stop()


# ---- Gateway -> firmware ----------------------------------------------------------------------------------------------
def test_physical_gateway_backend_hands_reliable_to_the_gateway_only_with_receipts_and_opt_in_R_SDR_1_closed():
    """REAL: the Gateway's own capability decision for a physical SDR backend with the real M17Demodulator. R-SDR-1 is closed
    (SDR PR #48 `on_ack`/`vd_repeats` + Gateway 9f303ee feature detection): with the operator opt-in the owner is "gateway".
    Every guard still holds: no opt-in -> none; TX not allowed -> none; a receiver without receipts -> none."""
    import types
    from m17link_vgw.radio import modem
    from m17link_vgw.config import load
    cfg = load(None, {"messaging": {"reliable": {"enabled": True, "allow_physical": True}}})
    dem = modem.M17Demodulator(world.RATE, world.OFF, lambda f: None, receiver="modem", simulated=False)
    assert dem.ack_rx_supported and dem.vd_repeats_active in ("report", "suppress")
    assert modem.physical_reliable_capability(cfg, True, dem)[0] == "gateway"
    off = load(None, {"messaging": {"reliable": {"enabled": True}}})                    # allow_physical defaults to off
    assert modem.physical_reliable_capability(off, True, dem)[0] == "none"
    assert modem.physical_reliable_capability(cfg, False, dem)[0] == "none"             # TX not enabled
    blind = types.SimpleNamespace(ack_rx_supported=False)
    assert modem.physical_reliable_capability(cfg, True, blind)[0] == "none"


async def test_gateway_to_fw_real_path_ack_reaches_gateway_without_glue_R_SDR_1_closed(tmp_path):
    """REAL PATH, no glue (this was the I-2 witness): the firmware messenger acks, the SDR decodes the VD ack, the Gateway
    matches it: ACKNOWLEDGED after ONE transmission; the handheld shows the text once; the firmware did not retry Gateway traffic."""
    r = await rig_(tmp_path)
    try:
        m = r.gw.messages.create(FW_CALL, "gateway text", origin="web")
        assert await until(lambda: gw_msg(r, m["id"])["state"] == "ACKNOWLEDGED", 40)
        assert gw_msg(r, m["id"])["evidence"]["ack_after_transmissions"] == 1
        assert len(text_frames(r)) == 1
        assert [t for t, _ in r.fw.inbox()] == ["gateway text"]
        assert r.fw.counter("retries") == 0
    finally:
        await r.stop()


async def test_gateway_to_fw_with_glue_acknowledged_after_one_attempt(tmp_path):
    r = await rig_(tmp_path, glue_vd_ack=True)
    try:
        m = r.gw.messages.create(FW_CALL, "hi dm32", origin="web")
        assert await until(lambda: gw_msg(r, m["id"])["state"] == "ACKNOWLEDGED")
        ev = gw_msg(r, m["id"])["evidence"]
        assert ev["reliable"]["owner"] == "gateway" and ev["ack_after_transmissions"] == 1
        assert len(text_frames(r)) == 1 and [t for t, _ in r.fw.inbox()] == ["hi dm32"]
    finally:
        await r.stop()


async def test_gateway_to_fw_lost_ack_gateway_retries_handheld_shows_once(tmp_path):
    r = await rig_(tmp_path, glue_vd_ack=True)
    try:
        r.air.drop_next = ["ack"]
        m = r.gw.messages.create(FW_CALL, "ack lost", origin="web")
        assert await until(lambda: gw_msg(r, m["id"])["state"] == "ACKNOWLEDGED", 40)
        assert len(text_frames(r)) == 2 and gw_msg(r, m["id"])["evidence"]["ack_after_transmissions"] == 2
        assert [t for t, _ in r.fw.inbox()] == ["ack lost"]                      # shown once
        assert r.fw.counter("dup_reacked") == 1
    finally:
        await r.stop()


async def test_gateway_to_fw_everything_lost_three_copies_then_stop(tmp_path):
    r = await rig_(tmp_path, glue_vd_ack=True)
    try:
        r.air.drop_next = ["data"] * 10
        m = r.gw.messages.create(FW_CALL, "lost", origin="web")
        assert await until(missed(r, m["id"]), 60)
        assert gw_msg(r, m["id"])["state"] == "TRANSMITTED"
        await asyncio.sleep(1.5)                                                 # nothing more may follow
        assert len(text_frames(r)) == 3 and r.fw.inbox() == []
    finally:
        await r.stop()


async def test_exactly_one_retry_owner_in_each_direction(tmp_path):
    """Gateway->DM32: the Gateway owns retries and the firmware's retry counter stays 0. DM32->Gateway: the firmware owns
    them and the Gateway sends no text copy. Both with a lost ack so a retry is forced."""
    r = await rig_(tmp_path, glue_vd_ack=True, glue_rx_fields=True)
    try:
        r.air.drop_next = ["ack"]
        m = r.gw.messages.create(FW_CALL, "owner a", origin="web")
        assert await until(lambda: gw_msg(r, m["id"])["state"] == "ACKNOWLEDGED", 40)
        assert r.fw.counter("retries") == 0 and len(text_frames(r)) == 2
        n_gw = len(text_frames(r))
        r.air.drop_next = ["ack"]
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "owner b")
        assert await until(lambda: r.fw.last_sent()["state"] == "DELIVERED", 40)
        assert r.fw.last_sent()["tries"] == 2 and len(text_frames(r)) == n_gw    # the Gateway added no text copy
    finally:
        await r.stop()


# ---- legacy compatibility ---------------------------------------------------------------------------------------------
async def test_legacy_firmware_peer_no_ack_text_shown_once_and_no_retry_storm(tmp_path):
    """A legacy DM32 build (M17L_RELIABLE=0) ignores ACKREQ: it shows the text once and never acks. The Gateway must not
    claim delivery and must stop at its limit."""
    r = await rig_(tmp_path, fw_reliable=False, glue_vd_ack=True)
    try:
        m = r.gw.messages.create(FW_CALL, "to a legacy radio", origin="web")
        assert await until(missed(r, m["id"]), 40)
        assert gw_msg(r, m["id"])["state"] == "TRANSMITTED"
        assert len(text_frames(r)) == 3
        assert [t for t, _ in r.fw.inbox()][:1] == ["to a legacy radio"] and len(r.fw.inbox()) == 1
        assert r.fw.counter("acks_tx") == 0
    finally:
        await r.stop()


async def test_legacy_firmware_sender_to_gateway_arrives_once(tmp_path):
    r = await rig_(tmp_path, fw_reliable=False, glue_rx_fields=True)
    try:
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "from legacy")
        assert await until(lambda: len(r.gw.messages.list(direction="in")) >= 1)
        await asyncio.sleep(1.0)
        assert [m["text"] for m in r.gw.messages.list(direction="in")] == ["from legacy"]
    finally:
        await r.stop()


# ---- busy channel (firmware level, deterministic clock) ----------------------------------------------------------------
def test_busy_channel_defers_without_spending_attempts_then_sends():
    from m17link_si import fw
    n = fw.Node(0xA1, reliable=True)
    n.set_busy(True)
    n.set_now(1000)
    n.send_text(0xB2, "busy")
    for t in range(1000, 9000, 100):
        n.set_now(t)
        n.poll()
    s = n.last_sent()
    assert n.pop_tx() is None and s["tries"] == 0 and s["defers"] >= 3 and n.counter("deferred") >= 3
    n.set_busy(False)
    for t in range(9000, 12000, 100):
        n.set_now(t)
        n.poll()
        p = n.pop_tx()
        if p:
            n.tx_result(p[3], True)
            break
    assert n.last_sent()["tries"] == 1 and n.last_sent()["state"] == "AWAITING"
    n.close()


def test_busy_forever_expires_never_transmits():
    from m17link_si import fw
    n = fw.Node(0xA1, reliable=True)
    n.set_busy(True)
    n.set_now(1000)
    n.send_text(0xB2, "never")
    for t in range(1000, 100_000, 500):
        n.set_now(t)
        n.poll()
    s = n.last_sent()
    assert n.pop_tx() is None and s["tries"] == 0 and s["state"] in ("EXPIRED", "FAILED") and s["defers"] <= 30
    n.close()


def test_broadcast_text_carries_no_receipt_request():
    """A broadcast is never acknowledged: the firmware does not even ask (plain packet or ACKREQ clear), so no ack storm."""
    from m17link import vdata
    from m17link_si import fw
    a = fw.Node(0xA1, reliable=True)
    a.set_now(1000)
    a.send_text(0xFFFFFFFFFFFF, "all")
    dst, typ, data, tok = a.pop_tx()
    a.tx_result(tok, True)
    if data[:1] == b"\xd1":
        assert not vdata.decode(data).flags & vdata.F_ACKREQ
    for t in range(1000, 20000, 500):
        a.set_now(t)
        a.poll()
    assert a.pop_tx() is None and a.counter("retries") == 0                       # no retry for a broadcast either
    a.close()


# ---- concurrency: GPS + voice + messaging ----------------------------------------------------------------------------------
async def test_concurrent_gps_voice_and_messaging_do_not_interfere(tmp_path, codec2, need_ffmpeg):
    """While a reliable exchange runs, a voice call arrives and GPS positions keep coming. Messaging still completes in
    one attempt, the voice call is RECEIVED, the positions are stored, and the half-duplex firmware radio (busy during the
    call) defers instead of colliding."""
    from m17link_vgw.radio.base import RxFrame
    import test_voice_chain as tv
    r = await rig_(tmp_path, glue_vd_ack=True, glue_rx_fields=True)
    from m17link_si.world import keep_positions
    keep_positions(r.gw)
    try:
        codec, n = tv.ptt_frames(1.5, 3200)
        heard, _ = tv.hear(tv.air(codec, 3200, "4X1ABC", "GW1TST"), tv.imp())
        r.fw.set_busy(True)                                                      # the DM32's channel is busy: a call is on air
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "during the call")
        m = r.gw.messages.create(FW_CALL, "gateway during call", origin="web")
        now = time.time()
        for i in range(5):
            await r.gw._dispatch(RxFrame("location", "4X1ABC", location={"lat": 31.9 + i * 1e-4, "lon": 35.0, "fix_valid": True,
                                                                         "fix_time": now, "protocol": "test"},
                                         rx_time=now + i, simulated=True, raw_id=f"gps{i}"))
        v = r.gw.voice.inbound(heard[0])
        await asyncio.sleep(0.6)
        assert r.fw.last_sent()["tries"] == 0 and r.fw.counter("deferred") >= 1    # deferred, no on-air copy yet
        r.fw.set_busy(False)
        assert await until(lambda: r.fw.last_sent()["state"] == "DELIVERED", 40)
        assert await until(lambda: gw_msg(r, m["id"])["state"] == "ACKNOWLEDGED", 40)
        assert v["state"] == "RECEIVED"
        assert r.gw.db.one("SELECT COUNT(*) AS c FROM positions")["c"] >= 1
        assert r.fw.last_sent()["tries"] == 1 and len(text_frames(r)) == 1
    finally:
        await r.stop()
