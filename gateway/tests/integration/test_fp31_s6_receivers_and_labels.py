# SPDX-License-Identifier: MIT
"""S8-26: only the intended receiver counts as delivery. S8-28 / S8-29: exports and imports keep the label and say when
they are cut (HOST, SYNTHETIC)."""
from m17link.telemetry import measure as M
from m17link_vgw.lab import service as S
from test_fp31_s6_lab_api import app_for


def voice(exp, i, obs="B", src="vgw-events", ok=60, **kw):
    return M.Record(event_id=f"{obs}:{i}", experiment_id=exp, type="voice", utc=1000.0 + 60 * i, observer=obs,
                    link=M.A_TO_B, source=src, category=kw.pop("category", "SYNTHETIC"),
                    metrics=(M.metric("frames_expected", 100, source=src), M.metric("frames_received", ok, source=src)),
                    **kw)


def test_a_call_heard_by_the_radio_and_the_sdr_counts_once(tmp_path):
    sv = app_for(tmp_path).service
    sv.store.create("dup", 1.0, {"name": "dup"})
    sv.store.add([voice("dup", i) for i in range(30)] + [voice("dup", i, "SDR", "sdr", 99) for i in range(30)]
                 + [voice("dup", i, "A", "a-log", 100) for i in range(30)])          # the sender is no receiver either
    for frames in (sv.summary("dup")["links"]["a_to_b"]["frames"], sv.report("dup")["voice"]["a_to_b"]["frames"],
                   sv.compare(["dup"])["rows"][0]["frames"]):
        assert frames["transmissions"] == 30 and frames["p"] == 0.6, frames


def test_an_export_says_it_is_synthetic_and_when_it_is_cut(tmp_path, monkeypatch):
    sv = app_for(tmp_path).service
    exp = sv.demo(1, "fixed")["id"]
    gpx, _ = sv.export(exp, "gpx", True)
    assert "SYNTHETIC" in gpx.split("<trk>")[1].split("</name>")[0] and "<desc>SYNTHETIC" in gpx
    whole, _ = sv.export(exp, "csv", False)
    assert "CUT" not in whole and sv.export_preview(exp, False)["truncated"] is False
    monkeypatch.setattr(S, "VIEW_LIMIT", 40)
    cut, _ = sv.export(exp, "csv", False)
    total = sv.store.count(exp)
    assert f"CUT: the newest 40 of {total} records" in cut.splitlines()[1]
    preview = sv.export_preview(exp, False)
    assert preview["truncated"] is True and preview["stored"] == total
    assert "CUT" in sv.export(exp, "gpx", True)[0]


def test_an_import_into_a_synthetic_experiment_cannot_claim_hardware(tmp_path):
    sv = app_for(tmp_path).service
    exp = sv.create({"name": "syn", "category": "SYNTHETIC"})["id"]
    sv.ingest(exp, [voice(exp, 1, category="HARDWARE").to_dict()])
    assert [r.category for r in sv.store.records(exp)] == ["SYNTHETIC"]
    assert sv.ranges(exp)["field_evidence"] is False
