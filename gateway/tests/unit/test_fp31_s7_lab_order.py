# SPDX-License-Identifier: MIT
"""S8-70 and the lab part of S8-72, written by S7 in S6's place (HOST, SYNTHETIC)."""
import itertools

import pytest
from m17link.telemetry import labexport, labstats
from m17link.telemetry import measure as M
from m17link.telemetry import reconcile as R
from test_fp31_s6_clocks import CALLS, HEARD, T, att, messages, msg, run


def call(i, src, ok=60, tx=None, frames=True, span=100, **kw):
    m = (M.metric("frames_expected", span, source=src, kind=M.DERIVED), M.metric("frames_received", ok, source=src)) if frames else ()
    return M.Record(event_id=f"{src}:{i}", experiment_id="e", type="voice", utc=1000.0 + 60 * i, observer="B", link=M.A_TO_B, source=src,
                    category=kw.pop("category", "SYNTHETIC"), tx_id=tx, metrics=m, **kw)


def test_the_order_of_two_logs_of_one_receiver_decides_nothing():
    logs = [[call(i, "counted", 60, f"t{i}") for i in range(30)], [call(i, "a-bare", 0, f"t{i}", frames=False) for i in range(30)],
            [call(i, "other", 99, f"t{i}") for i in range(30)]]
    for order in itertools.permutations(logs):
        d = labstats.frame_delivery(sum(order, []))
        assert (d["p"], d["transmissions"], d["without_count"]) == (0.6, 30, 0), d


def test_one_transmission_in_two_logs_counts_once_and_without_an_id_twice():
    assert labstats.frame_delivery([call(1, "x", 50, "t"), call(1, "y", 50, "t")])["transmissions"] == 1
    assert labstats.frame_delivery([call(1, "x", 50), call(1, "y", 50)])["transmissions"] == 2


def test_a_long_transmission_does_not_pass_for_many():
    """Kish: one call of 1000 frames beside nine of 10 is about one observation, not ten."""
    d = labstats.clustered([(900, 1000)] + [(9, 10)] * 9)
    assert d["transmissions"] == 10 and d["n_effective"] < 1.3
    assert labstats.clustered([(90, 100)] * 10)["n_effective"] == 10


@pytest.mark.parametrize("heard", [0, 1, 2])
def test_a_message_tried_three_times_sets_no_clock(heard):
    """Which try was heard is not known. The clock is exact here; before, hearing the first try made it 19.7 s wrong, within 1.0 s."""
    extra = [r for k in range(5) for r in [att(f"r{k}{n}", 500 + 120 * k + 10 * n, "message", f"q{k}") for n in range(3)]
             + [msg(k, 500 + 120 * k + 10 * heard + 0.3, f"q{k}")]]
    clock, credited = run(extra)
    assert clock["offset_s"] is None and credited == [1, 3, 5]


def test_tries_in_the_same_second_still_say_something():
    extra = [r for k in range(4) for r in (att(f"r{k}a", 500 + 60 * k, "message", f"q{k}"), att(f"r{k}b", 500.4 + 60 * k, "message", f"q{k}"),
                                           msg(k, 540.6 + 60 * k, f"q{k}"))]
    assert abs(run(extra)[0]["offset_s"] - 40) < 1


def test_a_minority_that_agrees_sets_no_clock_and_blames_none():
    """Three of seven agree on 10 s, two came earlier: seven different delays, not a clock that stepped."""
    clock, credited = run(messages(1.0, 2.0, 9.0, 10.0, 11.0, 40.0, 60.0))
    assert clock["basis"] == "insufficient" and not clock["suspect"] and credited == [1, 3, 5]


@pytest.mark.parametrize("delay, outcome", [(0.3, R.NOT_RECEIVED), (-40.0, R.UNKNOWN)], ids=["clock-in-order", "clock-suspect"])
def test_a_log_whose_clock_is_suspect_proves_no_loss(delay, outcome):
    """"Nothing heard while the log ran" counts only when it is known when the log ran."""
    log = [M.Record(event_id=n, experiment_id="e", type="marker", utc=T + t, observer="B", source="b-log", category="SYNTHETIC", note=n)
           for n, t in ((R.LOG_START, -100), (R.LOG_STOP, 2000))]
    out = R.reconcile(CALLS + messages(delay) + log)
    assert {x.outcome for x in out["transmissions"] if x.traffic == "voice"} == {outcome}


def test_a_track_of_real_and_made_up_points_says_so():
    rows = [M.Record(event_id=f"p{i}", experiment_id="e", type="position", utc=1000.0 + i, observer="B", callsign="N0SYN", source="s", category=c,
                     position=M.position(32.0 + i / 1000, 35.0, at=1000.0 + i, fix_time=1000.0 + i, accuracy_m=5.0, source="gps"))
            for i, c in enumerate(("HARDWARE", "SYNTHETIC"))]
    assert "[SYNTHETIC]" in labexport.to_gpx(rows).split("<trk>")[1].split("</name>")[0]
    assert "[SYNTHETIC]" not in labexport.to_gpx(rows[:1])
