# SPDX-License-Identifier: MIT
"""FP3.1 S6: measurement model, statistics, export and field-plan scoring (HOST, SYNTHETIC)."""
import csv
import io
import json
import xml.etree.ElementTree as ET

import pytest

from m17link.telemetry import fieldplan, labexport, labstats as S, labsynth
from m17link.telemetry import measure as M

T = 1_798_100_000.0


def rec(eid="e1", type="voice", utc=T, observer="B", link=M.A_TO_B, **kw):
    kw.setdefault("source", "test")
    return M.Record(event_id=eid, experiment_id="x", type=type, utc=utc, observer=observer, link=link, **kw)


def voice(eid, got, exp, utc=T, **kw):
    return rec(eid, utc=utc, metrics=(M.metric("frames_expected", exp, source="t", kind=M.DERIVED),
                                      M.metric("frames_received", got, source="t")), **kw)


def msg(eid, key, state, utc=T, latency=None, **kw):
    return rec(eid, "message", utc=utc, delivery=M.Delivery(key, state, latency), **kw)


# ---- the model --------------------------------------------------------------------------------------------------------
def test_missing_is_never_zero():
    with pytest.raises(M.MeasurementError):
        M.Metric("frame_loss", 0.0, M.UNAVAILABLE, "t", why="x")
    with pytest.raises(M.MeasurementError):
        M.Metric("frame_loss", None, M.MEASURED, "t")
    with pytest.raises(M.MeasurementError):
        M.Metric("snr", None, M.UNAVAILABLE, "t")                       # a reason is required
    assert M.unavailable("ber", source="t").value is None


@pytest.mark.parametrize("name,value,kind,kw", [
    ("ber", 0.01, M.MEASURED, {}),                                       # no known test pattern
    ("rssi", -100.0, M.MEASURED, {}),                                    # not calibrated
    ("frame_loss", 1.5, M.DERIVED, {}),
    ("snr", float("nan"), M.ESTIMATED, {}),
    ("rssi", -90.0, M.ESTIMATED, {"direction": M.OUTBOUND}),             # outbound needs a peer report
])
def test_refused_metrics(name, value, kind, kw):
    with pytest.raises(M.MeasurementError):
        M.Metric(name, value, kind, "t", **kw)


def test_ber_and_calibrated_rssi_are_possible_with_evidence():
    assert M.metric("ber", 0.001, source="bert").value == 0.001
    assert M.metric("rssi", -100, source="t", basis="calibrated").kind == M.MEASURED
    assert M.metric("rssi", -90, source="peer_report", direction=M.OUTBOUND, kind=M.ESTIMATED).direction == "outbound"


@pytest.mark.parametrize("kw,validity", [
    ({"lat": None, "lon": None}, M.GPS_MISSING),
    ({"lat": 0.0, "lon": 0.0}, M.GPS_INVALID),
    ({"lat": 91.0, "lon": 35.0}, M.GPS_INVALID),
    ({"lat": float("inf"), "lon": 35.0}, M.GPS_INVALID),
    ({"lat": 31.9, "lon": 35.0, "fix_valid": False}, M.GPS_INVALID),
    ({"lat": 31.9, "lon": 35.0, "fix_time": T + 3600}, M.GPS_INVALID),
    ({"lat": 31.9, "lon": 35.0, "fix_time": T - 300}, M.GPS_STALE),
    ({"lat": 31.9, "lon": 35.0, "fix_time": T - 5}, M.GPS_VALID),
    ({"lat": 31.9, "lon": 35.0}, M.GPS_UNKNOWN_AGE),
])
def test_position_classification(kw, validity):
    p = M.position(at=T, **kw)
    assert p.validity == validity
    assert (p.lat is None) == (validity in (M.GPS_INVALID, M.GPS_MISSING))


def test_round_trip_unknown_keys_and_newer_version():
    rs = labsynth.experiment(2)
    for r in rs[:50]:
        d = r.to_dict()
        d["future_field"] = 1
        for m in d["metrics"]:
            m["future"] = 2
        assert M.from_dict(json.loads(json.dumps(d))) == r
    d["version"] = 2
    with pytest.raises(M.MeasurementError):
        M.from_dict(d)
    with pytest.raises(M.MeasurementError):
        M.from_dict({"schema": M.SCHEMA, "version": 1, "metrics": [{}]})


