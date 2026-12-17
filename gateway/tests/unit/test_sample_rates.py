# SPDX-License-Identifier: MIT
"""Common RX/TX sample rates, offline (SYNTHETIC, HOST): the gateway's modulator into both receivers at 1.0 and 1.2 MS/s.
Software only: says nothing about the Pluto's filters, clock or the DM32. The full sweep is tests/lab/eval_sample_rate.py."""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lab"))
import eval_sample_rate as E  # noqa: E402

from m17link_vgw.radio.modem import M17Modulator, fm_samples, sdr_modem_parts  # noqa: E402

RATES = [1_000_000.0, 1_200_000.0]
RECEIVERS = ["baseline", pytest.param("modem", marks=pytest.mark.skipif(sdr_modem_parts() is None, reason="no ModemReceiver"))]


@pytest.mark.parametrize("rate", RATES)
@pytest.mark.parametrize("receiver", RECEIVERS)
@pytest.mark.parametrize("lo", [50_000.0, 100_000.0])
@pytest.mark.parametrize("cfo", [0.0, 3600.0])
def test_text_round_trip_at_common_rates(rate, receiver, lo, cfo):
    ok, err, _cpu, _s = E.one(rate, lo, receiver, E.TEXTS[1], cfo, 0.05, 7)
    assert ok
    assert err is None or err < 200            # the carrier offset is reported close to the true one


def test_12_msps_has_250_samples_per_symbol_and_an_integer_ratio_to_48k():
    assert 1_200_000 / 4800 == 250 and 1_200_000 / 48_000 == 25
    assert 1_000_000 / 48_000 != int(1_000_000 / 48_000)                        # 20.83: interpolated
    assert fm_samples(48_000, 1_200_000.0) == 1_200_000                         # exactly 25 samples per baseband sample


@pytest.mark.parametrize("rate", RATES)
def test_burst_size_scales_with_the_rate(rate):
    z = M17Modulator(rate, 50_000.0).text_iq("SHAHAR-2", "SHAHAR-1", "שלום, אני בדרך, אגיע בעוד עשר דקות", 1.0)
    secs = len(z) / rate
    assert 0.2 < secs < 0.3                                                       # about 0.24 s of carrier, any rate
    assert z.dtype == np.complex64
