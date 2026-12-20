# SPDX-License-Identifier: MIT
"""Path B (mock Telegram voice -> OGG -> Codec 2 -> KISS -> Gateway DM32 -> simulated M17 field receiver), host side.
SIMULATION / SYNTHETIC: the SDK's virtual radio stands in for the DM32 firmware (its documented host-stream rules); the field
receiver is a second virtual radio whose stream events go through the same ``Dm32VoiceRx``. Nothing here keys a transmitter."""
from __future__ import annotations

import asyncio

import pytest
from test_dm32_voice_link import FIELD, Rig
from vgw_fakes import wait_for

from m17link import kiss as K
from m17link_vgw.audio import Codec, Converter, speech_like_pcm
from m17link_vgw.radio.dm32 import voice_tx as VT
from m17link_vgw.radio.dm32.voice_rx import Dm32VoiceRx

pytestmark = pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")


# ---- the planner (pure) ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode,per", [(3200, 16), (1600, 8)])
@pytest.mark.parametrize("seconds", [1, 5, 10, 15, 30, 60])
def test_segments_cover_the_message_exactly_and_each_fits_the_radios_limit(mode, per, seconds):
    codec = bytes(range(256)) * (int(seconds / 0.04) * per // 256 + 1)
    codec = codec[:int(seconds / 0.04) * per]
    segs = VT.plan(codec, mode, "GW1TST", "4X1ABC", 10.0)
    assert sum(len(s.payloads) for s in segs) == int(seconds / 0.04)
    assert all((len(s.payloads) + 2) * 0.04 <= 10.0 for s in segs) and all(len(s.payloads) >= 5 for s in segs)
    assert all(len(p) == 16 for s in segs for p in s.payloads)
    joined = b"".join(p[:per] for s in segs for p in s.payloads)
    assert joined == codec                                          # nothing lost, nothing reordered, nothing padded in
    assert all(K.lsf_valid(s.lsf) and K.lsf_is_stream(s.lsf) for s in segs)


@pytest.mark.parametrize("bad", [b"", bytes(15), bytes(17)])
def test_a_malformed_codec_blob_is_refused(bad):
    with pytest.raises(VT.VoiceTxError):
        VT.plan(bad, 3200, "GW1TST", "4X1ABC", 10.0)


# ---- the whole path --------------------------------------------------------------------------------------------------
def field_receiver(rig):
    out = []
    rx = Dm32VoiceRx(out.append)
    rig.world.station(FIELD).m.on("stream_event", rx.feed)
    return rx, out


async def send_from_telegram(rig, seconds):
    ogg = Converter().to_ogg_opus(speech_like_pcm(seconds, seed=4))
    rig.api.user_voice(1001, ogg, int(seconds + 0.5), chat_id=7, name="Dana")
    ups = await rig.api.get_updates(rig.gw.telegram.offset, 0)
    for u in ups:
        await rig.gw.telegram.handle_update(u)
        rig.gw.telegram.offset = max(rig.gw.telegram.offset, int(u["update_id"]) + 1)


@pytest.mark.parametrize("seconds,segments", [(2, 1), (12, 2)])
async def test_telegram_voice_reaches_the_simulated_field_receiver_intact(make_cfg, seconds, segments):
    async with Rig(make_cfg, f"b{seconds}", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        assert r.be.capabilities().tx_voice and r.be.capabilities().voice_modes[0] == 3200
        rx, got = field_receiver(r)
        assert r.gw.arm_tx("test").allowed
        await send_from_telegram(r, seconds)
        v = r.gw.voice.list(direction="out")[0]
        sent_codec = open(r.gw.voice._path(v["id"], "c2"), "rb").read()
        r.gw.voice._wake.set()
        v = await wait_for(lambda: (x := r.gw.voice.get(v["id"]))["state"] in ("TRANSMITTED", "FAILED") and x,
                           timeout=seconds + 25, what="voice sent")
        assert v["state"] == "TRANSMITTED", v["error"]
        await wait_for(lambda: len(got) >= segments, timeout=6, what="field receiver streams")
        assert len(got) == segments and all(f.voice_rx["eos_seen"] and f.voice_rx["frames_missing"] == 0 for f in got)
        assert b"".join(f.voice_frames for f in got) == sent_codec          # bit-exact over the whole path
        assert all(f.src == "GW1TST" and f.dst == FIELD for f in got)
        assert v["evidence"]["transmitted"] == "radio_reported" and abs(v["evidence"]["airtime_s"] - seconds) <= 0.1
        assert r.be.watch.counters["writes_while_radio_sending"] == 0


async def test_voice_tx_is_off_by_default_and_refuses_with_a_reason(make_cfg):
    from m17link_vgw.radio.base import TxFrame
    async with Rig(make_cfg, "b0", add_caps=K.CAP_VOICE_3200, tx_enabled=True) as r:      # voice_tx not set
        assert not r.be.capabilities().tx_voice
        res = await r.be.transmit(TxFrame("voice", "GW1TST", FIELD, voice_frames=bytes(160), voice_mode=3200))
        assert not res.ok and "voice 3200 is not available" in res.detail


async def test_firmware_without_the_voice_bits_is_refused_even_when_configured(make_cfg):
    from m17link_vgw.radio.base import TxFrame
    async with Rig(make_cfg, "b1", voice_tx=True, tx_enabled=True) as r:                  # the virtual radio has no VOICE_3200 bit
        assert r.be.capabilities().tx_voice is False
        res = await r.be.transmit(TxFrame("voice", "GW1TST", FIELD, voice_frames=bytes(160), voice_mode=3200))
        assert not res.ok


async def test_a_call_in_progress_stops_the_next_segment_and_nothing_is_resent(make_cfg):
    from m17link_vgw.radio.base import TxFrame
    async with Rig(make_cfg, "b2", voice_tx=True, tx_enabled=True, add_caps=K.CAP_VOICE_3200) as r:
        assert r.gw.arm_tx("test").allowed
        await asyncio.sleep(0.5)
        r.be.session.lapsed, r.be.session.lapse_reason = True, "test: rights lapsed"
        res = await r.be.transmit(TxFrame("voice", "GW1TST", FIELD, voice_frames=bytes(16 * 50), voice_mode=3200))
        assert not res.ok and "never resent automatically" in res.detail and "lapsed" in res.detail
