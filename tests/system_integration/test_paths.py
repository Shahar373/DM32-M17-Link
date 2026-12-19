"""ROUND 3: two independent end-to-end matrices for the single-handheld deployment (ONE field handheld, ONE vehicle Gateway).

PATH A  Telegram fixture -> Gateway -> SDR modem -> synthetic IQ -> firmware host implementation   (and back)
PATH B  Telegram fixture -> Gateway -> DM32 KISS adapter -> firmware KISS port (host build) -> field handheld   (and back)

Every hop is labelled in the matrix row: REAL (production code of the composite tree), FW-HOST (real firmware C compiled for
the host), SIM (simulator/scripted), DOUBLE (reference double), UNAVAILABLE (interface that does not exist in the tree).
Nothing is HARDWARE. Telegram = the Gateway's real TelegramService on its in-memory MockTransport (no network, no token)."""
import asyncio

import numpy as np
import pytest

from m17link_si import world
from m17link_si.pathb_helpers import CHAT, USER, bring_up, field_send, gw_state, until
from m17link_si.world import FW_CALL, GW_CALL, addr

HE_OUT = "שלום מהרכב, מגיע בעוד עשר דקות"
HE_IN = "קיבלתי, אני בנקודה שלוש"

REAL, FWH, SIM, DOUBLE, NA = "REAL", "FW-HOST", "SIM", "DOUBLE", "UNAVAILABLE"
A_TEXT = [("Telegram fixture (origin=telegram message)", SIM), ("Gateway MessageService + reliability engine", REAL),
          ("Gateway TX adapter + SDR modulator", REAL), ("synthetic IQ + channel (25 dB)", SIM),
          ("SDR modem receiver", REAL), ("firmware messenger (host build)", FWH)]
B_TEXT = [("Telegram service on MockTransport", REAL), ("Gateway MessageService", REAL), ("Dm32SerialBackend (KISS adapter)", REAL),
          ("SDK KISS framing", REAL), ("firmware KISS host port", FWH), ("air between vehicle radio and handheld", SIM),
          ("field handheld messenger (host build)", FWH)]


async def rig_a(tmp, **kw):
    r = world.ReliableRig(tmp, **kw)
    await r.start()
    return r


# =====================================================================================================================
# PATH A
# =====================================================================================================================
async def test_a_forward_hebrew_text_telegram_to_handheld(tmp_path, need_fw, matrix):
    r = await rig_a(tmp_path)
    try:
        m = r.gw.messages.create(FW_CALL, HE_OUT, origin="telegram")
        assert await until(lambda: r.gw.messages.get(m["id"])["state"] == "ACKNOWLEDGED", 40, 0.1)
        assert [t for t, _ in r.fw.inbox()] == [HE_OUT]                           # exact bytes, once
        assert r.gw.messages.get(m["id"])["evidence"]["ack_after_transmissions"] == 1 and r.glued_rx == 0
        matrix("A", "Telegram -> handheld", "Hebrew text, reliable", "PASS (SIMULATION)", A_TEXT)
    finally:
        await r.stop()


async def test_a_reverse_hebrew_text_handheld_to_telegram_side(tmp_path, need_fw, matrix):
    r = await rig_a(tmp_path)
    try:
        r.fw.set_now(r.vnow())
        r.fw.send_text(r.gw_addr, HE_IN)
        assert await until(lambda: r.fw.last_sent()["state"] == "DELIVERED", 40, 0.1)
        assert [m["text"] for m in r.gw.messages.list(direction="in")] == [HE_IN]
        assert r.fw.last_sent()["tries"] == 1 and r.glued_rx == 0
        matrix("A", "handheld -> Gateway", "Hebrew text, receipt requested", "PASS (SIMULATION)",
               [(h, l) for h, l in reversed(A_TEXT[:0])] + [("firmware messenger (host build)", FWH), ("SDR modulator-equivalent: Air.packet (Gateway modulator)", REAL),
                                                            ("synthetic IQ + channel", SIM), ("SDR modem receiver", REAL),
                                                            ("Gateway Reliable/AckResponder + MessageService", REAL)])
    finally:
        await r.stop()


