# SPDX-License-Identifier: MIT
"""G-1 (Codec 2 1600 doubled air time) and the voice limits, with the REAL implementations: VoiceService with the real
``m17link_dv`` engine, the Gateway's own M17 modulator and demodulator (``radio/modem.py``, which uses the real SDR decoder
``m17link_sdr``), the real scheduler's air-time estimate. SYNTHETIC IQ: no radio, no RF. Skips only when ``m17link_dv`` is not
in the tree (then the builtin engine is the only one)."""
from __future__ import annotations

import numpy as np
import pytest

from m17link_vgw.audio import Codec, speech_like_pcm, wav_bytes
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.base import RxFrame, TxFrame
from m17link_vgw.radio.modem import M17Demodulator, M17Modulator
from m17link_vgw.radio.scheduler import FRAME_S, voice_airtime

pytest.importorskip("m17link_dv.bridge", reason="m17link_dv (datavoice/) is not in the tree")
pytestmark = pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
RATE, OFF = 250_000.0, 50_000.0
BYTES_PER_FRAME = {3200: 16, 1600: 8}          # Codec 2 bytes in one 40 ms M17 stream frame


def _gw(make_cfg, mode, sub="m", **voice):
    g = Gateway(make_cfg(sub + str(mode), voice={"engine": "dv", "codec_mode": mode, **voice},
                         simulation={"time_scale": 100.0}))
    g.backend.auto_traffic = False
    return g


def _codec_frames(g, v):
    return open(g.db.one("SELECT c2_path FROM voice WHERE id=?", (v["id"],))["c2_path"], "rb").read()


def _hear(z):
    got = []
    dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True)
    pad = np.zeros(int(0.2 * RATE), np.complex64)
    from m17link_sdr import channel
    z = channel.apply(np.concatenate([pad, z, pad]), RATE, channel.Impairments(cnr_db=25.0, cfo_hz=2000.0), seed=1,
                      signal_power=0.09)                                      # the SDR session's channel model
    for c in channel.chunks(z, "variable", seed=1):
        dem.feed(c)
    dem.flush()
    return got, dem


@pytest.mark.parametrize("mode", [3200, 1600])
@pytest.mark.parametrize("seconds", [1.0, 2.0, 5.0])
def test_frames_audio_rf_duration_and_scheduler_agree(make_cfg, mode, seconds):
    g = _gw(make_cfg, mode)
    v = g.voice.create("4X1ABC", wav_bytes(speech_like_pcm(seconds, seed=2)), origin="telegram")
    frames = _codec_frames(g, v)
    n = len(frames) // BYTES_PER_FRAME[mode]
    assert len(frames) % BYTES_PER_FRAME[mode] == 0
    assert n == pytest.approx(seconds / FRAME_S, abs=3)                       # one M17 frame per 40 ms of audio, both modes
    # what the scheduler books for the transmission
    tx = TxFrame("voice", "GW1TST", "4X1ABC", voice_frames=frames, voice_mode=mode)
    est = g.scheduler.estimate(tx)
    assert est == pytest.approx(voice_airtime(n)) and est == pytest.approx(seconds + 3 * FRAME_S, abs=0.2)
    # the modulated waveform is as long as the booking (preamble + LSF + frames), within one frame
    z = M17Modulator(RATE, OFF).voice_iq("GW1TST", "4X1ABC", frames, mode)
    rf_s = len(z) / RATE
    assert rf_s == pytest.approx(est, abs=2 * FRAME_S) and rf_s <= est + 2 * FRAME_S
    # and it comes back: same bytes, same duration, nothing lost
    heard, dem = _hear(z)
    assert len(heard) == 1 and heard[0].voice_frames == frames
    assert dem.voice_stats[-1]["frames_span"] == n
    r = g.voice.inbound(heard[0])
    assert r["state"] == "RECEIVED" and r["duration_s"] == pytest.approx(seconds, abs=0.15)
    assert r["evidence"]["engine"]["stats"]["lost"] == 0


def test_1600_occupies_the_channel_exactly_as_long_as_3200(make_cfg):
    air = {}
    for mode in (3200, 1600):
        g = _gw(make_cfg, mode, "occ")
        v = g.voice.create("4X1ABC", wav_bytes(speech_like_pcm(3.0, seed=4)), origin="telegram")
        f = _codec_frames(g, v)
        air[mode] = (g.scheduler.estimate(TxFrame("voice", "GW1TST", "4X1ABC", voice_frames=f, voice_mode=mode)),
                     len(M17Modulator(RATE, OFF).voice_iq("GW1TST", "4X1ABC", f, mode)) / RATE)
    assert air[1600][0] == pytest.approx(air[3200][0], abs=0.1) and air[1600][1] == pytest.approx(air[3200][1], abs=0.1)


@pytest.mark.parametrize("mode", [3200, 1600])
def test_the_longest_message_fits_max_voice_tx_seconds(make_cfg, mode):
    """voice.max_seconds (30 s) plus framing must be accepted by the scheduler's own limit in BOTH modes (before the fix a
    1600 message of 16 s already exceeded it)."""
    g = _gw(make_cfg, mode, "lim")
    v = g.voice.create("4X1ABC", wav_bytes(speech_like_pcm(g.cfg.voice.max_seconds - 0.5, seed=5)), origin="telegram")
    f = _codec_frames(g, v)
    est = g.scheduler.estimate(TxFrame("voice", "GW1TST", "4X1ABC", voice_frames=f, voice_mode=mode))
    assert est <= g.cfg.radio.max_voice_tx_seconds, (mode, est)
    assert g.voice.info()["max_voice_tx_seconds"] == g.cfg.radio.max_voice_tx_seconds
