# SPDX-License-Identifier: MIT
"""Voice messages: audio conversion (m17link_vgw.audio: ffmpeg OGG/Opus, Codec 2) and the voice service
(m17link_vgw.core.voice).

Covers: OGG/Opus round trip of synthetic speech; the duration limit (31 s refused at max 30 s); too short; garbage
input (bad_audio); normalisation (DC removal, gain cap); waveform peaks; an inbound Codec 2 stream stored with its
duration and an OGG copy; an outbound voice message queued -> TRANSMITTED on the simulator; recover() holds queued
voice and marks transmitting voice DELIVERY_UNKNOWN; cancel / retry. Needs ffmpeg (libopus) and libcodec2.
"""
from __future__ import annotations

import asyncio
import os

import numpy as np
import pytest
from vgw_fakes import FakeRadio, wait_for

from m17link_vgw.audio import AudioError, Codec, Converter, normalize, peaks, speech_like_pcm, tone_pcm, wav_bytes
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.core.messages import MessageError
from m17link_vgw.radio.base import RxFrame

conv = Converter("ffmpeg")
pytestmark = pytest.mark.skipif(not conv.available or not Codec().available, reason="needs ffmpeg and libcodec2")


def ogg_of(seconds: float, seed: int = 1) -> bytes:
    return conv.to_ogg_opus(speech_like_pcm(seconds, seed=seed))


def test_ogg_opus_roundtrip():
    pcm = speech_like_pcm(2.0, seed=3)
    ogg = conv.to_ogg_opus(pcm)
    assert ogg[:4] == b"OggS" and b"OpusHead" in ogg[:200]
    back = conv.to_pcm(ogg, 30)
    assert back.dtype == np.int16
    assert abs(len(back) - len(pcm)) <= 0.08 * 8000                # Opus framing / pre-skip
    assert np.abs(back).max() > 1000                              # not silence
    # correlation of the envelopes: the same audio came back
    n = min(len(back), len(pcm))
    a = np.convolve(np.abs(pcm[:n].astype(float)), np.ones(400) / 400, "valid")[::200]
    b = np.convolve(np.abs(back[:n].astype(float)), np.ones(400) / 400, "valid")[::200]
    k = min(len(a), len(b))
    assert np.corrcoef(a[:k], b[:k])[0, 1] > 0.6


def test_wav_input_without_ffmpeg_path():
    pcm = tone_pcm(1.0)
    assert np.array_equal(conv.to_pcm(wav_bytes(pcm), 30), pcm)


def test_duration_limit():
    ogg31 = ogg_of(31.0)
    with pytest.raises(AudioError, match="longer than 30"):
        conv.to_pcm(ogg31, 30)
    assert len(conv.to_pcm(ogg_of(29.0), 30)) <= 30.25 * 8000
    with pytest.raises(AudioError):
        conv.to_pcm(wav_bytes(tone_pcm(31.0)), 30)


def test_garbage_refused():
    with pytest.raises(AudioError):
        conv.to_pcm(b"definitely not audio" * 50, 30)
    with pytest.raises(AudioError):
        conv.to_pcm(b"OggS" + os.urandom(500), 30)


def test_normalize_gain_cap_and_dc():
    quiet = (np.sin(np.arange(8000) / 5) * 100 + 500).astype(np.int16)      # DC offset 500, peak 100
    q = normalize(quiet, max_gain_db=20.0)
    assert abs(float(np.mean(q))) < 5                                        # DC removed
    assert np.abs(q).max() <= 1001                                           # at most +20 dB (x10)
    loud = (np.sin(np.arange(8000) / 5) * 8000).astype(np.int16)
    n = normalize(loud, peak_dbfs=-1.0)
    assert np.abs(n).max() == pytest.approx(32767 * 10 ** (-1 / 20), rel=0.01)
    assert len(normalize(np.array([], np.int16))) == 0


def test_peaks():
    p = peaks(speech_like_pcm(2.0))
    assert len(p) == 64
    assert all(0.0 <= v <= 1.0 for v in p) and max(p) > 0.05
    assert len(peaks(np.zeros(10, np.int16))) == 64
    assert peaks(np.array([], np.int16)) == []


