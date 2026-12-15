# SPDX-License-Identifier: MIT
"""Phase 18A.5: the capacity model (CALCULATION) against the simulator's fills (SIMULATION)."""
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "storage-analysis"))
import capacity_model as cm  # noqa: E402

MEASURED = os.path.join(ROOT, "research", "storage", "results", "capacity_measured.json")


def test_record_sizes_follow_the_layout():
    assert cm.rec_size(0) == 32
    assert cm.rec_size(1) == 36
    assert cm.max_payload() == 4040 and cm.rec_size(cm.max_payload()) == cm.per_sector_room()
    assert cm.msg_payload(48) == 69   # 9 fixed + 6 callsign + 48 text + 6 conversation TLV


def test_every_size_and_overheads():
    j = cm.build(None)
    kibs = [p["kib"] for p in j["plans"]]
    assert kibs == [16, 32, 64, 128, 256, 512, 1024, 2048, 4096]
    for p in j["plans"]:
        o = p["overhead"]
        assert p["limit_bytes"] + o["sector_headers"] + o["gc_reserve"] == p["raw_bytes"]
        assert p["message_budget"] + p["voice_budget"] + o["fixed_categories"] + o["headroom"] <= p["limit_bytes"]
        m = p["messages_if_all_space"]
        assert m["short_16B"] > m["typical_48B"] > m["hebrew_48ch"] > m["max_255B"] > 0
        assert m["typical_48B"] * 48 < p["raw_bytes"]     # never raw division
        assert p["messages_planned"]["typical_48B"] < m["typical_48B"]
        v = p["voice_if_all_space"]
        assert v["5"] >= v["10"] >= v["15"] >= v["30"] >= v["60"]
    assert j["plans"][0]["voice_if_all_space"]["60"] == 0   # a minute of Codec 2 does not fit in 16 KiB


def test_model_matches_simulator_fill():
    if not os.path.exists(MEASURED):
        import pytest
        pytest.skip("run m17s_campaign capacity first")
    with open(MEASURED, encoding="utf-8") as fh:
        meas = json.load(fh)
    cc = cm.compare_measured(cm.build(None)["plans"], meas)
    assert len(cc["rows"]) == 9 * 10
    for r in cc["rows"]:
        # the model is a lower bound: the collector can repack voice tails, so a fill may hold one recording more
        assert r["model"] <= r["measured"] <= r["model"] + 1, r