def test_record_rules():
    with pytest.raises(M.MeasurementError):
        rec(type="message")                                              # no delivery status
    with pytest.raises(M.MeasurementError):
        rec(mono_ns=1)                                                   # monotonic without its boot
    with pytest.raises(M.MeasurementError):
        rec(mode_effective="auto")                                       # auto is only a request
    with pytest.raises(M.MeasurementError):
        rec(metrics=(M.unavailable("snr", source="a"), M.unavailable("snr", source="b")))


def test_timeline_duplicates_conflicts_and_order():
    t = M.Timeline()
    assert t.add(rec("a", utc=T + 10)) == "added"
    assert t.add(rec("a", utc=T + 10)) == "duplicate"
    assert t.add(rec("a", utc=T + 11)) == "conflict"
    assert t.add(rec("b", utc=T)) == "added"                             # late: kept at its own time
    assert t.counters == {"added": 2, "duplicate": 1, "conflict": 1, "out_of_order": 1}
    assert [r.event_id for r in t.sorted()] == ["b", "a"]


def test_elapsed_prefers_monotonic_of_one_boot():
    a, b = rec("a", mono_ns=0, mono_boot="x"), rec("b", utc=T - 100, mono_ns=5_000_000_000, mono_boot="x")
    assert M.elapsed_s(a, b) == (5.0, "monotonic")                       # a stepped UTC clock does not matter
    assert M.elapsed_s(a, rec("c", utc=T + 7, mono_ns=1, mono_boot="y")) == (7.0, "utc")


def test_linkq_document_matches_the_contract():
    doc = M.to_linkq("N0SYN-A", [rec("a", metrics=(M.metric("rssi", -101.0, source="dm32", kind=M.ESTIMATED),
                                                   M.unavailable("ber", source="dm32")))])
    assert doc["schema"] == "fp31.linkq" and doc["version"] == 1
    by = {m["name"]: m for m in doc["metrics"]}
    assert by["rssi"]["measured_at"] == T and by["rssi"]["unit"] == "dBm"
    assert by["ber"] == {"name": "ber", "value": None, "unit": "ratio", "kind": "unavailable", "direction": "inbound",
                         "source": "dm32", "measured_at": None, "why": by["ber"]["why"]}


# ---- statistics -------------------------------------------------------------------------------------------------------
def test_wilson_and_empty():
    assert S.wilson(0, 0) is None
    w = S.wilson(10, 10)
    assert w["p"] == 1.0 and 0.72 < w["lo"] < 0.73 and w["hi"] == 1.0
    assert S.frame_delivery([]) is None and S.summarize([]) is None
    empty = S.delivery_summary([])
    assert empty["delivered"] is None and empty["ack_latency_s"] is None


def test_interval_counts_transmissions_not_frames():
    same = S.clustered([(125, 125), (0, 125)] * 2)                      # all or nothing: 4 samples, not 500
    spread = S.clustered([(60, 125), (65, 125)] * 20)
    assert same["n"] == 500 and same["n_effective"] < 5 and same["hi"] - same["lo"] > 0.6
    assert same["hi"] - same["lo"] > 2 * (spread["hi"] - spread["lo"])      # 4 calls against 40 (S8-25)


def test_sequence_loss_with_wrap_duplicate_and_reordering():
    s = S.sequence_losses([32765, 32766, 0, 1, 1, 3], first=32765, last=4)
    assert (s["expected"], s["received"], s["lost"], s["max_consecutive"], s["duplicates"]) == (8, 5, 3, 1, 1)
    s = S.sequence_losses([0, 2, 1, 6])
    assert (s["lost"], s["max_consecutive"], s["out_of_order"], s["bounds_known"]) == (3, 3, 1, False)
    assert S.sequence_losses([]) is None
    assert all(m.value is None and m.why for m in S.stream_metrics(None, source="t", at=T))


