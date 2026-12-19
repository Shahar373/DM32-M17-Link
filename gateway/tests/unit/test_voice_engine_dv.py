# SPDX-License-Identifier: MIT
"""Session 4 voice engine (m17link_dv, PR #39) inside the gateway: offline fixtures and the simulator only.
SIMULATION / SYNTHETIC. No radio, no real Telegram, nothing on the air. Skipped when m17link_dv is not importable
(PR #39 not merged): run with PYTHONPATH=host/sdk/python:sdr:datavoice."""
from __future__ import annotations

import asyncio

import pytest
from vgw_fakes import wait_for

from m17link_vgw.audio import Codec, speech_like_pcm, tone_pcm, wav_bytes
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.core.messages import MessageError
from m17link_vgw.core.voice import TRANSITIONS
from m17link_vgw.radio.base import RxFrame

dv = pytest.importorskip("m17link_dv.bridge", reason="PR #39 (m17link_dv) is not on the path")
pytestmark = pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")


def wav(seconds, seed=1):
    return wav_bytes(speech_like_pcm(seconds, seed=seed))


@pytest.fixture
def gw(make_cfg):
    g = Gateway(make_cfg("dv", voice={"engine": "dv"}, simulation={"time_scale": 100.0}))
    g.backend.auto_traffic = False
    yield g
    if not g.running:
        g.db.close()


def test_engine_is_active_and_reported(gw):
    i = gw.voice.info()["engine"]
    assert i["requested"] == "dv" and i["active"] == "dv" and i["note"] == ""


def test_dv_requested_without_the_module_falls_back_visibly(make_cfg, monkeypatch):
    import builtins
    real = builtins.__import__

    def no_dv(name, *a, **k):
        if name.startswith("m17link_dv"):
            raise ImportError("not installed")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_dv)
    g = Gateway(make_cfg("dvx", voice={"engine": "dv"}))
    i = g.voice.info()["engine"]
    assert i["requested"] == "dv" and i["active"] == "builtin" and "not importable" in i["note"]
    g.db.close()


async def test_telegram_voice_to_dm32_live_audio_path(gw):
    """Telegram voice -> Gateway -> M17 voice payloads -> scheduler/TX gate -> (simulated) radio."""
    await gw.start()
    try:
        v = gw.voice.create("4X1ABC", wav(2.0), origin="telegram", author="tg:mock")
        assert v["state"] == "QUEUED" and v["has_audio"]
        assert v["evidence"]["engine"]["name"] == "dv" and v["evidence"]["engine"]["plan"]["frames"] > 0
        r = await wait_for(lambda: (gw.voice.get(v["id"]) or {}).get("state") == "TRANSMITTED" and gw.voice.get(v["id"]),
                           timeout=15, what="voice TRANSMITTED (simulator)")
        assert r["evidence"]["simulated"] is True
        tx = [t for t in gw.backend.tx_log if t["ref"] == v["id"]]
        assert len(tx) == 1 and tx[0]["kind"] == "voice"
        # the DM32 stores nothing: the only copies are the gateway's own files, listed in the API as such
        assert "PLAYED" not in " ".join(TRANSITIONS)
    finally:
        await gw.stop()


def test_dm32_live_ptt_to_telegram_voice_path(gw):
    """A received M17 voice stream (synthetic payloads) -> Gateway -> OGG/Opus for Telegram and the web UI."""
    pcm = speech_like_pcm(2.0, seed=7)
    plan = dv.to_radio(wav_bytes(pcm), 3200, 30)
    f = RxFrame("voice", "4X5DEF", "@ALL", voice_frames=b"".join(plan.payloads), voice_mode=3200, raw_id="dv:live:1",
                simulated=True)
    seen = []
    gw.voice.inbound_hooks.append(seen.append)
    v = gw.voice.inbound(f)
    assert v["state"] == "RECEIVED" and v["direction"] == "in" and v["duration_s"] == pytest.approx(2.0, abs=0.15)
    assert v["evidence"]["engine"]["stats"]["lost"] == 0
    data, ctype = gw.voice.audio(v["id"])
    assert ctype == "audio/ogg" and data[:4] == b"OggS"
    assert len(seen) == 1 and gw.voice.inbound(f) is None          # forwarded once; the same raw id is not stored twice