# ---- the voice service ------------------------------------------------------------------------------------------------
@pytest.fixture
def gw(make_cfg):
    g = Gateway(make_cfg(simulation={"time_scale": 100.0}))
    g.backend.auto_traffic = False
    yield g
    if not g.running:
        g.db.close()


def test_create_validations(gw):
    v = gw.voice
    with pytest.raises(MessageError) as e1:
        v.create("4X1ABC", ogg_of(31.0), origin="web")
    assert e1.value.code == "bad_audio" and "longer than 30" in e1.value.detail
    with pytest.raises(MessageError) as e2:
        v.create("4X1ABC", ogg_of(0.1), origin="web")
    assert e2.value.code == "too_short"
    with pytest.raises(MessageError) as e3:
        v.create("4X1ABC", b"\x00garbage" * 100, origin="web")
    assert e3.value.code == "bad_audio"
    with pytest.raises(MessageError) as e4:
        v.create("bad call", ogg_of(1.0), origin="web")
    assert e4.value.code == "bad_callsign"
    with pytest.raises(MessageError) as e5:
        v.create("4X1ABC", b"", origin="web")
    assert e5.value.code == "empty"
    with pytest.raises(MessageError) as e6:
        v.create("4X1ABC", b"x" * (gw.cfg.voice.max_upload_bytes + 1), origin="web")
    assert e6.value.code == "too_large"
    assert gw.db.scalar("SELECT COUNT(*) FROM voice") == 0


def test_inbound_voice_stored_with_duration_and_ogg(gw):
    c = Codec()
    frames = c.encode(speech_like_pcm(2.0, seed=5), 3200)
    f = RxFrame("voice", "4X5DEF", "@ALL", voice_frames=frames, voice_mode=3200, raw_id="voice:test:1", simulated=True)
    seen = []
    gw.voice.inbound_hooks.append(seen.append)
    v = gw.voice.inbound(f)
    assert v["state"] == "RECEIVED" and v["direction"] == "in" and v["station_id"] == "4X5DEF"
    assert v["duration_s"] == pytest.approx(2.0, abs=0.05)
    assert v["frames"] == len(frames) // 8 and v["codec_mode"] == 3200
    assert v["has_audio"] is True and len(v["peaks"]) == 64
    data, ctype = gw.voice.audio(v["id"])
    assert ctype == "audio/ogg" and data[:4] == b"OggS"
    assert gw.voice.ogg_bytes(v["id"]) == data
    with open(os.path.join(gw.voice.dir, v["id"] + ".c2"), "rb") as fh:
        assert fh.read() == frames                                # what came off the air, unchanged
    assert gw.voice.inbound(f) is None                            # same raw id: not stored twice
    assert len(seen) == 1
    assert gw.stations.get("4X5DEF")["last_rx_kind"] == "voice"


def test_inbound_voice_wav_fallback_without_ffmpeg(gw, monkeypatch):
    monkeypatch.setattr(gw.voice.conv, "ffmpeg", None)
    frames = Codec().encode(speech_like_pcm(1.0), 3200)
    v = gw.voice.inbound(RxFrame("voice", "4X5DEF", voice_frames=frames, voice_mode=3200, raw_id="v:2"))
    data, ctype = gw.voice.audio(v["id"])
    assert ctype == "audio/wav" and data[:4] == b"RIFF"


