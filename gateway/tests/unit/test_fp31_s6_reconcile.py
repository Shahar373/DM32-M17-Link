# SPDX-License-Identifier: MIT
"""FP3.1 S6: reconciling several logs of one experiment, the field sheet, the report and the S5 import (SYNTHETIC)."""
import pytest

from m17link.telemetry import labsynth, report, s5import
from m17link.telemetry import measure as M
from m17link.telemetry import reconcile as R

T = 1_800_000_000.0
_n = [0]


def rec(type_, t, observer, link=M.A_TO_B, **kw):
    _n[0] += 1
    kw.setdefault("source", f"log-{observer}")
    return M.Record(event_id=f"e{_n[0]}", experiment_id="x", type=type_, utc=T + t, observer=observer, link=link,
                    category="SYNTHETIC", **kw)


def sent(t, **kw):
    return rec("attempt", t, "A", traffic="voice", **kw)


def heard(t, who="B", **kw):
    return rec("voice", t, who, **kw)


def log(who, start=-10, stop=10_000):
    return [rec("marker", start, who, M.UNKNOWN_LINK, note="log start"),
            rec("marker", stop, who, M.UNKNOWN_LINK, note="log stop")]


def one(records, **settings):
    out = R.reconcile(records, R.Settings(**settings) if settings else None)
    return out, out["transmissions"], out["counts"].get(M.A_TO_B, {}).get("voice")


def test_missed_received_and_unknown():
    _, tx, c = one([sent(0, tx_seq=1), heard(0.5, tx_seq=1), sent(100, tx_seq=2), *log("B", -10, 200),
                    sent(500, tx_seq=3)])
    assert [t.outcome for t in tx] == ["received", "not_received", "unknown"]
    assert [t.basis for t in tx] == ["peer_log", "log_coverage", "no_log"]
    assert (c["received"], c["not_received"], c["unknown"]) == (1, 1, 1)


def test_the_same_transmission_at_several_receivers_is_counted_once():
    _, tx, c = one([sent(0), heard(0.4), heard(0.6, "SDR"), heard(0.5, "B", source="vgw-events"), heard(0.4)])
    assert len(tx) == 1 and c["sent_declared"] == 1 and c["received"] == 1 and c["duplicate_observations"] == 1
    assert tx[0].observers() == ["B", "SDR"]


def test_the_sdr_alone_is_not_delivery():
    _, tx, c = one([sent(0), heard(0.2, "SDR")])
    assert tx[0].outcome == "unknown" and c["sdr_only"] == 1 and c["received"] == 0


def test_reboot_and_sequence_wrap():
    records = [sent(0, tx_seq=255, tx_boot="b1"), sent(20, tx_seq=0, tx_boot="b1"),
               sent(1000, tx_seq=0, tx_boot="b2"),                              # the radio restarted
               heard(0.3, tx_seq=255), heard(20.3, tx_seq=0), heard(1000.3, tx_seq=0)]
    _, tx, c = one(records)
    assert c["received"] == 3 and c["undeclared"] == 0 and all(len(t.observations) == 1 for t in tx)


def test_ambiguity_is_never_resolved_by_guessing():
    out, tx, c = one([sent(0), sent(1), heard(0.5), *log("B")])
    assert out["ambiguous_entries"] == 1
    assert [(t.outcome, t.basis) for t in tx] == [("unknown", "ambiguous_match")] * 2
    assert c["received"] == 0 and c["not_received"] == 0


def test_heard_but_never_declared():
    _, tx, c = one([heard(0, tx_seq=7), heard(0.2, "SDR"), heard(60)])
    assert c["undeclared"] == 2 and c["sent_declared"] == 0 and all(not t.declared for t in tx)


def test_clock_offset_is_estimated_from_ids_and_applied_to_the_rest():
    records = []
    for i in range(4):                                  # B's clock is 40 s ahead
        records += [sent(i * 60, tx_id=f"m{i}"), heard(i * 60 + 40, tx_id=f"m{i}")]
    records += [sent(600), heard(640.4)]
    out, _, c = one(records)
    assert out["clocks"]["B|log-B"]["offset_s"] == pytest.approx(40, abs=0.01)
    assert c["received"] == 5 and c["undeclared"] == 0


def test_clock_drift():
    records = []
    for i in range(10):                                 # 1000 ppm: exaggerated, to see it is removed
        t = i * 300
        records += [sent(t, tx_id=f"m{i}"), heard(t + 5 + t * 0.001, tx_id=f"m{i}")]
    out, _, _ = one(records)
    assert out["clocks"]["B|log-B"]["drift_ppm"] == pytest.approx(1000, rel=0.05)


def test_declared_clock_overrides_and_window_holds():
    _, _, c = one([sent(0), heard(40)])
    assert c["declared_received"] == 0 and c["undeclared"] == 1            # without evidence, 40 s apart is not one
    _, _, c = one([sent(0), heard(40)], clocks={"B|log-B": {"offset_s": 40.0, "uncertainty_s": 0.5}})
    assert c["received"] == 1 and c["undeclared"] == 0