def test_key_click_is_not_a_message(gw):
    plan = dv.to_radio(wav_bytes(tone_pcm(0.5, 440)), 3200, 30)
    click = b"".join(plan.payloads[:3])                           # 120 ms
    assert gw.voice.inbound(RxFrame("voice", "4X5DEF", voice_frames=click, voice_mode=3200, raw_id="dv:click")) is None
    assert gw.db.scalar("SELECT COUNT(*) FROM voice") == 0


def test_rejections_map_to_api_errors(gw):
    with pytest.raises(MessageError) as e:
        gw.voice.create("4X1ABC", wav(31.0), origin="web")
    assert e.value.code in ("too_long", "undecodable")
    with pytest.raises(MessageError) as e:
        gw.voice.create("4X1ABC", b"\x00garbage" * 100, origin="web")
    assert e.value.code == "undecodable"
    assert gw.db.scalar("SELECT COUNT(*) FROM voice") == 0


async def test_full_chain_with_the_real_engine_telegram_to_radio_and_back(gw):
    """Telegram voice -> VoiceService -> m17link_dv.to_radio -> scheduler/TX gate -> the frames that went on the
    (simulated) air -> fed back as a received call -> m17link_dv.to_telegram -> OGG. Both directions use the real modules;
    the only simulated part is the radio. The call that comes back is about as long as the message and loses nothing."""
    await gw.start()
    try:
        frames = []
        orig = gw.backend.transmit

        async def spy(f):
            frames.append(f)
            return await orig(f)
        gw.backend.transmit = spy
        v = gw.voice.create("4X1ABC", wav(2.0, seed=3), origin="telegram", author="tg:mock")
        await wait_for(lambda: (gw.voice.get(v["id"]) or {}).get("state") == "TRANSMITTED", timeout=15, what="TRANSMITTED")
        tx = [f for f in frames if f.kind == "voice"]
        assert len(tx) == 1 and tx[0].voice_frames
        # the evidence of the plan is kept (IR-S4-1) and is not a claim of playback
        ev = gw.voice.get(v["id"])["evidence"]
        assert ev["engine"]["name"] == "dv" and ev["engine"]["plan"]["frames"] > 0 and "played" not in str(ev).lower()
        back = gw.voice.inbound(RxFrame("voice", "4X1ABC", "@ALL", voice_frames=tx[0].voice_frames,
                                        voice_mode=tx[0].voice_mode, raw_id="dv:loop:1", simulated=True))
        assert back["state"] == "RECEIVED" and back["duration_s"] == pytest.approx(2.0, abs=0.2)
        assert back["evidence"]["engine"]["stats"]["lost"] == 0
    finally:
        await gw.stop()


async def test_voice_waits_behind_the_tx_gate_and_the_limits_are_visible(make_cfg):
    """Voice is behind the same gate as everything else: with arming enforced and nobody armed it stays QUEUED, never on the air."""
    g = Gateway(make_cfg("dvg", voice={"engine": "dv"}, radio={"tx_enabled": True, "channel_clear_timeout_s": 0.2},
                         simulation={"time_scale": 100.0, "enforce_arming": True}))
    g.backend.auto_traffic = False
    await g.start()
    try:
        assert g.voice.info()["max_voice_tx_seconds"] == g.cfg.radio.max_voice_tx_seconds
        v = g.voice.create("4X1ABC", wav(1.5), origin="web")
        await asyncio.sleep(1.5)
        assert g.voice.get(v["id"])["state"] == "QUEUED" and not [t for t in g.backend.tx_log if t["kind"] == "voice"]
    finally:
        await g.stop()