async def test_outbound_voice_transmitted_in_simulator(gw):
    await gw.start()
    try:
        v = gw.voice.create("4X1ABC", ogg_of(2.0), origin="web", author="op")
        assert v["state"] == "QUEUED" and v["duration_s"] == pytest.approx(2.0, abs=0.1)
        assert v["has_audio"] and v["codec_mode"] == 3200
        r = await wait_for(lambda: (gw.voice.get(v["id"]) or {}).get("state") == "TRANSMITTED" and gw.voice.get(
            v["id"]), timeout=10, what="voice TRANSMITTED")
        assert r["evidence"]["transmitted"] == "simulated" and r["evidence"]["simulated"] is True
        tx = [t for t in gw.backend.tx_log if t["ref"] == v["id"]]
        assert len(tx) == 1 and tx[0]["kind"] == "voice"
        assert tx[0]["airtime_s"] == pytest.approx((r["frames"] // 2 + 3) * 0.04, abs=0.05)
    finally:
        await gw.stop()


async def test_voice_recover_holds_and_marks_unknown(make_cfg):
    cfg = make_cfg("vrec", radio={"tx_enabled": True})
    be = FakeRadio(physical=True)
    g = Gateway(cfg, backend=be)
    q = g.voice.create("4X1ABC", ogg_of(1.0), origin="web")
    t = g.voice.create("4X1ABC", ogg_of(1.0, seed=2), origin="web")
    g.db.execute("UPDATE voice SET state='TRANSMITTING' WHERE id=?", (t["id"],))
    g.db.execute("INSERT INTO voice(id, direction, station_id, origin, state, created_at, updated_at) "
                 "VALUES('conv1','out','4X1ABC','web','CONVERTING',0,0)")
    r = g.voice.recover()
    assert r == {"delivery_unknown": 1, "held": 1, "failed_conversion": 1}
    assert g.voice.get(q["id"])["held"] is True
    assert g.voice.get(t["id"])["state"] == "DELIVERY_UNKNOWN"
    assert g.voice.get("conv1")["state"] == "FAILED"
    g.gate.arm("op")
    await g.scheduler.stop()
    g.scheduler.start()
    await g.voice.process()
    assert be.transmissions == []                                   # held: nothing on air
    assert g.voice.release() == 1
    await g.voice.process()
    assert be.refs == [q["id"]]
    assert g.voice.get(q["id"])["state"] == "TRANSMITTED"
    await g.voice.process()
    assert be.refs == [q["id"]]                                     # DELIVERY_UNKNOWN never re-sent
    rt = g.voice.retry(t["id"], "op")                               # an operator may
    assert rt["state"] == "QUEUED"
    await g.scheduler.stop()
    g.db.close()


async def test_voice_cancel_and_expire(gw):
    v = gw.voice.create("4X1ABC", ogg_of(1.0), origin="web")
    assert gw.voice.cancel(v["id"], "op")["state"] == "CANCELLED"
    with pytest.raises(MessageError):
        gw.voice.cancel(v["id"])
    w = gw.voice.create("4X1ABC", ogg_of(1.0, seed=4), origin="web")
    gw.db.execute("UPDATE voice SET expires_at=1 WHERE id=?", (w["id"],))
    await gw.voice.process()
    assert gw.voice.get(w["id"])["state"] == "EXPIRED"
    assert gw.backend.tx_log == []
    await asyncio.sleep(0)


def test_create_refused_when_disk_nearly_full(gw, monkeypatch):
    import collections

    from m17link_vgw.core import voice as voice_mod
    Usage = collections.namedtuple("Usage", "total used free")
    limit = gw.cfg.retention.min_free_disk_mb
    monkeypatch.setattr(voice_mod.shutil, "disk_usage", lambda p: Usage(10**12, 10**12, (limit - 1) * 10**6))
    with pytest.raises(MessageError) as ei:
        gw.voice.create("4X1ABC", ogg_of(1.0), origin="web")
    assert ei.value.code == "disk_full" and ei.value.status == 507
    assert gw.db.scalar("SELECT COUNT(*) FROM voice") == 0
    assert os.listdir(gw.voice.dir) == []                          # nothing written
    monkeypatch.setattr(voice_mod.shutil, "disk_usage", lambda p: Usage(10**12, 0, (limit + 100) * 10**6))
    assert gw.voice.create("4X1ABC", ogg_of(1.0), origin="web")["state"] == "QUEUED"


async def test_voice_waits_for_the_radio_without_using_an_attempt(gw):
    v = gw.voice.create("4X1ABC", ogg_of(1.0), origin="web", author="op")
    gw.backend.state = "reconnecting"               # not started: the link is down
    await gw.voice.process()
    r = gw.voice.get(v["id"])
    assert r["state"] == "QUEUED" and r["attempts"] == 0 and r["error"] == "waiting: radio_unavailable"
    assert gw.backend.tx_log == []
