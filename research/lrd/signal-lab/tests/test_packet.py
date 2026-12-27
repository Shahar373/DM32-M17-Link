# SPDX-License-Identifier: MIT
import json
import math
from pathlib import Path
import numpy as np
import pytest
from lrd import packet as P, text as T

CFG = Path(__file__).resolve().parents[1] / "configs"
M_PER_DEG = 40_075_017 / 360


@pytest.mark.parametrize("lat", [-90, -89.999999, -45.5, -1e-6, 0, 1e-6, 31.76831, 66.5, 89.999999, 90])
@pytest.mark.parametrize("lon", [-180, -179.999999, -0.000001, 0, 35.21371, 179.999999, 180])
def test_every_corner_of_the_earth(lat, lon):
    q = P.unpack_position(P.pack_position(P.Position(lat, lon)))
    assert abs(q["lat"] - lat) * M_PER_DEG < 1.25                         # 0.6 m, and one whole step at the pole itself
    d = (q["lon"] - lon + 180) % 360 - 180                                # +180 and -180 are one place
    assert abs(d) * M_PER_DEG * math.cos(math.radians(lat)) < .61


def test_random_places_and_fields():
    r = np.random.default_rng(1)
    for _ in range(3000):
        p = P.Position(r.uniform(-90, 90), r.uniform(-180, 180), int(r.integers(-500, 4600)), int(r.integers(0, 101)), r.uniform(0, 4000), int(r.integers(0, 32)), int(r.integers(0, 2)), bool(r.integers(0, 2)))
        b = P.pack_position(p)
        q = P.unpack_position(b)
        assert b.size == 72 and (q["kind"], q["urgent"], q["number"]) == (p.kind, p.urgent, p.number)
        assert abs(q["alt_m"] - p.alt_m) <= 5 and abs(q["battery"] - p.battery) <= 9
        assert q["fix_age"][0] <= p.age_s and (q["fix_age"][1] is None or p.age_s < q["fix_age"][1])


@pytest.mark.parametrize("lat,lon", [(90.0001, 0), (-90.0001, 0), (0, 180.0001), (0, -181), (float("nan"), 0), (0, float("nan")), (float("inf"), 0), (None, 3), (3, None)])
def test_impossible_places_are_refused(lat, lon):
    with pytest.raises(ValueError):
        P.pack_position(P.Position(lat, lon))


def test_no_fix_gives_no_place_and_missing_stays_missing():
    q = P.unpack_position(P.pack_position(P.Position(None, None, 300, None, None, kind=P.NOFIX)))
    assert q["lat"] is q["lon"] is q["alt_m"] is q["battery"] is q["fix_age"] is None
    q = P.unpack_position(P.pack_position(P.Position(0., 0.)))
    assert abs(q["lat"]) < 1e-5 and q["kind"] == P.GPS                     # the real place 0, 0 is not "no fix"
    b = P.pack_position(P.Position(None, None, kind=P.NOFIX))
    b[20] = 1
    with pytest.raises(ValueError):
        P.unpack_position(b)
    assert P.unpack_position(P.pack_position(P.Position(1, 1, 99999)))["alt_m"] == 4600 and P.unpack_position(P.pack_position(P.Position(1, 1, -430)))["alt_m"] == -430


def test_short_position_needs_a_place_nearby():
    r = np.random.default_rng(2)
    for _ in range(1000):
        la, lo = r.uniform(-85, 85), r.uniform(-180, 180)
        b = P.pack_short_position(P.Position(la, lo, 100))
        a = P.unpack_position(P.pack_position(P.Position(la, lo, 100)))
        near = la + r.uniform(-.34, .34), (lo + r.uniform(-.34, .34) + 180) % 360 - 180
        assert b.size == 55 and P.unpack_short_position(b, *near) == a
    assert P.unpack_short_position(P.pack_short_position(P.Position(32., 35.)), 33., 35.)["lat"] != pytest.approx(32., abs=.1)      # a wrong idea of the place: wrong answer


def test_text_frames_round_trip_and_fit():
    msgs = [m for v in json.loads((CFG / "field_messages.json").read_text()).values() if isinstance(v, list) for m in v]
    for i, m in enumerate(msgs):
        b = P.pack_text(m, i, i % 2 == 0)
        assert b is not None and b.size + P.CRC in P.CLASSES
        q = P.unpack_text(b)
        assert (q["text"], q["number"], q["urgent"]) == (m, i % 32, i % 2 == 0)
    assert P.pack_text("ש" * 0).size == 72 and P.pack_text("🏔" * 100) is None           # too long: refused, never cut


def test_random_unicode_is_never_changed():
    r = np.random.default_rng(3)
    for _ in range(300):
        n = int(r.integers(0, 24))
        s = "".join(chr(c) for c in r.choice([*range(32, 127), *range(0x5d0, 0x5eb), *range(0x5b0, 0x5c0), 0x1F600, 0x200d, 0x2067, 0x4e2d, 10, 9, 0], n))
        b = P.pack_text(s)
        assert b is not None and P.unpack_text(b)["text"] == s
