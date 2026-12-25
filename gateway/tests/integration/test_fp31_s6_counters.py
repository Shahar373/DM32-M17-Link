# SPDX-License-Identifier: MIT
"""S6-5: a running total is not one new error per observation (HOST, SYNTHETIC). Before the fix one failure followed
by 289 unchanged readings was 290 events."""
from m17link.telemetry import counterdelta
from m17link.telemetry import measure as M
from test_fp31_s6_lab_api import app_for

EXP = "c1"


def rec(n, value, *, utc=None, source="rsp1b", session="s1", device=None, basis="cumulative", why="x"):
    m = M.unavailable("crc_fail", source=source, why=why) if value is None else \
        M.metric("crc_fail", value, source=source, basis=basis)
    return M.Record(event_id=f"{source}:{session}:{n}", experiment_id=EXP, type="sample",
                    utc=1000.0 + n if utc is None else utc, observer="SDR", source=source, mono_boot=session,
                    device_id=device, category="SYNTHETIC", metrics=(m,))


def deltas(records):
    return [r.value("crc_fail") for r in counterdelta.as_deltas(records)]


def test_first_reading_unchanged_increase_and_missing():
    assert deltas([rec(1, 1), rec(2, 1), rec(3, 4), rec(4, None), rec(5, 6), rec(6, 6)]) == [None, 0, 3, None, 2, 0]
    first = counterdelta.as_deltas([rec(1, 1)])[0].get("crc_fail")
    assert first.kind == M.UNAVAILABLE and "earlier reading" in first.why


def test_reset_session_device_and_source_each_start_again():
    assert deltas([rec(1, 9), rec(2, 2), rec(3, 3)]) == [None, None, 1]                      # reset
    assert deltas([rec(1, 5), rec(2, 7, session="s2"), rec(3, 8, session="s2")]) == [None, None, 1]      # reboot
    assert deltas([rec(1, 5), rec(2, 9, device="other"), rec(3, 6)]) == [None, None, 1]
    assert deltas([rec(1, 5), rec(2, 2, source="replay"), rec(3, 6), rec(4, 3, source="replay")]) == [None, None, 1, 1]


def test_wrap_only_when_the_width_is_known():
    w = "cumulative:16"
    assert deltas([rec(1, 65530, basis=w), rec(2, 4, basis=w)]) == [None, 10]
    assert deltas([rec(1, 300, basis=w), rec(2, 4, basis=w)]) == [None, None]                # far from the end: reset
    assert deltas([rec(1, 65530), rec(2, 4)]) == [None, None]


def test_order_of_arrival_and_duplicates_do_not_matter():
    a, b, c = rec(1, 1), rec(2, 3), rec(3, 4)
    assert deltas([c, a, b]) == [1, None, 2]
    again = rec(9, 3, utc=b.utc)                                  # the same observation under another id
    assert sum(v or 0 for v in deltas([a, b, again, c])) == 3


def test_a_count_per_reading_is_left_alone_and_an_old_sdr_total_is_recognised():
    per = [rec(n, 2, source="field", basis=None) for n in range(3)]
    assert deltas(per) == [2, 2, 2]
    assert deltas([rec(1, 1, basis=None), rec(2, 1, basis=None)]) == [None, 0]


def test_one_failure_read_290_times_is_one_event(tmp_path):
    c = app_for(tmp_path)
    c.service.create({"name": EXP})
    exp = c.service.store.list()[0]["id"]
    docs = [{**rec(n, 0 if n < 10 else 1).to_dict(), "experiment_id": exp} for n in range(300)]
    assert c.service.ingest(exp, docs)["added"] == 300
    ev = c.service.events(exp, limit=5000)["events"]
    assert [(e["type"], e["count"]) for e in ev] == [("crc_fail", 1)]
    late = c.service.events(exp, since=1100.0)["events"]           # a window keeps the baseline before it
    assert late == []
    assert c.service.ingest(exp, docs)["added"] == 0 and len(c.service.events(exp)["events"]) == 1


def test_a_replay_is_not_counted_beside_the_live_receiver(tmp_path):
    c = app_for(tmp_path)
    c.service.create({"name": EXP})
    exp = c.service.store.list()[0]["id"]
    docs = [{**rec(n, n, source=s).to_dict(), "experiment_id": exp} for s in ("rsp1b", "replay") for n in range(1, 4)]
    c.service.ingest(exp, docs)
    out = c.service.events(exp)
    assert out["replay_not_counted"] and {e["source"] for e in out["events"]} == {"rsp1b"}
    assert sum(e["count"] for e in out["events"]) == 2
