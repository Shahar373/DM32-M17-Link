# SPDX-License-Identifier: MIT
"""S6-9: no import may put a record into an experiment that later breaks it, and a refusal names the record and field
in Hebrew (HOST, SYNTHETIC). Before the fix NaN or text ``fix_time``, a list ``message_key`` and a huge ``utc`` were
accepted, and summary, map, replay and export then failed."""
import json
import sqlite3

import pytest

from m17link.telemetry import measure as M
from m17link.telemetry import reconcile
from m17link_vgw.lab import LabError
from test_fp31_s6_lab_api import A, EXP, app_for

NAN, INF = float("nan"), float("inf")


def good(event="ok-1", **kw):
    d = {"schema": M.SCHEMA, "version": 1, "event_id": event, "experiment_id": EXP, "type": "sample", "utc": 1000.0,
         "observer": "A", "link": "b_to_a", "source": "test", "category": "SYNTHETIC",
         "position": {"validity": "valid", "lat": 31.9, "lon": 35.0, "fix_time": 999.0, "age_s": 1.0},
         "metrics": [{"name": "frame_loss", "value": 0.1, "kind": "measured", "source": "test"}]}
    d.update(kw)
    return d


def pos(**kw):
    return {**good()["position"], **kw}


def met(**kw):
    return [{**good()["metrics"][0], **kw}]


BAD = {
    "utc nan": good(utc=NAN), "utc inf": good(utc=INF), "utc text": good(utc="1000"), "utc huge": good(utc=1e300),
    "utc huge int": good(utc=10 ** 400), "utc negative": good(utc=-5), "utc bool": good(utc=True),
    "utc list": good(utc=[1]),
    "fix_time nan": good(position=pos(fix_time=NAN)), "fix_time text": good(position=pos(fix_time="12:00")),
    "fix_time huge": good(position=pos(fix_time=1e200)), "fix_time list": good(position=pos(fix_time=[1])),
    "lat nan": good(position=pos(lat=NAN)), "lon text": good(position=pos(lon="35")),
    "lat range": good(position=pos(lat=91)), "position list": good(position=[31.9, 35.0]),
    "metric nan": good(metrics=met(value=NAN)), "metric inf": good(metrics=met(value=INF)),
    "metric huge int": good(metrics=met(value=10 ** 400)), "metric text": good(metrics=met(value="1")),
    "metric range": good(metrics=met(value=7.0)), "measured_at text": good(metrics=met(measured_at="now")),
    "metric source list": good(metrics=met(source=["x"])), "metric why dict": good(metrics=met(why={"a": 1})),
    "metrics not list": good(metrics={"a": 1}), "metric not object": good(metrics=["x"]),
    "message_key list": good(type="message", delivery={"message_key": ["a"], "state": "ACKNOWLEDGED"}),
    "latency nan": good(type="message", delivery={"message_key": "k", "state": "ACKNOWLEDGED", "latency_s": NAN}),
    "delivery text": good(type="message", delivery="ACKNOWLEDGED"),
    "seq negative": good(tx_seq=-1), "seq float": good(tx_seq=1.5), "seq huge": good(tx_seq=2 ** 80),
    "seq text": good(tx_seq="7"), "mono huge": good(mono_ns=2 ** 80, mono_boot="b"),
    "note dict": good(note={"deep": [[[1]]]}), "event_id list": good(event=["x"]), "tx_id int": good(tx_id=5),
    "heard text": good(heard="yes"), "version newer": good(version=2), "version zero": good(version=0),
    "version text": good(version="1"), "version bool": good(version=True), "schema": good(schema="other"),
    "not an object": ["a list"],
}


@pytest.mark.parametrize("name", sorted(BAD))
def test_a_bad_record_is_refused_with_only_one_kind_of_error(name):
    with pytest.raises(M.MeasurementError):
        M.from_dict(BAD[name])