def test_delivery_counts_unique_messages_and_keeps_unknown_apart():
    rs = [msg("1", "k1", "TRANSMITTED"), msg("2", "k1", "ACKNOWLEDGED", T + 2, 2.0), msg("3", "k1", "FAILED", T + 3),
          msg("4", "k2", "FAILED"), msg("5", "k3", "DELIVERY_UNKNOWN"), msg("6", "k4", "TRANSMITTED")]
    d = S.delivery_summary(rs)
    assert (d["delivered"]["k"], d["delivered"]["n"], d["unknown"], d["pending"]) == (1, 2, 1, 1)


def test_recovery_needs_a_failed_attempt_not_silence():
    quiet = [voice("a", 10, 10), voice("b", 10, 10, T + 3600)]
    assert S.recovery_events(quiet) == []
    out = S.recovery_events([msg("1", "k1", "ACKNOWLEDGED"), msg("2", "k2", "FAILED", T + 10),
                             msg("3", "k3", "DELIVERY_UNKNOWN", T + 20), msg("4", "k4", "ACKNOWLEDGED", T + 55)])
    assert [(e["duration_s"], e["basis"]) for e in out] == [(45.0, "utc")]


def test_direction_reversal_is_kept_apart():
    rs = [voice("a", 100, 100), voice("b", 0, 100, observer="A", link=M.B_TO_A)]
    by = {k: S.frame_delivery([r for r in rs if r.link == k])["p"] for k in (M.A_TO_B, M.B_TO_A)}
    assert by == {M.A_TO_B: 1.0, M.B_TO_A: 0.0}


def test_compare_needs_enough_transmissions():
    few = [voice(f"f{i}", 100, 100, T + i, mode_requested="m17_3200") for i in range(5)]
    few += [voice(f"a{i}", 10, 100, T + i, mode_requested="auto") for i in range(5)]
    assert [v["verdict"] for v in S.compare(few)["verdicts"]] == ["insufficient", "insufficient"]
    assert S.compare(few, min_n=5)["verdicts"][0]["verdict"] == "no_difference_shown"     # 5 calls overlap (S8-25)
    ten = few + [voice(f"g{i}", 100, 100, T + 10 + i, mode_requested="m17_3200") for i in range(5)]
    ten += [voice(f"b{i}", 10, 100, T + 10 + i, mode_requested="auto") for i in range(5)]
    assert S.compare(ten, min_n=10)["verdicts"][0] == {"link": M.A_TO_B, "metric": "frames", "verdict": "better",
                                                       "policy": "fixed:m17_3200"}


def test_ranges_are_separate_and_never_field_evidence_from_simulation():
    good = [voice(f"g{i}", 100, 100, category="SYNTHETIC") for i in range(20)]
    bad = [voice(f"b{i}", 10, 100, category="SYNTHETIC") for i in range(6)]
    out = S.ranges({1: good, 3: bad, 5: good})
    assert out["metrics"]["voice"]["farthest_met_km"] == 1                # nothing beyond a failed checkpoint
    assert out["metrics"]["text"]["established"] is False and out["field_evidence"] is False
    assert S.ranges({})["field_evidence"] is False
    short = S.ranges({1: good[:6]})["metrics"]["voice"]["points"][0]
    assert short["state"] == "insufficient"                              # perfect, but too few to say so


def test_field_voice_is_never_met_without_the_number_sent():
    heard = {1: [voice(f"h{i}", 100, 100, category="HARDWARE") for i in range(20)]}
    state = lambda **kw: S.ranges(heard, **kw)["metrics"]["voice"]["points"][0]["state"]  # noqa: E731
    assert state() == "insufficient"                          # missed transmissions leave no record
    assert state(sent={1: {"voice": 20}}) == "met"
    assert state(sent={1: {"voice": 40}}) == "not_met"        # half never arrived
    pos = [rec(f"p{i}", "position", position=M.position(31.9, 35.0, at=T, fix_time=T)) for i in range(5)]
    assert S.position_delivery(pos)["p"] == 1.0 and S.position_delivery(pos, sent=20)["p"] == 0.25


