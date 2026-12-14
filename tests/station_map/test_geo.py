# SPDX-License-Identifier: MIT
import math

import pytest

from m17link_station_map import geo


def test_vincenty_reference_flinders_buninyong():
    # Vincenty's classic test pair (Geoscience Australia): 54,972.271 m
    d = geo.distance_m(-37.95103342, 144.42486789, -37.65282114, 143.92649554)
    assert abs(d - 54972.271) < 0.01


def test_distance_symmetry_and_zero():
    assert geo.distance_m(31, 34, 31, 34) == 0.0
    a = geo.distance_m(31.1, 34.2, 32.3, 35.4)
    assert abs(a - geo.distance_m(32.3, 35.4, 31.1, 34.2)) < 1e-6


def test_antimeridian_short_way():
    d = geo.distance_m(0, 179.9, 0, -179.9)
    assert 22000 < d < 23000  # 0.2 degrees at the equator, not 359.8
    assert geo.bearing_deg(0, 179.9, 0, -179.9) == pytest.approx(90.0, abs=1e-6)


def test_near_antipodal_falls_back():
    d = geo.distance_m(0, 0, 0.5, 179.7)
    assert 19_900_000 < d < 20_100_000


def test_pole_bearing_undefined():
    assert geo.bearing_deg(90, 0, 10, 10) is None
    assert geo.bearing_deg(10, 10, -90, 0) is None
    assert geo.bearing_deg(10, 10, 10, 10) is None
    assert geo.distance_m(89.9999, 0, 89.9999, 180) < 30


def test_bearings_cardinal():
    assert geo.bearing_deg(0, 0, 1, 0) == pytest.approx(0.0)
    assert geo.bearing_deg(0, 0, 0, 1) == pytest.approx(90.0)
    assert geo.bearing_deg(0, 0, -1, 0) == pytest.approx(180.0)
    assert geo.bearing_deg(0, 0, 0, -1) == pytest.approx(270.0)


@pytest.mark.parametrize("args", [(91, 0, 0, 0), (0, 0, 0, 200), (math.nan, 0, 0, 0), ("1", 0, 0, 0),
                                  (None, 0, 0, 0), (True, 0, 0, 0)])
def test_invalid_input(args):
    with pytest.raises(geo.GeoError):
        geo.distance_m(*args)
    with pytest.raises(geo.GeoError):
        geo.bearing_deg(*args)


def test_dms():
    assert geo.format_dms(31.7767, -35.2345) == "31°46'36.1\"N 35°14'04.2\"W"
    assert geo.to_dms(-0.5, True) == "0°30'00.0\"S"  # sign kept for |x| < 1
    assert geo.to_dms(59.99999999, True) == "60°00'00.0\"N"


def test_simplify_keeps_endpoints_and_corners():
    pts = [(30.0, 34.0 + i * 1e-4) for i in range(50)] + [(30.0 + i * 1e-4, 34.0049) for i in range(1, 50)]
    keep = geo.simplify_track(pts, 1.0)
    assert keep[0] == 0 and keep[-1] == len(pts) - 1 and 49 in keep and len(keep) <= 5


def test_simplify_across_antimeridian():
    pts = [(10.0, 179.998), (10.0, 179.999), (10.0, -180.0), (10.0, -179.999)]
    assert geo.simplify_track(pts, 5.0) == [0, 3]


def test_maidenhead():
    assert geo.maidenhead(0.0, 0.0, 2) == "JJ00"
    assert geo.maidenhead(-34.91, -56.21166) == "GF15vc"
