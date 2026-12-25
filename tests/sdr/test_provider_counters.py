# SPDX-License-Identifier: MIT
"""S6-5: the provider says which values are running totals and which run they belong to (SYNTHETIC)."""
import pytest

pytest.importorskip("numpy")
from m17link_sdr.provider import SyntheticProvider


def test_totals_are_labelled_and_each_run_is_a_session():
    p = SyntheticProvider()
    p.start("e")
    first, second = list(p.samples(max_samples=2)), list(p.samples(max_samples=2))
    assert first and all(r.get("crc_fail").basis == "cumulative" for r in first + second)
    assert len({r.mono_boot for r in first}) == 1 and first[0].mono_boot != second[0].mono_boot
    assert [r.event_id for r in first] == [r.event_id for r in second]      # a replayed signal is stored once
    p.stop()
