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


# ---- Round 12 (P4): offline RX interface of the SDK client; no serial port, no radio, no RF --------------------------------
def _client_events(raw_frames):
    """Feed decoded KISS frames to the SDK client's dispatcher and return its events (the real parser, no transport)."""
    from m17link.client import KissClient
    c = KissClient.__new__(KissClient)
    import queue as _q
    from m17link.client import ClientStats
    c.stats = ClientStats()
    c._events = _q.Queue()
    c._put = c._events.put                                   # the client's own _put drops oldest when full; not needed here
    out = []
    for port, payload in raw_frames:
        c._dispatch(K.Frame(port=port, cmd=K.CMD_DATA, payload=payload))
    while not c._events.empty():
        out.append(c._events.get())
    return out, c.stats


def test_zero_length_stream_frame_is_a_loss_marker_not_a_voice_frame():
    from m17link.client import RxLoss
    evs, st = _client_events([(K.PORT_STREAM, b"")])
    assert [type(e) for e in evs] == [RxLoss]
    assert st.rx_malformed == 0


def test_malformed_stream_payloads_are_counted_and_never_delivered():
    evs, st = _client_events([(K.PORT_STREAM, b"\x01" * 7), (K.PORT_STREAM, b"\x00" * K.LSF_LEN)])
    assert evs == []
    assert st.rx_malformed == 2


def test_a_received_voice_stream_is_header_then_frames_then_eos():
    from m17link.bearer import make_lsf
    from m17link.client import RxLsf, RxStream
    lsf = make_lsf("4X1ABC", "@ALL", stream=True, data_type=2)
    frames = K.stream_frames(lsf, [bytes([i]) * 16 for i in range(3)])
    evs, _ = _client_events([(K.PORT_STREAM, lsf)] + [(K.PORT_STREAM, f) for f in frames])
    assert [type(e) for e in evs] == [RxLsf] + [RxStream] * 3
    assert [e.frame.eos for e in evs[1:]] == [False, False, True]
