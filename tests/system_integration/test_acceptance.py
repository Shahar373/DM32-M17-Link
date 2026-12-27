"""ROUND 3 one-to-one acceptance scenarios: ONE field handheld, ONE vehicle Gateway. SIMULATION / HOST / SYNTHETIC only.
Evidence labels per row are in the `matrix` fixture. Nothing here touches a radio, an SDR, a network or Telegram's servers.
(PATH B = real Gateway + real Dm32 KISS adapter + real firmware KISS port/messenger host builds; PATH A = real Gateway + SDR modem +
synthetic IQ + firmware messenger host build.)"""
import asyncio
import time

import pytest

from m17link_si import world
from m17link_si.pathb_helpers import CHAT, USER, bring_up, field_send, gw_state, until
from m17link_si.world import FW_CALL, GW_CALL, addr

B = [("Gateway", "REAL"), ("Dm32SerialBackend", "REAL"), ("KISS port", "FW-HOST"), ("air", "SIM"), ("handheld messenger", "FW-HOST")]


def vd_texts(r):
    return [1 for _, t, d in r.air_out if t == 0 and d[:1] == b"\xd1" and len(d) > 8 and d[2] != 6]


def fw_state(r, tok):
    return [x for x in r.field.sent() if x["local"] == tok][0]["state"]


async def test_exactly_once_over_a_burst_both_directions(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path, telegram=True)
    try:
        toks = []
        for i in range(6):
            r.tg.user_says(USER, f"שלום {i} מהטלגרם", chat_id=CHAT)
            toks.append(field_send(r, f"שדה {i}"))
            await asyncio.sleep(0.8)
        assert await until(lambda: sum(1 for m in r.gw.messages.list(direction="out") if m["state"] == "ACKNOWLEDGED") == 6, 90, 0.2)
        assert await until(lambda: all(fw_state(r, t) == "DELIVERED" for t in toks), 60, 0.2)
        inbox = [t for t, _ in r.field.inbox()]
        assert sorted(inbox) == sorted(f"שלום {i} מהטלגרם" for i in range(6)) and len(set(inbox)) == 6
        ins = [m["text"] for m in r.gw.messages.list(direction="in")]
        assert sorted(ins) == sorted(f"שדה {i}" for i in range(6))
        tg_fwd = [s["text"] for s in r.tg.sent if s["chat_id"] == CHAT and "שדה" in s.get("text", "")]
        assert len(tg_fwd) == 6                                                        # each field text reached Telegram exactly once
        matrix("ACCEPT", "both", "6+6 Hebrew texts: reliable delivery, exactly-once presentation", "PASS (SIMULATION)", B)
    finally:
        op.stop()
        await r.stop()


async def test_lost_ack_repeated_packet_is_shown_once_and_reacked(tmp_path, need_fw, matrix):
    """handheld -> Gateway; the vehicle radio's acknowledgement is lost on the air. The handheld repeats (firmware owns that
    retry); the Gateway shows the text ONCE; the repeat is acknowledged again; the handheld ends DELIVERED."""
    r, op = await bring_up(tmp_path, telegram=True)
    try:
        r.drop_air.append("to_field")                                                  # the first thing aired towards the handheld: the ack
        tok = field_send(r, "אישור אבד")
        assert await until(lambda: fw_state(r, tok) == "DELIVERED", 40, 0.2)
        assert [m["text"] for m in r.gw.messages.list(direction="in")] == ["אישור אבד"]
        assert len([s for s in r.tg.sent if "אישור אבד" in s.get("text", "")]) == 1
        assert r.field.counter("retries") >= 1 and r.vehicle.counter("dup_reacked") >= 1
        matrix("ACCEPT", "handheld -> Gateway", "lost ACK + repeated packet", "PASS (SIMULATION)", B)
    finally:
        op.stop()
        await r.stop()