def test_a_forward_voice_telegram_ogg_to_iq_and_back(tmp_path, matrix, codec2, need_ffmpeg):
    """Telegram OGG -> Gateway VoiceService -> IQ -> receiver, and the simulated PTT -> IQ -> Gateway -> OGG. The firmware has
    NO voice host build (codec and PTT are firmware-internal and run on the radio): the handheld end is a DOUBLE."""
    from test_voice_chain import air, hear, imp, ptt_frames, stored, wav
    from m17link_vgw.config import load
    from m17link_vgw.core.gateway import Gateway
    cfg = load(None, {"gateway": {"data_dir": str(tmp_path), "callsign": "GW1TST", "latitude": 31.9, "longitude": 35.0},
                      "radio": {"min_tx_gap_s": 0.1}, "simulation": {"time_scale": 100.0}, "telegram": {"enabled": False},
                      "voice": {"engine": "dv", "codec_mode": 3200}})
    g = Gateway(cfg)
    g.backend.auto_traffic = False
    v = g.voice.create("4X1ABC", wav(2.0), origin="telegram")
    fr = stored(g, v)
    heard, _ = hear(air(fr, 3200), imp(cfo_hz=2000.0))
    assert len(heard) == 1 and heard[0].voice_frames == fr                       # identical codec frames on the far side
    codec, n = ptt_frames(2.0, 3200)
    heard2, _ = hear(air(codec, 3200, "4X1ABC", "GW1TST"), imp())
    r = g.voice.inbound(heard2[0])
    assert r["state"] == "RECEIVED" and g.voice.audio(r["id"])[0][:4] == b"OggS"
    hops = [("Telegram OGG bytes", SIM), ("Gateway VoiceService + dv engine + Codec 2", REAL), ("Gateway modulator + SDR modem", REAL),
            ("synthetic IQ + channel", SIM), ("SDR modem receiver", REAL), ("firmware voice path on the handheld", NA),
            ("simulated DM32 PTT (datavoice StreamEncoder)", DOUBLE)]
    matrix("A", "Telegram -> handheld", "voice 3200", "PASS (SYNTHETIC); handheld end is a double", hops)
    matrix("A", "handheld -> Telegram", "voice 3200 (PTT)", "PASS (SYNTHETIC); handheld end is a double", hops)


# =====================================================================================================================
# PATH B
# =====================================================================================================================
async def test_b_forward_hebrew_text_telegram_service_to_handheld(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path, telegram=True)
    try:
        r.tg.user_says(USER, HE_OUT, chat_id=CHAT, name="Dana")
        assert await until(lambda: any(m["state"] == "ACKNOWLEDGED" for m in r.gw.messages.list(direction="out")), 30, 0.1)
        assert [t for t, _ in r.field.inbox()] == [HE_OUT]
        sent = [s.get("text", "") for s in r.tg.sent if s["chat_id"] == CHAT]
        assert any("acknowledged" in x for x in sent)                              # the Telegram user is told it was acknowledged
        assert len([1 for _, t, d in r.air_out if t == 0 and d[:1] == b"\xd1"]) >= 1
        assert op.confirms >= 1                                                    # the operator's keypad confirmation was needed
        matrix("B", "Telegram -> handheld", "Hebrew text", "PASS (SIMULATION)", B_TEXT)
    finally:
        op.stop()
        await r.stop()


async def test_b_reverse_hebrew_text_handheld_to_telegram(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path, telegram=True)
    try:
        tok = field_send(r, HE_IN)
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 20, 0.1)
        assert await until(lambda: any(HE_IN in s.get("text", "") for s in r.tg.sent if s["chat_id"] == CHAT), 10, 0.1)
        assert [m["text"] for m in r.gw.messages.list(direction="in")] == [HE_IN]  # once
        assert len([s for s in r.tg.sent if HE_IN in s.get("text", "")]) == 1      # forwarded to Telegram once
        assert r.field.counter("retries") == 0
        matrix("B", "handheld -> Telegram", "Hebrew text, receipt acknowledged by the vehicle radio's messenger", "PASS (SIMULATION)",
               list(reversed(B_TEXT)) + [("vehicle radio messenger (acks, host build)", FWH)])
    finally:
        op.stop()
        await r.stop()