def test_g6_an_absurd_stream_and_absurd_loss_counts_are_bounded(gw):
    """G-6 (SYNTHETIC): a stream far longer than any call is clamped (duration, file size, memory), the record says so,
    and an implausible loss count from the receiver is refused instead of being shown or summed."""
    pcm = speech_like_pcm(2.0, seed=9)
    plan = dv.to_radio(wav_bytes(pcm), 3200, 30)
    one = b"".join(plan.payloads)
    huge = one * 100                                                  # ~200 s
    rx = {"frames_span": 10**9, "frames_missing": 10**9, "frames_ok": 1, "tail_unknown": True}
    v = gw.voice.inbound(RxFrame("voice", "4X5DEF", "@ALL", voice_frames=huge, voice_mode=3200, raw_id="g6:huge", simulated=True, voice_rx=rx))
    st = v["evidence"]["engine"]["stats"]
    assert v["duration_s"] <= gw.voice.RX_MAX_S + 1 and st["span_clamped"] > 0
    assert st["rx_valid"] is False and st["loss"]["measured"] is None and st["loss"]["tail_unknown"] is True
    assert st["lost"] < 10_000 and gw.voice.counters["rx_clamped"] == 1


def test_g6_legitimate_long_ptt_is_kept_whole_and_a_longer_one_is_clamped_without_inserting_silence(gw):
    """Round 11: about a minute is a normal long PTT (kept, nothing added); beyond 125 s the tail is cut and counted, the audio is never
    longer than the frames delivered (no silence is generated), and the API record carries one consistent loss summary."""
    one = b"".join(dv.to_radio(wav_bytes(speech_like_pcm(2.0, seed=3)), 3200, 30).payloads)           # ~2 s
    keep = gw.voice.inbound(RxFrame("voice", "4X5DEF", "@ALL", voice_frames=one * 50, voice_mode=3200, raw_id="g6:100s", simulated=True,
                                    voice_rx={"frames_span": 50 * (len(one) // 16), "frames_ok": 50 * (len(one) // 16), "frames_missing": 0,
                                              "tail_unknown": False, "eos_seen": True}))
    assert keep["frames"] == 50 * len(one) // 8 and 30 < keep["duration_s"] <= gw.voice.RX_MAX_S                   # a long PTT: whole, nothing added
    assert keep["evidence"]["engine"]["stats"].get("span_clamped") is None
    assert keep["loss"]["measured_frames"] == 0 and keep["loss"]["tail_unknown"] is False and keep["loss"]["metadata_valid"] is True
    cut = gw.voice.inbound(RxFrame("voice", "4X5DEF", "@ALL", voice_frames=one * 110, voice_mode=3200, raw_id="g6:140s", simulated=True,
                                   voice_rx={"frames_missing": 4, "tail_unknown": False}))
    assert cut["duration_s"] <= gw.voice.RX_MAX_S + 1 and cut["loss"]["clamped_frames"] > 0
    assert cut["loss"]["tail_unknown"] is True              # a cut stream never claims to have a known end
    assert cut["frames"] * 8 <= gw.voice.RX_MAX_S / gw.voice.FRAME_S * 16


def test_g6_the_voice_record_names_measured_inferred_lead_and_tail_consistently(gw):
    one = b"".join(dv.to_radio(wav_bytes(speech_like_pcm(2.0, seed=4)), 3200, 30).payloads)
    n = len(one) // 16                                              # 40 ms stream frames (3200: 16 codec bytes)
    v = gw.voice.inbound(RxFrame("voice", "4X5DEF", "@ALL", voice_frames=one, voice_mode=3200, raw_id="g6:loss", simulated=True,
                                 voice_rx={"frames_span": n, "frames_ok": n - 3, "frames_missing": 3, "frames_untrusted": 0,
                                           "frames_lead_missing": 5, "frames_lost_min": 8, "tail_unknown": True}))
    L = v["loss"]
    assert L["measured_frames"] == 3 and L["lead_missing_frames"] == 5 and L["tail_unknown"] is True and L["metadata_valid"] is True
    assert L["inferred_frames"] == v["evidence"]["engine"]["stats"]["engine_lost"]
    plain = gw.voice.inbound(RxFrame("voice", "4X5DEF", "@ALL", voice_frames=one, voice_mode=3200, raw_id="g6:none", simulated=True))
    assert plain["loss"] is None                              # no receiver metadata: nothing is claimed
