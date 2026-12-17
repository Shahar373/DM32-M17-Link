# SPDX-License-Identifier: MIT
"""The M17 IQ modem (m17link_vgw.radio.modem): C core TX -> complex IQ -> SDR decoder RX, byte-exact.

Covers: Hebrew SMS, mixed Hebrew/English, the configured 800-byte limit and the one-packet edge (821 bytes is the
most an SMS holds; 822 is refused instead of producing an empty transmission), Codec 2 3200 and 1600 voice frames
byte-exact through IQ (also with added noise), NUL refused, LSF source/destination, receiver blanking. All HOST
(synthetic IQ, no RF).
"""
from __future__ import annotations

import numpy as np
import pytest

from m17link_vgw.audio import Codec, speech_like_pcm
from m17link_vgw.radio.modem import M17Demodulator, M17Modulator, sdr_modem_parts, sms_payload

RATE, OFFSET = 250_000.0, 50_000.0


# both receive paths of the SDR integration contract v1.1: baseline (default) and modem (opt-in)
RECEIVERS = ["baseline", pytest.param("modem", marks=pytest.mark.skipif(
    sdr_modem_parts() is None, reason="m17link_sdr without ModemReceiver"))]


@pytest.fixture(params=RECEIVERS)
def modem(request):
    got = []
    mod = M17Modulator(RATE, OFFSET)
    dem = M17Demodulator(RATE, OFFSET, got.append, receiver=request.param)
    yield mod, dem, got
    dem.close()


def run(dem, z, noise: float = 0.0, seed: int = 1):
    pad = np.zeros(int(RATE * 0.15), np.complex64)
    zz = np.concatenate([pad, z, pad, pad])
    if noise:
        rng = np.random.default_rng(seed)
        zz = zz + (rng.normal(0, noise, len(zz)) + 1j * rng.normal(0, noise, len(zz)))
    zz = zz.astype(np.complex64)
    n = int(RATE * 0.05)
    for i in range(0, len(zz), n):                     # fed in 50 ms buffers like a real source
        dem.feed(zz[i:i + n])
    dem.flush()


@pytest.mark.parametrize("text", [
    "שלום, מה שלומך? הכול תקין.",
    "OK, מגיע ב-15:30 / checkpoint 3 reached ✔",
    "line one\nשורה שתיים\tטאב",
])
def test_text_loopback_byte_exact(modem, text):
    mod, dem, got = modem
    run(dem, mod.text_iq("4X1ABC", "GW1TST", text, 0.3))
    texts = [g for g in got if g.kind == "text"]
    assert len(texts) == 1
    f = texts[0]
    assert f.text == text
    assert f.text.encode("utf-8") == text.encode("utf-8")
    assert f.src == "4X1ABC" and f.dst == "GW1TST"
    assert f.payload.startswith(bytes([0x05]))


def test_text_with_noise(modem):
    mod, dem, got = modem
    run(dem, mod.text_iq("4X5DEF", "@ALL", "רעש בערוץ / noisy channel", 0.3), noise=0.03)
    assert [g.text for g in got if g.kind == "text"] == ["רעש בערוץ / noisy channel"]


def test_configured_limit_800_bytes_passes(modem):
    mod, dem, got = modem
    text = ("אב" * 200)                                  # 400 Hebrew letters = 800 UTF-8 bytes
    assert len(text.encode()) == 800
    run(dem, mod.text_iq("4X1ABC", "GW1TST", text, 0.3))
    assert [g.text for g in got] == [text]


def test_one_packet_edge_821_passes_822_refused(modem):
    mod, dem, got = modem
    t821 = "א" * 410 + "b"
    assert len(t821.encode()) == 821
    run(dem, mod.text_iq("4X1ABC", "GW1TST", t821, 0.3))
    assert [g.text for g in got] == [t821]
    t822 = "א" * 411
    with pytest.raises(ValueError, match="821"):
        sms_payload(t822)
    with pytest.raises(ValueError):
        mod.text_iq("4X1ABC", "GW1TST", t822)
    with pytest.raises(ValueError):
        mod.packet_baseband("4X1ABC", "GW1TST", b"\x05" + b"x" * 823)


def test_nul_refused():
    with pytest.raises(ValueError, match="NUL"):
        sms_payload("abc\x00def")
    with pytest.raises(ValueError):
        M17Modulator(RATE, OFFSET).text_iq("4X1ABC", "GW1TST", "a\x00")


@pytest.mark.parametrize("mode", [3200, 1600])
@pytest.mark.parametrize("noise", [0.0, 0.03])
def test_codec2_voice_frames_byte_exact_through_iq(modem, mode, noise):
    mod, dem, got = modem
    c = Codec()
    assert c.available, c.problem
    frames = c.encode(speech_like_pcm(1.2, seed=mode), mode)
    spf, bpf = c.geometry(mode)
    assert len(frames) == (int(1.2 * 8000) // spf) * bpf
    run(dem, mod.voice_iq("4X1ABC", "@ALL", frames, mode, 0.3), noise=noise, seed=mode)
    v = [g for g in got if g.kind == "voice"]
    assert len(v) == 1
    assert v[0].voice_mode == mode
    assert v[0].src == "4X1ABC"
    per = 16 if mode == 3200 else 8
    padded = frames.ljust(-(-len(frames) // per) * per, b"\x00")
    assert v[0].voice_frames == padded                  # every Codec 2 byte, in order
    assert v[0].voice_frames[:len(frames)] == frames


def test_voice_needs_frames_and_a_known_mode():
    mod = M17Modulator(RATE, OFFSET)
    with pytest.raises(ValueError):
        mod.voice_baseband("4X1ABC", "@ALL", b"", 3200)
    with pytest.raises(ValueError):
        mod.voice_baseband("4X1ABC", "@ALL", b"\x00" * 16, 2400)


def test_blanking_counts_samples(modem):
    mod, dem, got = modem
    dem.blank(12345)
    assert dem.counters()["blanked_samples"] == 12345


@pytest.mark.parametrize("receiver", RECEIVERS)
@pytest.mark.parametrize("err", [0, 3600, -2500])
def test_carrier_offset_is_measured_not_applied(err, receiver):
    """SYNTHETIC: a station +3600 Hz off frequency reads about +3600 Hz (the per-unit correction the operator sets by
    hand; the gateway never changes a correction itself)."""
    rate, off = 1_000_000.0, 100_000.0
    got = []
    dem = M17Demodulator(rate, off, got.append, receiver=receiver)
    assert dem.receiver_active == receiver
    assert "carrier_offset_hz" not in dem.counters()          # nothing received yet: no value, not 0
    z = M17Modulator(rate, off + err).text_iq("4X1ABC", "GW1TST", "שלום / freq", 0.3)
    run(dem, z, noise=0.01)
    c = dem.counters()
    assert [g.text for g in got] == ["שלום / freq"]
    assert abs(c["carrier_offset_hz"] - err) < 150 and c["carrier_offset_frames"] >= 1
