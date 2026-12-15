# SPDX-License-Identifier: MIT
"""The page's geo.js and status.js must agree with geo.py and engine.classify (run with Node.js if present)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from m17link_station_map import geo
from m17link_station_map.config import StatusThresholds
from m17link_station_map.engine import classify
from m17link_station_map.model import Position, Station

WEB = Path(__file__).resolve().parents[2] / "station_map" / "m17link_station_map" / "web"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js not installed")

PAIRS = [(-37.95103342, 144.42486789, -37.65282114, 143.92649554), (0, 179.9, 0, -179.9), (0, 0, 0.5, 179.7),
         (31.1, 34.2, 32.3, 35.4), (89.9999, 0, 89.9999, 180), (10, 10, 10, 10), (90, 0, 10, 10),
         (-89.5, -170, 45, 170), (51.5, -0.12, 40.7, -74.0)]


def run_js(code: str):
    script = f"""
import * as G from "{(WEB / 'geo.js').as_uri()}";
import * as S from "{(WEB / 'status.js').as_uri()}";
{code}
"""
    r = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_geo_matches_python():
    out = run_js(f"console.log(JSON.stringify({json.dumps(PAIRS)}.map(p => [G.distance(...p), G.bearing(...p)])));")
    for (d, b), p in zip(out, PAIRS):
        assert d == pytest.approx(geo.distance_m(*p), rel=1e-9, abs=1e-6), p
        pb = geo.bearing_deg(*p)
        assert (b is None and pb is None) or b == pytest.approx(pb, abs=1e-9), p


def test_dms_and_invalid():
    out = run_js("console.log(JSON.stringify([G.fmtCoord(31.7767, -35.2345, 'dms'), G.toDMS(-0.5, true),"
                 " G.distance(91,0,0,0), G.bearing(NaN,0,0,0), G.maidenhead(-34.91, -56.21166)]))")
    assert out == [geo.format_dms(31.7767, -35.2345), geo.to_dms(-0.5, True), None, None, "GF15vc"]


def test_status_matches_python():
    thr = StatusThresholds()
    cases = []
    for age in (0, 29.9, 30, 119, 120, 599, 600, 5000):
        cases.append((dict(consent="shared", pos=True, gps=True, gst=0), age))
    cases += [(dict(consent="shared", pos=True, gps=True, gst=0, nofix_time=True), a) for a in (0, 29.9, 30, 700)]
    cases += [(dict(consent="withdrawn", pos=True, gps=True, gst=0), 1), (dict(consent="shared", pos=False, gps=None, gst=None), 1),
              (dict(consent="shared", pos=False, gps=False, gst=5), 1), (dict(consent="shared", pos=True, gps=False, gst=5), 10)]
    js_in, py_out = [], []
    for c, age in cases:
        now = 1000.0 + age
        st = Station("X", consent_state=c["consent"], gps_valid_now=c["gps"], gps_state_time=None if c["gst"] is None else 1000.0 + c["gst"])
        if c["pos"]:
            st.position = Position(1.0, 2.0, None if c.get("nofix_time") else 1000.0, 1000.0)
        py_out.append(list(classify(st, now, thr)))
        js_in.append([{"consent_state": st.consent_state, "gps_valid_now": st.gps_valid_now,
                       "gps_state_time_t": st.gps_state_time,
                       "position": {"time_t": 1000.0, "received_time_t": 1000.0,
                                    "fix_time_t": None if c.get("nofix_time") else 1000.0} if c["pos"] else None}, now])
    out = run_js(f"console.log(JSON.stringify({json.dumps(js_in)}.map(([s, n]) => S.classify(s, n, "
                 f"{{current_s:30, recent_s:120, stale_s:600}}))))")
    assert out == py_out
