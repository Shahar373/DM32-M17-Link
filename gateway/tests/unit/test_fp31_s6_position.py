# SPDX-License-Identifier: MIT
"""FP3.1 S6: position association accuracy on SYNTHETIC routes. The property that matters: whenever a position is
given, the true position is within the reported uncertainty; when that cannot be promised, none is given."""
import math
import random

import pytest

from m17link.telemetry import measure as M
from m17link.telemetry import posassoc as P
from m17link.telemetry.geo import distance_m

LAT, LON = 31.9, 35.0
M_LON = P.M_PER_DEG * math.cos(math.radians(LAT))


def at(x, y):
    return LAT + y / P.M_PER_DEG, LON + x / M_LON


def route(kind: str, seed: int = 1, seconds: int = 900) -> list:
    """True (x, y) metres, one per second. Speeds stay inside the profile of the same name."""
    rnd = random.Random(seed)
    x = y = 0.0
    heading = 0.3
    out = []
    for t in range(seconds):
        if kind == "walking":
            v = rnd.uniform(0.8, 1.8)
            heading += rnd.uniform(-0.3, 0.3)
        elif kind == "urban":                       # 0..70 km/h, stops at lights, right-angle turns
            v = 0.0 if (t // 90) % 4 == 3 else rnd.uniform(6, 19)
            if t % 45 == 0:
                heading += rnd.choice((-1, 1)) * math.pi / 2
        elif kind == "highway":                     # 90..115 km/h, gentle bends
            v = rnd.uniform(25, 32)
            heading += rnd.uniform(-0.01, 0.01)
        else:
            v = 0.0
        x, y = x + v * math.cos(heading), y + v * math.sin(heading)
        out.append((x, y))
    return out


def fixes(truth, every: int, noise: float, seed: int = 2, gap=(None, None)):
    rnd = random.Random(seed)
    out = []
    for t in range(0, len(truth), every):
        if gap[0] is not None and gap[0] <= t < gap[1]:
            continue
        a, d = rnd.uniform(0, 2 * math.pi), rnd.uniform(0, noise)
        lat, lon = at(truth[t][0] + d * math.cos(a), truth[t][1] + d * math.sin(a))
        out.append(P.Fix(float(t), lat, lon, noise or 1.0))
    return out


@pytest.mark.parametrize("kind", ["stationary", "walking", "urban", "highway"])
@pytest.mark.parametrize("every", [1, 5, 30, 60])
def test_truth_is_always_inside_the_reported_uncertainty(kind, every):
    truth = route(kind)
    fx = fixes(truth, every, 10.0)
    pol = P.Policy(profile=kind, max_uncertainty_m=300, clock_uncertainty_s=1.0)
    located = 0
    for t in range(3, len(truth) - 3, 7):
        skew = random.Random(t).uniform(-1.0, 1.0)          # the measuring clock is off by up to the declared second
        got = P.associate(t + skew, fx, pol)
        if got.cls == P.UNLOCATED:
            assert got.lat is None and got.reason
            continue
        located += 1
        tlat, tlon = at(*truth[t])
        assert got.uncertainty_m <= 300
        assert distance_m(tlat, tlon, got.lat, got.lon) <= got.uncertainty_m + 1.0, (kind, every, t, got)
    if kind in ("stationary", "walking") or every <= 5:
        assert located > 50                                  # and it does locate where it can


def test_highway_with_one_fix_a_minute_places_only_what_it_can():
    truth = route("highway")
    pol = P.Policy(profile="highway", max_uncertainty_m=100)
    fx = fixes(truth, 60, 5.0)
    mid = P.associate(30.0, fx, pol)                         # 30 s from both fixes: 1 km of travel each way
    assert mid.cls == P.UNLOCATED and mid.reason == "too_uncertain" and mid.lat is None
    one = P.associate(60.0, fx[:1], pol)                     # the old 60 s window would have drawn this 1.5-2 km off
    assert one.cls == P.UNLOCATED


def test_classes():
    a, b = P.Fix(100.0, *at(0, 0), accuracy_m=5), P.Fix(110.0, *at(100, 0), accuracy_m=5)
    pol = P.Policy(profile="urban", max_uncertainty_m=150, clock_uncertainty_s=0)
    assert P.associate(100.5, [a, b], pol).cls == P.OBSERVED
    mid = P.associate(105.0, [a, b], pol)
    assert mid.cls == P.INTERPOLATED and mid.lon == pytest.approx(at(50, 0)[1])
    after = P.associate(114.0, [a, b], pol)
    assert after.cls == P.ESTIMATED and after.lon == pytest.approx(b.lon) and after.uncertainty_m == 5 + 22 * 4
    assert P.associate(400.0, [a, b], pol).reason == "too_far_in_time"
    assert P.associate(105.0, [], pol).reason == "no_fixes"


def test_no_interpolation_across_a_long_gps_gap():
    a, b = P.Fix(0.0, *at(0, 0), accuracy_m=5), P.Fix(600.0, *at(100, 0), accuracy_m=5)
    pol = P.Policy(profile="walking", max_uncertainty_m=5000)
    assert P.associate(300.0, [a, b], pol).cls == P.UNLOCATED


def test_clock_offset_drift_unknown_accuracy_and_overspeed():
    a, b = P.Fix(0.0, *at(0, 0)), P.Fix(10.0, *at(600, 0))              # 216 km/h, no accuracy stated
    got = P.associate(5.0, [a, b], P.Policy(profile="urban", max_uncertainty_m=1000))
    assert got.accuracy_assumed and got.profile_exceeded and got.uncertainty_m > 100
    fx = [P.Fix(1000.0, *at(0, 0), accuracy_m=5)]
    pol = P.Policy(profile="urban", clock_offset_s=30.0, clock_uncertainty_s=0, drift_ppm=100)
    fresh = P.associate(970.0, fx, pol)
    assert fresh.cls == P.OBSERVED and fresh.uncertainty_m == 5
    assert P.associate(970.0, fx, pol, since_sync_s=10_000).uncertainty_m == 5 + 22 * 1


def test_track_uses_only_valid_fixes_with_a_known_age():
    pos = M.position(31.9, 35.0, at=10, fix_time=8, accuracy_m=5)
    typed = M.position(31.9, 35.0, at=10)                                  # age unknown
    rows = [(10, pos), (11, typed), (12, M.Position(M.GPS_MISSING)), (13, None)]
    assert [f.t for f in P.track(rows, P.Policy())] == [8]
    assert [f.t for f in P.track(rows, P.Policy(unknown_age_s=30))] == [8, 11]
    with pytest.raises(ValueError):
        P.Policy(profile="rocket")
