# SPDX-License-Identifier: MIT
"""Session 4 voice engine (m17link_dv, PR #39) inside the gateway: offline fixtures and the simulator only.
SIMULATION / SYNTHETIC. No radio, no real Telegram, nothing on the air. Skipped when m17link_dv is not importable
(PR #39 not merged): run with PYTHONPATH=host/sdk/python:sdr:datavoice."""
from __future__ import annotations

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
