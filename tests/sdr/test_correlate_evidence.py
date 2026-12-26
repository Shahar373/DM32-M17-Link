# SPDX-License-Identifier: MIT
"""S6-7: an SDR clock offset is stated only with enough agreeing evidence (SYNTHETIC)."""
import pathlib
import sys

import pytest

pytest.importorskip("numpy")
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sdr"), str(ROOT / "host" / "sdk" / "python")]
from m17link.telemetry import measure as M  # noqa: E402
from m17link_sdr import provider as P  # noqa: E402


def rec(eid, utc, observer, snr=None):
    ms = () if snr is None else (M.metric("snr", snr, source="t", kind=M.ESTIMATED),)
    return M.Record(event_id=eid, experiment_id="x", type="sample", utc=utc, observer=observer, source="t", metrics=ms)


def test_no_match_is_null_not_zero():
    c = P.correlate([rec("s", 1000.0, "SDR", 30.0)], [rec("r", 1100.0, "B")])
    assert c["pairs"] == [] and c["offset_s"] is None and not c["offset_estimated"]
    assert c["offset_basis"] == "insufficient"


def test_one_match_is_no_estimate():
    c = P.correlate([rec("s", 1001.5, "SDR", 30.0)], [rec("r", 1000.0, "B")])
    assert c["offset_s"] is None and c["offset_basis"] == "insufficient" and len(c["pairs"]) == 1


def test_an_estimate_states_its_uncertainty():
    radio = [rec(f"r{i}", 1000.0 + 10 * i, "B") for i in range(5)]
    sdr = [rec(f"s{i}", 1000.4 + 10 * i, "SDR", 30.0) for i in range(5)]
    c = P.correlate(sdr, radio)
    assert c["offset_basis"] == "estimated" and c["offset_s"] == pytest.approx(0.4) and c["uncertainty_s"] >= 0.25


def test_two_separate_signals_in_the_window_are_ambiguous():
    c = P.correlate([rec("a", 998.2, "SDR", 30.0), rec("b", 1001.8, "SDR", 30.0)], [rec("r", 1000.0, "B")])
    assert c["pairs"] == [] and c["ambiguous"] == 1