def test_delayed_acknowledgement_and_conflict():
    msg = [rec("attempt", 0, "A", traffic="message", tx_id="k"),
           rec("message", 95, "A", delivery=M.Delivery("k", "ACKNOWLEDGED", 95.0)),
           rec("attempt", 1, "B", traffic="message", tx_id="k", heard=False)]
    _, tx, _ = one(msg)
    assert tx[0].outcome == "received" and tx[0].basis == "acknowledgement" and tx[0].ack_delay_s == 95.0
    assert tx[0].conflict and len(tx) == 1
    _, tx, _ = one([rec("attempt", 0, "A", traffic="message", tx_id="k"),
                    rec("message", 1, "A", delivery=M.Delivery("k", "TRANSMITTED"))])
    assert tx[0].outcome == "unknown"                                       # sent is not delivered


def test_field_sheet():
    text = "\ufeff" + "\n".join([
        ",".join(R.SHEET_COLUMNS),
        "2027-01-10T10:00:00Z,A,,,log_start,,,,,,",
        "2027-01-10T10:00:05Z,,a_to_b,voice,sent,1,,imbe,,,",
        "2027-01-10T10:00:06Z,,a_to_b,voice,heard,1,,imbe,17,20,clear",
        "2027-01-10T10:01:00Z,,a_to_b,voice,sent,2,,c2_1600,,,",
        "2027-01-10T10:01:01Z,,a_to_b,voice,not_heard,2,,c2_1600,,,",
        "2027-01-10T10:02:00,,a_to_b,voice,sent,3,,imbe,,,",                  # no time zone
        "2027-01-10T10:03:00Z,,a_to_b,voice,heard,4,,imbe,21,20,"])
    records, errors = R.parse_sheet(text, "x")
    assert [e["line"] for e in errors] == [7, 8] and len(records) == 5
    out, tx, c = one(records)
    assert [t.outcome for t in tx] == ["received", "not_received"] and c["undeclared"] == 0
    assert {r.codec for r in records if r.codec} == {"imbe_4400", "codec2_1600"}
    rep = report.build({"id": "x", "meta": {}}, records, ranges={"metrics": {}, "field_evidence": False},
                       location={})
    assert rep["voice"][M.A_TO_B]["words"]["n"] == 20
    assert rep["counts"][M.A_TO_B]["voice"]["rate"]["p"] == 0.5
    assert R.parse_sheet("a,b\n1,2", "x")[1]


def test_words_only_from_a_listener():
    with pytest.raises(M.MeasurementError):
        M.metric("words_correct", 5, source="whisper")


def test_report_gives_no_rate_without_declared_attempts_and_never_a_maximum_range():
    rep = report.build({"id": "x", "meta": {}}, [heard(0), heard(60)],
                       ranges={"metrics": {}, "field_evidence": False}, location={})
    assert rep["counts"][M.A_TO_B]["voice"]["rate"] is None
    pt = lambda km, s: {"km": km, "state": s}
    open_ = report.limit_sentence("voice", {"farthest_met_km": 5, "points": [pt(1, "met"), pt(5, "met")]})
    assert "גבול לא נמצא" in open_
    bounded = report.limit_sentence("voice", {"farthest_met_km": 5, "points": [pt(5, "met"), pt(10, "not_met")]})
    assert "לא עמד ב־10" in bounded
    assert "לא נקבע" in report.limit_sentence("voice", {"farthest_met_km": None, "points": [pt(1, "insufficient")]})
    html = report.to_html({**rep, "meta": {"name": "<script>x</script>"}, "ranges": {"field_evidence": False}})
    assert "<script" not in html and 'dir="rtl"' in html and "מקסימלי" not in html


def test_synthetic_experiment_reconciles():
    out = R.reconcile(labsynth.experiment(3, experiment_id="s"))
    c = out["counts"][M.A_TO_B]["voice"]
    assert c["sent_declared"] == 40 and c["received"] + c["not_received"] + c["unknown"] == 40
    assert c["undeclared"] == 0 and out["ambiguous_entries"] == 0
    m = out["counts"][M.A_TO_B]["message"]
    assert m["sent_declared"] == 40 and m["not_received"] > 0 and m["declared_received"] == m["acknowledged"]


SYSTEM = """scenario,algorithm,conversations,usable,frames_right,changes_per_min
s1,fixed HD,10,0.5,0.7,0
s1,fixed Codec2 1600,10,0.6,0.8,0
s1,B directional,10,0.7,0.8,1.5
s1,something new,10,nan,x,0
"""
DELIVERY = """scenario,kind,direction,how,messages,delivered,confirmed,seconds_median
s1,text,AB,fp3,100,0.9,0.8,2.0
"""


def test_research_import_keeps_simulation_apart(tmp_path):
    (tmp_path / "system.csv").write_text(SYSTEM)
    (tmp_path / "delivery.csv").write_text(DELIVERY)
    out = s5import.load(tmp_path, commit=s5import.PUBLISHED)
    assert out["provenance"] == "SIMULATED" and out["commit"] == s5import.PUBLISHED
    hd, c16, b, new = out["voice"]
    assert hd["available_in_radios"] and hd["availability_proxy"] == 0.5
    assert not c16["available_in_radios"] and "not M17 1600" in c16["label"]
    assert not b["available_in_radios"] and new["kind"] == "unknown" and new["availability_proxy"] is None
    assert out["text"][0]["link"] == M.A_TO_B
    (tmp_path / "system.csv").write_text("a,b\n1,2\n")
    with pytest.raises(ValueError):
        s5import.load(tmp_path)