async def test_late_ack_after_gateway_restart_is_never_a_second_presentation(tmp_path, need_fw, matrix):
    """Gateway -> handheld with the handheld's ack held back until after a Gateway restart (real-time firmware clock). The restart
    must not repeat the message and the late ack must not create a second presentation or a wrong 'failed'."""
    r, op = await bring_up(tmp_path, K=1.0)
    try:
        r.hold_field_tx = True                                                         # the handheld's ack stays in the handheld
        m = r.gw.messages.create(FW_CALL, "אישור מאוחר", origin="web")
        assert await until(lambda: len(vd_texts(r)) == 1 and r.field.inbox() != [], 20, 0.1)
        # The handheld has the text some ms before the Gateway knows that its own transmission ended. A restart inside that gap is another
        # case, DELIVERY_UNKNOWN by contract (gateway/tests: TRANSMITTING at a restart); this one starts from TRANSMITTED.
        assert await until(lambda: r.gw.messages.get(m["id"])["state"] == "TRANSMITTED", 20, 0.01)
        await r.restart_gateway()
        r.gw.arm_tx("operator re-armed after restart")
        r.hold_field_tx = False                                                        # the late ack is released now
        await asyncio.sleep(6.0)
        final = r.gw.messages.get(m["id"])
        assert [t for t, _ in r.field.inbox()] == ["אישור מאוחר"] and len(vd_texts(r)) == 1      # shown once, never repeated
        assert final["state"] in ("ACKNOWLEDGED", "TRANSMITTED") and final["state"] != "FAILED"
        matrix("ACCEPT", "Gateway -> handheld", "late ACK after Gateway restart", f"PASS (SIMULATION): final state {final['state']} "
               f"{final['evidence'].get('delivery', '')} (PATH B: the late receipt is not applied while reliable_owner is 'none', G-5; "
               "PATH A applies it: test_traffic::test_gateway_restart_with_a_delivery_pending)", B)
    finally:
        op.stop()
        await r.stop()


async def test_gps_updates_while_messages_are_pending(tmp_path, need_fw, matrix):
    """The Dm32 KISS path has no location interface (rx_location False): positions are injected as decoded frames (SIM). The point:
    positions stored and messages delivered in the same time window, neither starves the other."""
    from m17link_vgw.radio.base import RxFrame
    r, op = await bring_up(tmp_path)
    from m17link_si.world import keep_positions
    keep_positions(r.gw)
    try:
        mids = [r.gw.messages.create(FW_CALL, f"gps pending {i}", origin="web")["id"] for i in range(4)]
        for i in range(20):
            await r.gw._dispatch(RxFrame("location", FW_CALL, location={"lat": 31.9 + i * 1e-4, "lon": 35.0, "fix_valid": True,
                                                                         "fix_time": time.time(), "protocol": "test"},
                                         rx_time=time.time(), simulated=True, raw_id=f"gps{i}"))
            await asyncio.sleep(0.2)
        assert await until(lambda: all(gw_state(r, m) == "ACKNOWLEDGED" for m in mids), 60, 0.2)
        assert r.gw.db.one("SELECT COUNT(*) AS n FROM positions WHERE station_id=?", (FW_CALL,))["n"] == 20
        matrix("ACCEPT", "handheld -> Gateway", "GPS updates while 4 messages are pending", "PASS (SIMULATION; positions injected, no KISS location interface)",
               [("Gateway location pipeline", "REAL"), ("location over the DM32 cable", "UNAVAILABLE")] + B)
    finally:
        op.stop()
        await r.stop()


async def test_telegram_outage_and_recovery_forwards_once_in_order(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path, telegram=True)
    try:
        r.tg.online = False                                                            # Telegram unreachable (the Gateway's mock transport)
        toks = [field_send(r, f"בזמן הנתק {i}") for i in range(3)]
        assert await until(lambda: all(fw_state(r, t) == "DELIVERED" for t in toks), 40, 0.2)   # the radio side does not depend on Telegram
        await asyncio.sleep(2.0)
        assert not [s for s in r.tg.sent if "בזמן הנתק" in s.get("text", "")]
        assert len([m for m in r.gw.messages.list(direction="in")]) == 3
        r.tg.online = True                                                             # Telegram is back
        assert await until(lambda: len([s for s in r.tg.sent if "בזמן הנתק" in s.get("text", "")]) == 3, 90, 0.5)
        texts = [s["text"] for s in r.tg.sent if "בזמן הנתק" in s.get("text", "")]
        assert len(set(texts)) == 3
        matrix("ACCEPT", "handheld -> Telegram", "Telegram outage and recovery", "PASS (SIMULATION)", [("Telegram service on MockTransport", "REAL")] + B)
    finally:
        op.stop()
        await r.stop()


async def test_gateway_restart_with_pending_message_never_repeats_and_is_honest(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path)
    try:
        r.drop_air.append("to_field")                                                  # lost on the air: stays pending
        m = r.gw.messages.create(FW_CALL, "בהמתנה", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "TRANSMITTED", 15, 0.1)
        n = len(vd_texts(r))
        await r.restart_gateway()
        r.gw.arm_tx("re-armed")
        await asyncio.sleep(6.0)
        st = r.gw.messages.get(m["id"])
        assert st["state"] in ("TRANSMITTED", "DELIVERY_UNKNOWN") and len(vd_texts(r)) == n and r.field.inbox() == []
        matrix("ACCEPT", "Gateway -> handheld", "Gateway restart with an unacknowledged message", f"PASS: {st['state']} {st['evidence'].get('delivery', '')}", B)
    finally:
        op.stop()
        await r.stop()


