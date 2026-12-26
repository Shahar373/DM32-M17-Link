# SPDX-License-Identifier: MIT
"""S6-8 / S8-25: the voice interval with few calls, and when "met" is said (HOST, SYNTHETIC, fixed seed)."""
import random

import pytest

from m17link.telemetry import labstats as L
from m17link.telemetry import measure as M


def beta(rng, p, rho):
    """Share of good frames of one call: calls fade as a whole, ``rho`` says how much."""
    s = 1 / rho - 1
    return rng.betavariate(p * s, (1 - p) * s)


def call(rng, p, rho):
    n = rng.randint(40, 250)
    q = beta(rng, p, rho)
    return min(n, max(0, round(rng.gauss(n * q, (n * q * (1 - q)) ** 0.5)))), n


@pytest.mark.parametrize("m", [2, 3, 5, 10, 20, 40, 100])
def test_the_interval_holds_the_true_value_about_as_often_as_it_says(m):
    for p in (0.95, 0.8, 0.5, 0.2):
        for rho in (0.05, 0.3):
            rng = random.Random(f"{m}-{p}-{rho}")
            hits = 0
            for _ in range(1500):
                c = L.clustered([call(rng, p, rho) for _ in range(m)])
                hits += c["lo"] <= p <= c["hi"]
            assert hits / 1500 >= 0.93, (m, p, rho, hits / 1500)


def test_one_call_says_almost_nothing():
    for k in (0, 100):
        c = L.clustered([(k, 100)])
        assert c["p"] == k / 100 and c["hi"] - c["lo"] >= 0.9


def records(calls, good):
    return [M.Record(event_id=f"v{i}", experiment_id="e", type="voice", utc=1000.0 + i, observer="B", link=M.A_TO_B,
                     source="s", category="SYNTHETIC",
                     metrics=(M.metric("frames_expected", 100, source="s"), M.metric("frames_received", good, source="s")))
            for i in range(calls)]


def state(calls, good):
    return L.ranges({5.0: records(calls, good)})["metrics"]["voice"]["points"][0]["state"]


@pytest.mark.parametrize("calls,perfect,failed,mixed", [
    (1, "insufficient", "insufficient", "insufficient"), (2, "insufficient", "insufficient", "insufficient"),
    (3, "insufficient", "insufficient", "insufficient"), (5, "insufficient", "not_met", "insufficient"),
    (10, "insufficient", "not_met", "not_met"), (20, "met", "not_met", "not_met"),
    (40, "met", "not_met", "not_met"), (100, "met", "not_met", "not_met")])
def test_verdicts(calls, perfect, failed, mixed):
    assert (state(calls, 100), state(calls, 0), state(calls, 50)) == (perfect, failed, mixed)


def test_what_was_observed_is_kept_apart_from_what_it_shows():
    point = L.ranges({5.0: records(5, 100)})["metrics"]["voice"]["points"][0]["stat"]
    assert point["p"] == 1.0 and point["lo"] < 0.8 and point["transmissions"] == 5