def test_bucketing_keeps_gaps():
    pts = [(float(t), None if 400 <= t < 600 else 1.0) for t in range(1000)]
    out = S.bucket_series(pts, 50)
    assert len(out) <= 60 and any(p["mean"] is None for p in out)
    assert S.bucket_series([], 10) == []


# ---- export -----------------------------------------------------------------------------------------------------------
def test_csv_empty_cells_privacy_and_formulas():
    r = rec("a", note="=1+1", callsign="N0SYN-A", position=M.position(31.9, 35.0, at=T, fix_time=T),
            metrics=(M.unavailable("snr", source="t"),))
    for kw, lat in (({}, ""), ({"include_positions": True}, "31.9000000"),
                    ({"include_positions": True, "allow_location": lambda c: False}, "")):
        text = labexport.to_csv([r], **kw)
        row = next(csv.DictReader(io.StringIO(text.split("\n", 1)[1])))
        assert (row["lat"], row["snr"], row["snr_kind"], row["rssi"], row["note"]) == (lat, "", "unavailable", "",
                                                                                      "'=1+1")
        if not lat:
            assert "31.9" not in text


def test_gpx_is_well_formed_and_skips_invalid():
    rs = labsynth.experiment(1)
    root = ET.fromstring(labexport.to_gpx(rs))
    ns = "{http://www.topografix.com/GPX/1/1}"
    drawn = root.findall(f".//{ns}trkpt")
    assert drawn and all(float(p.get("lat")) > 31 for p in drawn)
    assert root.findall(f".//{ns}wpt")
    assert "trkpt" not in labexport.to_gpx(rs, include_positions=False)
    ET.fromstring(labexport.to_gpx([]))


def test_preview_says_what_an_export_holds():
    rs = labsynth.experiment(1)
    assert labexport.preview(rs, include_positions=False)["with_coordinates"] == 0
    p = labexport.preview(rs, include_positions=True)
    assert p["with_coordinates"] > 0 and p["categories"] == ["SYNTHETIC"]


# ---- synthetic data and the field plan ----------------------------------------------------------------------------
def test_synthetic_data_is_deterministic_and_labelled():
    a, b = labsynth.experiment(5), labsynth.experiment(5)
    assert [r.to_json() for r in a] == [r.to_json() for r in b]
    assert {r.category for r in a} == {"SYNTHETIC"}
    assert any(r.position and r.position.validity == M.GPS_MISSING for r in a)
    assert any(r.position and r.position.validity == M.GPS_STALE for r in a)


def test_word_scoring():
    words = fieldplan.word_list(1, 5)
    assert words == fieldplan.word_list(1, 5) and len(set(words)) == 5
    assert len(set(fieldplan.WORDS)) == len(fieldplan.WORDS)
    s = fieldplan.score(["בַּיִת", "צפור", "מים"], ["בית", "ציפור"])
    assert (s["correct"], s["total"], s["rate"]["n"]) == (2, 3, 3)
    assert fieldplan.score(["מים"], ["שמים"])["correct"] == 0


def test_plan_covers_checkpoints_legs_directions_and_both_configurations():
    runs = fieldplan.plan()
    stops = 6 * 2 * 2                                                   # checkpoints, legs, configurations
    voice = [r for r in runs if r["traffic"] == "voice"]
    data = [r for r in runs if r["traffic"] == "data"]
    assert len(voice) == stops * 3 * 2 and len(data) == stops * 2       # every baseline and each direction
    assert [c for c, _m, _r in fieldplan.BASELINES] == ["imbe_4400", "codec2_3200", "codec2_1600"]
    assert not {r["codec"] for r in runs} & set(fieldplan.FUTURE_CANDIDATES)
    key = lambda r: (r["configuration"], r["leg"], r["checkpoint_km"], r["link"], r["codec"])
    assert len({key(r) for r in runs}) == len(runs)
    assert len({r["words_seed"] for r in voice}) == len(voice)
    # no baseline always goes first
    first = [voice[i]["codec"] for i in range(0, len(voice), 6)]
    assert {first.count(c) for c, _m, _r in fieldplan.BASELINES} == {stops // 3}
