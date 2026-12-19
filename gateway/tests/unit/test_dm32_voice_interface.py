"""P5: offline interface checks for the DM32 voice path (HOST arithmetic and SDK framing; no serial port, no radio, no RF).

What this proves: the numbers the voice audit (docs/integration/DM32_VOICE_AUDIT.md) relies on. What it does not prove: that a
DM32 sends or accepts a voice stream over KISS (that is a firmware item, and the backend says so)."""
from __future__ import annotations

import asyncio

import pytest
from m17link import kiss as K

FRAME_S = 0.04
BAUD = 115200


def test_stream_frame_is_26_bytes_16_payload_per_40ms():
    from m17link.bearer import make_lsf
    lsf = make_lsf("4X1ABC", "4X1XYZ", stream=True, data_type=2)
    frames = K.stream_frames(lsf, [bytes([i]) * 16 for i in range(7)])
    assert [len(f) for f in frames] == [K.STREAM_FRAME_LEN] * 7 == [26] * 7
    parsed = [K.StreamFrame.parse(f) for f in frames]
    assert [p.fn for p in parsed] == list(range(7))                   # one frame number per 40 ms
    assert [p.eos for p in parsed] == [False] * 6 + [True]            # only the last frame ends the stream
    assert [p.lich_cnt for p in parsed] == [0, 1, 2, 3, 4, 5, 0]      # six LICH chunks carry the whole LSF
    assert all(p.crc_present and p.crc_ok for p in parsed)
    assert b"".join(p.lich for p in parsed[:6]) == lsf[:30]


@pytest.mark.parametrize("mode,codec_bytes", [(3200, 16), (1600, 8)])
def test_codec_bytes_per_stream_frame(mode, codec_bytes):
    """3200: two 20 ms Codec 2 frames of 8 bytes = 16 bytes per 40 ms. 1600: one 8-byte frame; the other 8 bytes of the
    stream frame are the data half (the VD slot)."""
    assert codec_bytes * 8 / FRAME_S == mode


def test_kiss_bandwidth_is_far_below_the_uart_rate():
    raw = 26 / FRAME_S                                  # bytes per second of stream frames
    worst = (26 * 2 + 3) / FRAME_S                      # every byte escaped, plus FEND, command byte, FEND
    assert raw == 650.0
    assert worst * 10 < BAUD * 0.5                      # 10 bits per byte on the wire: under half the line even escaped
    assert raw * 10 / BAUD < 0.06                       # typically about 5.6 % of a 115200 baud line


def test_a_voice_frame_is_refused_by_the_dm32_backend_and_says_why(make_cfg):
    from m17link_vgw.radio.base import TxFrame
    from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
    cfg = make_cfg("v", radio={"backend": "dm32", "tx_enabled": True})
    be = Dm32SimBackend(cfg, stations=("4X1ABC",))
    caps = be.capabilities()
    assert caps.tx_voice is False and caps.rx_voice is False and caps.voice_modes == ()
    r = asyncio.run(be.transmit(TxFrame("voice", "4X1GW", "4X1ABC", voice_frames=bytes(16), voice_mode=3200)))
    assert r.ok is False and "voice" in r.detail.lower() and "firmware" in r.detail.lower()
