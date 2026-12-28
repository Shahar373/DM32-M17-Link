# SPDX-License-Identifier: MIT
"""S8-29: what is simulated or synthetic is never stored as measured on hardware (HOST, SYNTHETIC)."""
import types

import pytest
from m17link_vgw.location import LocationService
from test_fp31_s6_lab_api import app_for
from test_fp31_s6_receivers_and_labels import voice


@pytest.mark.parametrize("claim", ["HARDWARE", "OWNER-REPORTED"])
def test_an_import_into_a_synthetic_experiment_cannot_claim_hardware(tmp_path, claim):
    sv = app_for(tmp_path).service
    exp = sv.create({"name": "syn", "category": "SYNTHETIC"})["id"]
    sv.ingest(exp, [voice(exp, 1, category=claim).to_dict()])
    assert [r.category for r in sv.store.records(exp)] == ["SYNTHETIC"]
    assert sv.ranges(exp)["field_evidence"] is False


def test_a_simulated_report_without_a_fix_is_published_as_simulated():
    sent = []
    me = types.SimpleNamespace(stations=types.SimpleNamespace(touch=lambda *a, **k: None), counters={"no_fix": 0},
                               no_fix={}, bus=types.SimpleNamespace(publish=lambda t, d: sent.append((t, d))))
    frame = types.SimpleNamespace(location={"fix_valid": False}, src="n0syn-a", rx_time=1000.0, simulated=True,
                                  battery_pct=None, signal=types.SimpleNamespace(station=dict))
    assert LocationService.ingest(me, frame) is None
    assert sent == [("position.new", {"station_id": "N0SYN-A", "no_fix": True, "rx_time": 1000.0, "simulated": True})]