async def test_radio_disconnect_and_reconnect_queue_survives(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path)
    try:
        r.cable = False
        assert await until(lambda: r.be.state != "connected", 10)
        m = r.gw.messages.create(FW_CALL, "בזמן ניתוק הכבל", origin="web")
        await asyncio.sleep(3.0)
        assert gw_state(r, m["id"]) in ("QUEUED", "TRANSMITTING") and vd_texts(r) == []
        r.cable = True
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 40, 0.2)
        assert [t for t, _ in r.field.inbox()] == ["בזמן ניתוק הכבל"]
        matrix("ACCEPT", "Gateway -> handheld", "radio disconnect and reconnect", "PASS (SIMULATION)", B)
    finally:
        op.stop()
        await r.stop()


async def test_legacy_handheld_without_reliable_messaging(tmp_path, need_fw, matrix):
    """A handheld (and vehicle radio) on the legacy messenger: no VD receipts. Texts still arrive once; the Gateway never claims
    delivery it cannot observe."""
    r, op = await bring_up(tmp_path, field_reliable=False)
    try:
        m = r.gw.messages.create(FW_CALL, "legacy hello", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) in ("TRANSMITTED", "ACKNOWLEDGED"), 20, 0.1)
        await asyncio.sleep(4.0)
        assert [t for t, _ in r.field.inbox()] == ["legacy hello"]
        assert gw_state(r, m["id"]) in ("TRANSMITTED", "ACKNOWLEDGED") and len(vd_texts(r)) == 1
        matrix("ACCEPT", "Gateway -> handheld", "legacy handheld (no reliable messenger)", f"PASS: {gw_state(r, m['id'])}", B)
    finally:
        op.stop()
        await r.stop()


async def test_concurrent_voice_gps_and_text_one_to_one(tmp_path, need_fw, matrix, codec2, need_ffmpeg):
    """PATH A: while a text round trip runs, a voice call (Telegram OGG -> IQ -> receiver) is processed in a worker thread and GPS
    positions are stored. Text delivered once, voice frames identical, positions stored."""
    from m17link_vgw.radio.base import RxFrame
    from test_voice_chain import air, hear, imp, stored, wav
    from m17link_vgw.config import load
    from m17link_vgw.core.gateway import Gateway
    cfg = load(None, {"gateway": {"data_dir": str(tmp_path / "v"), "callsign": "GW1TST", "latitude": 31.9, "longitude": 35.0},
                      "radio": {"min_tx_gap_s": 0.1}, "simulation": {"time_scale": 100.0}, "telegram": {"enabled": False},
                      "voice": {"engine": "dv", "codec_mode": 3200}})
    vg = Gateway(cfg)
    vg.backend.auto_traffic = False
    fr = stored(vg, vg.voice.create("4X1ABC", wav(2.0), origin="telegram"))

    def voice_job():
        heard, _ = hear(air(fr, 3200), imp(cfo_hz=1500.0))
        return heard[0].voice_frames if heard else None
    r = world.ReliableRig(tmp_path / "t")
    await r.start()
    world.keep_positions(r.gw)
    try:
        vt = asyncio.create_task(asyncio.to_thread(voice_job))
        m = r.gw.messages.create(FW_CALL, "text during voice", origin="telegram")
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, "טקסט מהשטח בזמן קול")
        for i in range(10):
            await r.gw._dispatch(RxFrame("location", FW_CALL, location={"lat": 31.9, "lon": 35.0 + i * 1e-4, "fix_valid": True,
                                                                         "fix_time": time.time(), "protocol": "test"},
                                         rx_time=time.time(), simulated=True, raw_id=f"g{i}"))
            await asyncio.sleep(0.2)
        assert await until(lambda: r.gw.messages.get(m["id"])["state"] == "ACKNOWLEDGED" and r.fw.last_sent()["state"] == "DELIVERED", 60, 0.2)
        assert await vt == fr
        assert [t for t, _ in r.fw.inbox()] == ["text during voice"]
        assert [x["text"] for x in r.gw.messages.list(direction="in")] == ["טקסט מהשטח בזמן קול"]
        assert r.gw.db.one("SELECT COUNT(*) AS n FROM positions WHERE station_id=?", (FW_CALL,))["n"] == 10
        matrix("ACCEPT", "both", "concurrent voice + GPS + text", "PASS (SYNTHETIC/SIMULATION)",
               [("Gateway", "REAL"), ("SDR modem", "REAL"), ("IQ+channel", "SIM"), ("firmware messenger", "FW-HOST"), ("handheld voice path", "UNAVAILABLE")])
    finally:
        await r.stop()
        vg.db.close()
