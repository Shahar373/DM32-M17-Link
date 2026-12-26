# SPDX-License-Identifier: MIT
"""S6-7 / S8-27: how much is known about another log's clock (HOST, SYNTHETIC)."""
from m17link.telemetry import measure as M
from m17link.telemetry import reconcile as R

T = 1_800_000_000.0


def att(i, t, traffic="voice", tx=None):
    return M.Record(event_id=f"a{i}", experiment_id="e", type="attempt", utc=T + t, observer="A", link=M.A_TO_B,
                    source="a-log", category="SYNTHETIC", traffic=traffic, tx_id=tx)


def voice(i, t):
    return M.Record(event_id=f"v{i}", experiment_id="e", type="voice", utc=T + t, observer="B", link=M.A_TO_B,
                    source="b-log", category="SYNTHETIC")


def msg(i, t, tx):
    return M.Record(event_id=f"m{i}", experiment_id="e", type="message", utc=T + t, observer="B", link=M.A_TO_B,
                    source="b-log", category="SYNTHETIC", tx_id=tx, delivery=M.Delivery(tx, "RECEIVED"))


CALLS = [att(i, 30 * i) for i in range(10)]
HEARD = [voice(i, 30 * i + 0.2) for i in (1, 3, 5)]


def run(extra, records=None):
    out = R.reconcile(records if records is not None else CALLS + HEARD + extra)
    credited = [round((x.t - T) / 30) for x in out["transmissions"] if x.traffic == "voice" and x.observations]
    return out["clocks"].get("B|b-log"), credited


def messages(*delays, start=500):
    return [r for n, d in enumerate(delays)
            for r in (att(f"m{n}", start + 40 * n, "message", f"k{n}"), msg(n, start + 40 * n + d, f"k{n}"))]


def test_one_late_message_sets_no_clock():
    clock, credited = run(messages(30.0))
    assert credited == [1, 3, 5]
    assert clock["basis"] == "insufficient" and clock["offset_s"] is None and clock["uncertainty_s"] is None


def test_two_messages_are_not_yet_an_estimate():
    clock, credited = run(messages(30.0, 0.4))
    assert clock["basis"] == "insufficient" and credited == [1, 3, 5]


def test_an_estimate_needs_agreement_and_never_claims_no_uncertainty():
    clock, _ = run(messages(40.0, 40.0, 40.0, 40.0))
    assert clock["basis"] == "estimated" and clock["offset_s"] == 40.0 and clock["uncertainty_s"] >= 1.0


def test_delayed_messages_do_not_move_an_agreed_clock():
    clock, credited = run(messages(0.3, 0.4, 0.3, 95.0, 30.0))
    assert abs(clock["offset_s"] - 0.3) < 0.2 and credited == [1, 3, 5]


def test_messages_that_disagree_give_no_estimate():
    clock, credited = run(messages(2.0, 20.0, 45.0, 80.0))
    assert clock["basis"] == "insufficient" and credited == [1, 3, 5]


def test_a_reception_before_its_sending_proves_the_clock_is_off_and_time_is_not_used():
    clock, credited = run(messages(-40.0))
    assert clock["basis"] == "insufficient" and clock["suspect"] and credited == []


def test_two_that_agree_on_a_large_offset_stop_matching_by_time():
    clock, credited = run(messages(40.0, 40.5))
    assert clock["suspect"] and credited == []


def test_a_clock_that_stepped_during_the_experiment_is_not_estimated():
    clock, credited = run(messages(60.0, 60.0, 60.0, 60.0, 0.0))
    assert clock["basis"] == "insufficient" and clock["suspect"] and credited == []


def test_no_anchor_is_said_to_be_unverified():
    clock, credited = run([])
    assert clock == {"basis": "unverified", "offset_s": None, "uncertainty_s": None, "anchors": 0}
    assert credited == [1, 3, 5]


def test_uncertainty_wider_than_the_spacing_is_ambiguous():
    calls = [att(i, 4 * i) for i in range(10)]
    anchors = messages(40.0, 43.0, 41.0, 39.0, start=500)
    out = R.reconcile(calls + anchors + [voice(1, 40 + 12.2)])
    assert out["clocks"]["B|b-log"]["uncertainty_s"] > 2
    assert not [x for x in out["transmissions"] if x.traffic == "voice" and x.observations and x.declared]
    assert out["ambiguous_entries"] >= 1
