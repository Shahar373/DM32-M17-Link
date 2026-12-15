# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 12.4 receiver recovery (docs/phase12/RECEIVER_RECOVERY.md): after each disturbance the receiver must keep
working: the next clean transmission decodes byte for byte, and nothing wrong or invented comes out of the disturbance
itself. SYNTHETIC IQ with fixed seeds; nothing is transmitted. Each scenario runs once: a failure is a finding, it is
never retried until it passes."""
from __future__ import annotations

import pathlib
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sdr"), str(ROOT / "host" / "sdk" / "python")]
from m17link_sdr import decoder, synth  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0
BEFORE, AFTER = "before the disturbance", "after the disturbance"


def tx(text, seed=1, rate=RATE, off=OFF, **kw):
    return synth.scene([{"kind": "sms", "text": text, "src": "N0CALL"}], rate, off, seed=seed, **kw)


def new():
    out = []
    return decoder.Decoder(RATE, OFF, label="SYNTHETIC", on_message=out.append), out


def feed(d, z, block=12_500):
    for i in range(0, len(z), block):
        d.feed(z[i:i + block])


def ok(out, *, allowed=(BEFORE, AFTER)):
    texts = [m.text for m in out]
    assert AFTER in texts, texts
    assert all(t in allowed for t in texts), f"a wrong or invented message: {texts}"
    assert texts.count(AFTER) == 1


def noise(n, sigma, seed):
    r = np.random.default_rng(seed)
    return (r.normal(0, sigma, n) + 1j * r.normal(0, sigma, n)).astype(np.complex64)


def half_packet(seed=2):
    z = tx("a long message cut in the middle of its frames, " * 2, seed=seed)
    return z[: len(z) // 2]


def test_01_discontinuity_inside_a_packet():
    d, out = new()
    feed(d, half_packet())
    d.discontinuity("gap")
    feed(d, tx(AFTER, 3))
    d.flush()
    ok(out)


def test_02_retune_same_rate():
    d, out = new()
    feed(d, tx(BEFORE, 1))
    d.retune(RATE, OFF, 433_500_000.0)
    feed(d, tx(AFTER, 3))
    d.flush()
    ok(out)
    assert d.stages.c["decoder_rebuilds"] >= 1


def test_03_retune_to_another_rate():
    d, out = new()
    feed(d, tx(BEFORE, 1))
    d.retune(1_000_000.0, 300_000.0)
    feed(d, tx(AFTER, 3, rate=1_000_000.0, off=300_000.0), block=50_000)
    d.flush()
    ok(out)


def test_04_empty_blocks():
    d, out = new()
    z = tx(AFTER, 3)
    for i in range(0, len(z), 5000):
        d.feed(np.zeros(0, np.complex64))
        d.feed(z[i:i + 5000])
    d.flush()
    ok(out)


def test_05_tiny_blocks():
    d, out = new()
    feed(d, tx(AFTER, 3), block=7)
    d.flush()
    ok(out)


def test_06_long_silence_then_message():
    d, out = new()
    for _ in range(30):                                  # 30 s of digital silence
        d.feed(np.zeros(int(RATE), np.complex64))
    feed(d, tx(AFTER, 3))
    d.flush()
    ok(out)


def test_07_noise_burst_inside_a_packet():
    d, out = new()
    z = tx("burst target message, long enough for several frames", 4)
    m = len(z) // 2
    z[m:m + 5000] += noise(5000, 0.8, 5)
    feed(d, z)
    feed(d, tx(AFTER, 3))
    d.flush()
    ok(out, allowed=(AFTER, "burst target message, long enough for several frames"))


def test_08_adc_saturation_then_message():
    d, out = new()
    sat = synth.from_int16(synth.to_int16(noise(int(RATE), 3.0, 6)))   # full-scale clipping for a second
    feed(d, sat)
    feed(d, tx(AFTER, 3))
    d.flush()
    ok(out)


def test_09_nan_and_inf_samples():
    d, out = new()
    bad = noise(int(RATE * 0.2), 0.01, 7)
    bad[100:200] = np.nan
    bad[300] = np.inf
    feed(d, bad)
    feed(d, tx(AFTER, 3))
    d.flush()
    ok(out)
    assert d.stages.c["nonfinite_samples"] == 101
    assert out[-1].level_dbfs is not None and np.isfinite(out[-1].level_dbfs)


def test_10_large_dc_offset():
    d, out = new()
    feed(d, tx(AFTER, 3) + np.complex64(0.2 + 0.1j))
    d.flush()
    ok(out)


def test_11_frequency_jump_between_transmissions():
    d, out = new()
    feed(d, tx(BEFORE, 1, cfo_hz=4000.0))
    feed(d, tx(AFTER, 3, cfo_hz=-4000.0))
    d.flush()
    ok(out)


def test_12_cut_transmission_followed_at_once_by_a_full_one():
    d, out = new()
    feed(d, np.concatenate([half_packet(), tx(AFTER, 3, gap_s=0.0)]))
    d.flush()
    ok(out)


def test_13_back_to_back_without_gap():
    d, out = new()
    z = synth.scene([{"kind": "sms", "text": BEFORE}, {"kind": "sms", "text": AFTER}], RATE, OFF, gap_s=0.0, seed=8)
    feed(d, z)
    d.flush()
    ok(out)
    assert [m.text for m in out] == [BEFORE, AFTER]


def test_14_flush_in_the_middle_then_continue():
    d, out = new()
    feed(d, half_packet())
    d.flush()
    feed(d, tx(AFTER, 3))
    d.flush()
    ok(out)


def test_15_many_discontinuities_in_a_row():
    d, out = new()
    for i in range(100):
        d.feed(noise(2000, 0.01, 100 + i))
        d.discontinuity("gap")
    feed(d, tx(AFTER, 3))
    d.flush()
    ok(out)
    assert d.stages.c["discontinuities"] == 100


@pytest.mark.parametrize("seed", [11, 12, 13])
def test_16_noise_between_messages_never_makes_a_message(seed):
    d, out = new()
    feed(d, noise(int(RATE * 5), 0.05, seed))
    feed(d, tx(AFTER, 3))
    d.flush()
    ok(out)
