# SPDX-License-Identifier: MIT
"""Round 8: the two frame units of a voice event stay unambiguous. M17 STREAM frame = 40 ms of air, 16 B payload in 3200 mode
(two Codec 2 frames of 20 ms) and 8 B in 1600 mode (one Codec 2 frame of 40 ms). SYNTHETIC."""
import pytest

from m17link_sdr import modem, synth, voice


def _stream(mode, n=50, drop=()):
    out = []
    a = voice.VoiceAssembler(on_stream=out.append)
    a.event({"event": "lsf", "crc_ok": True, "sample": 0, "lsf": synth.lsf("4X1ABC", "GW1TST", 0, stream_type=2 if mode == 3200 else 3).hex()})
    per = voice.STREAM_FRAME_BYTES[mode]
    for i in range(n):
        if i not in drop:
            a.event({"event": "stream", "fn": i, "trusted": True, "eos": i == n - 1, "fec_corrected": 0,
                     "payload": (bytes([i + 1]) * per).hex(), "sample": int((1 + 0.04 * (i + 1)) * 48000)})
    a.flush()
    return out[0]


@pytest.mark.parametrize("mode,per,cf,cs", [(3200, 16, 2, 0.020), (1600, 8, 1, 0.040)])
def test_units_are_spelled_out(mode, per, cf, cs):
    u = voice.units(mode)
    assert u["frames_unit"] == "m17_stream_frame" and u["stream_frame_s"] == 0.04
    assert u["stream_frame_bytes"] == per and u["codec2_frames_per_stream_frame"] == cf and u["codec2_frame_s"] == cs
    assert u["stream_frame_bytes"] == u["codec2_frame_bytes"] * u["codec2_frames_per_stream_frame"]
    assert u["codec2_frame_s"] * u["codec2_frames_per_stream_frame"] == pytest.approx(u["stream_frame_s"])


@pytest.mark.parametrize("mode", [3200, 1600])
def test_stream_counts_duration_and_codec_bytes_agree(mode):
    s = _stream(mode, 50)
    st, u = s.stats(), voice.units(mode)
    codec, fill = s.codec_bytes()
    assert len(fill) == st["frames_span"] == 50                   # one fill entry per STREAM frame
    assert len(codec) == st["frames_span"] * u["stream_frame_bytes"]    # codec bytes are in Codec 2 payload bytes
    assert len(codec) // u["codec2_frame_bytes"] == st["frames_span"] * u["codec2_frames_per_stream_frame"]
    assert st["duration_s"] == pytest.approx(st["frames_span"] * u["stream_frame_s"])


@pytest.mark.parametrize("mode", [3200, 1600])
def test_loss_counts_are_stream_frames_not_codec_frames(mode):
    s = _stream(mode, 60, drop={20, 21, 22})
    st = s.stats()
    assert st["frames_missing"] == 3 and st["frames_lost_min"] == 3 and st["frames_ok"] == 57   # not 6 in 3200 mode
    assert len(s.codec_bytes()[0]) == 60 * voice.STREAM_FRAME_BYTES[mode]                     # gaps are concealed, same length


def test_the_event_carries_the_units():
    # the event builder is private to ModemSession; the field is attached where codec_hex is emitted
    import inspect
    assert '"units": voice.units(s.mode)' in inspect.getsource(modem.ModemSession._voice)
