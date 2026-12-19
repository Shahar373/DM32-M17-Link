# SPDX-License-Identifier: MIT
"""The airtime allowance of ``VoiceAssembler`` (AIR_SLACK) keeps headroom over what a legitimate call needs (SYNTHETIC, HOST).
Round 7 study (``sdr/benchmarks/air_slack_study.py``): a clean call needs 2 slots with fixed blocks and up to 7 with blocks of 0.25 s
(events of one block share a time stamp: 0.25 s / 40 ms = 6.25 slots, plus the first frame). 6 therefore failed; 8 is the derived
minimum and 12 keeps four slots (0.16 s) for decode latency and clock jitter that no hardware has measured yet."""
import numpy as np
import pytest

pytest.importorskip("m17link.core")
from m17link_sdr import channel, modem, voice  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0
MIN_DERIVED = int(np.ceil(0.25 / voice.FRAME_S)) + 1


def test_allowance_is_the_derived_minimum_plus_headroom():
    assert voice.AIR_SLACK >= MIN_DERIVED + 3 and MIN_DERIVED == 8


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_a_legitimate_call_needs_less_than_the_allowance_with_headroom(seed):
    need = []
    orig = voice.VoiceAssembler._place

    def spy(s, fn, trusted, now=None):
        if trusted and s.first_fn is not None and s.t_first is not None and now is not None:
            need.append(((fn - s.first_fn) & 0x7FFF) + 1 - int(max(now - s.t_first, 0.0) / voice.FRAME_S))
        return orig(s, fn, trusted, now)
    codec = bytes((i * 7 + 3) & 255 for i in range(50 * 16))
    z, n = voice.stream_iq(codec, 3200, src="4X1ABC", dst="GW1TST", rate=RATE, offset_hz=OFF)
    pad = np.zeros(int(0.3 * RATE), np.complex64)
    y = channel.apply(np.concatenate([pad, z, pad]), RATE, channel.Impairments(cnr_db=25.0), seed=seed, signal_power=0.09)
    voice.VoiceAssembler._place = staticmethod(spy)
    try:
        s = modem.ModemSession(RATE, OFF, lambda e: None, label="SYNTHETIC")
        for c in channel.chunks(y, "variable", seed=seed):
            s.feed(c)
        s.close()
    finally:
        voice.VoiceAssembler._place = staticmethod(orig)
    assert need and max(need) <= voice.AIR_SLACK - 3, max(need)