def views(c):
    """Every read the page makes, all of which must still answer."""
    for path in ("summary", "map", "replay", "series?metric=frame_loss", "events", "report", "report.html",
                 "export.csv?include_positions=true", "export.gpx?include_positions=true", "export/preview"):
        r = c.get(f"{A}/experiments/{EXP}/{path}")
        assert r.status_code in (200, 404) and (r.status_code == 200 or path.startswith("export")), (path, r.text[:300])


def test_a_bad_import_changes_nothing_and_says_which_record_and_field_in_hebrew(tmp_path):
    c = app_for(tmp_path)
    assert c.post(f"{A}/demo", json={"seed": 1, "policy": "fixed"}).status_code == 201
    before = c.service.store.count(EXP)
    docs = [BAD[k] for k in sorted(BAD) if k != "not an object"]     # the route refuses that itself
    r = c.post(f"{A}/experiments/{EXP}/records", content=json.dumps({"records": docs}),   # JSON with NaN, as sent
               headers={"content-type": "application/json"})
    assert r.status_code in (200, 201), r.text
    out = r.json()
    assert out["invalid"] == len(docs) and out["added"] == 0 and c.service.store.count(EXP) == before
    assert out["errors"] and all("רשומה" in e["message"] for e in out["errors"])
    one = c.service.ingest(EXP, [good("x", utc="soon")])["errors"][0]
    assert one["index"] == 0 and one["field"] == "utc" and "שדה utc" in one["message"]
    deep = c.service.ingest(EXP, [good("y", position=pos(fix_time="later"))])["errors"][0]
    assert deep["field"] == "position.fix_time" and "position.fix_time" in deep["message"]
    views(c)


def test_a_good_record_beside_bad_ones_is_still_taken(tmp_path):
    c = app_for(tmp_path)
    c.post(f"{A}/demo", json={"seed": 1, "policy": "fixed"})
    out = c.service.ingest(EXP, [BAD["utc huge"], good("kept"), BAD["message_key list"]])
    assert out["added"] == 1 and out["invalid"] == 2
    views(c)


def test_a_record_already_stored_that_cannot_be_read_does_not_break_the_experiment(tmp_path):
    c = app_for(tmp_path)
    c.post(f"{A}/demo", json={"seed": 1, "policy": "fixed"})
    c.service.ingest(EXP, [good("poison")])
    db = sqlite3.connect(tmp_path / "lab.sqlite3")          # as an older version could have written it
    cols = [r[1] for r in db.execute("PRAGMA table_info(records)")]
    body = next(n for n in cols if n in ("doc", "body", "json", "record"))
    row = db.execute(f"SELECT rowid, {body} FROM records WHERE {body} LIKE '%\"poison\"%'").fetchone()
    doc = json.loads(row[1])
    doc["position"]["fix_time"] = "yesterday"
    db.execute(f"UPDATE records SET {body}=? WHERE rowid=?", (json.dumps(doc), row[0]))
    db.commit()
    db.close()
    views(c)
    assert any("אינן קריאות" in w for w in c.get(f"{A}/experiments/{EXP}/report").json()["warnings"])


def test_a_live_position_with_nonsense_time_is_not_a_fix():
    for t in (NAN, "12:00", 1e300):
        p = M.position(31.9, 35.0, at=1000.0, fix_time=t)
        assert p.validity == M.GPS_INVALID and p.lat is None


def test_experiment_meta_and_a_field_sheet_are_checked_too(tmp_path):
    c = app_for(tmp_path)
    for bad in ("soon", float("inf"), float("nan"), [1], 10 ** 400):
        with pytest.raises(LabError) as e:
            c.service.create({"name": "e1", "clock_offset_s": bad})
        assert "clock_offset_s" in e.value.detail
    assert c.service.store.list() == []
    head = "utc,event,observer,direction,traffic,mode,seq\n"
    rows = ("9999-01-01T00:00:00Z,sent,A,a_to_b,voice,hd,1\n"
            "2026-05-01T10:00:00Z,sent,A,a_to_b,voice,hd," + "9" * 40 + "\n")
    records, errors = reconcile.parse_sheet(head + rows, "e1")
    assert not records and [e["line"] for e in errors] == [2, 3]
    assert all("שורה" in e["message"] for e in errors)