async def test_b_voice_is_an_unavailable_interface_and_nothing_is_aired(tmp_path, need_fw, matrix, codec2, need_ffmpeg):
    """The DM32 KISS adapter carries no voice (rx_voice = tx_voice = False). A Telegram voice note for the handheld must end
    FAILED, never be aired and never be reported as delivered."""
    from m17link_vgw.audio import speech_like_pcm, wav_bytes
    r, op = await bring_up(tmp_path)
    try:
        caps = r.be.capabilities()
        assert caps.tx_voice is False and caps.rx_voice is False and caps.rx_location is False
        before = len(r.air_out)
        v = r.gw.voice.create(FW_CALL, wav_bytes(speech_like_pcm(1.0, seed=1)), origin="telegram")
        assert await until(lambda: r.gw.voice.get(v["id"])["state"] in ("FAILED", "CANCELLED"), 15, 0.1)
        assert r.gw.voice.get(v["id"])["state"] == "FAILED" and len(r.air_out) == before
        hops = [("Telegram OGG", SIM), ("Gateway VoiceService", REAL), ("Dm32SerialBackend", REAL), ("voice over the KISS cable", NA)]
        matrix("B", "Telegram -> handheld", "voice", "UNAVAILABLE INTERFACE (honest FAILED, nothing aired)", hops)
        matrix("B", "handheld -> Telegram", "voice", "UNAVAILABLE INTERFACE (rx_voice False)", list(reversed(hops)))
        matrix("B", "handheld -> Gateway", "GPS position", "UNAVAILABLE INTERFACE (Dm32 rx_location False)", list(reversed(hops)))
    finally:
        op.stop()
        await r.stop()


async def test_b_without_operator_confirmation_nothing_is_aired(tmp_path, need_fw, matrix):
    r, op = await bring_up(tmp_path, operator=False)
    try:
        m = r.gw.messages.create(FW_CALL, "must wait", origin="web")
        await asyncio.sleep(3.0)
        assert gw_state(r, m["id"]) in ("QUEUED", "TRANSMITTING") and r.air_out == [] and r.field.inbox() == []
        assert r.port.confirm_pending()                                           # the radio is asking the operator
        r.port.operator_confirm(True)
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 20, 0.1)
        matrix("B", "Gateway -> handheld", "safety: no TX before the keypad confirmation", "PASS (SIMULATION)", B_TEXT)
    finally:
        op.stop()
        await r.stop()


async def test_b_lost_air_packet_is_repeated_by_the_gateway_q1_gateway_half(tmp_path, need_fw, matrix):
    """Q1 Gateway half / G-5, CLOSED by Gateway a915a5b in the supported reliable configuration (a strict xfail until round 4)."""
    from m17link_si.pathb_helpers import REL
    r, op = await bring_up(tmp_path, messaging=REL)
    try:
        assert await until(lambda: r.be.capabilities().reliable_owner == "gateway", 20, 0.1)
        r.drop_air.append("to_field")
        m = r.gw.messages.create(FW_CALL, "lost once", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 30, 0.1)
        assert [t for t, _ in r.field.inbox()] == ["lost once"]
        assert len([1 for _, t, d in r.air_out if t == 0 and d[:1] == b"\xd1" and d[1] != 6]) == 2      # the original and ONE repeat
        matrix("B", "Gateway -> handheld", "lost air packet, supported reliable config: repeated by the Gateway (same id), ACKNOWLEDGED, presented once", "PASS (SIMULATION)", B_TEXT)
    finally:
        op.stop()
        await r.stop()


async def test_b_q1_state_today_one_attempt_no_repeat_honest_state(tmp_path, need_fw, matrix):
    """What a DEFAULT-configured Gateway (messaging.reliable.enabled = false, the shipped default) does with a lost packet: one transmission,
    no repeat by anyone, the message stays TRANSMITTED (never 'delivered'), the handheld shows nothing. The supported reliable
    configuration repeats (test above, G-5 closed by Gateway a915a5b)."""
    r, op = await bring_up(tmp_path)
    try:
        assert r.be.capabilities().reliable_owner == "none" and r.port.caps() & (1 << 12)    # firmware half answered, Gateway half open
        assert r.port.host_role() == 0                                                         # the Gateway declares no gateway role
        r.drop_air.append("to_field")
        m = r.gw.messages.create(FW_CALL, "lost once", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "TRANSMITTED", 15, 0.1)
        await asyncio.sleep(3.0)
        assert gw_state(r, m["id"]) == "TRANSMITTED" and r.field.inbox() == []
        assert len([1 for _, t, d in r.air_out if t == 0 and d[:1] == b"\xd1"]) == 1
        matrix("B", "Gateway -> handheld", "lost air packet (Q1 gateway half open, G-5)", "KNOWN GAP: one attempt, honest TRANSMITTED", B_TEXT)
    finally:
        op.stop()
        await r.stop()
