# SPDX-License-Identifier: MIT
"""FP3 review: reports built by the handheld's C code read by the gateway's Python, and the return path the other way.
The expected values are computed here from the inputs, not taken from either implementation. HOST only."""
import ctypes
import math
import pathlib
import random
import subprocess
import sys
import types

import pytest

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import fwapps  # noqa: E402

A, B = 0x1111, 0x2222
U16, ALT_NONE, RSSI_NONE = 0xFFFF, -(1 << 31), -32768
POS, TEL, V1, D1 = 0, 1, 0, 1
K = "have receiver lat lon alt kmh course fix_ms gps_on sats hdop10 gsa mv pct pidx pcount lq rssi heard uptime now".split()
GOOD = dict(have=1, receiver=1, lat=320794000, lon=347890000, alt=25, kmh=36, course=90, fix_ms=5000, gps_on=1, sats=9,
            hdop10=9, gsa=3, mv=7400, pct=77, pidx=4, pcount=5, lq=1, rssi=-97, heard=4000, uptime=3600, now=8000)
SNAP = ("have_d1 fix lat lon fix_age stale alt speed course acc have_dt1 role mv pct chg gps sats rssi rssi_age tag uptime "
        "ours").split()


@pytest.fixture(scope="session")
def t(tree, cc):
    base = tree("base")
    for d in ("host/sdk/python", "gateway/vgw"):
        sys.path.insert(0, str(base / d))
    src, inc = fwapps.sources(base)
    lib = cc("telem", [*src, HERE / "telem_shim.c"], inc, fwapps.DEFS)

    def build(kind=POS, fmt=D1, id=7, peer=B, **kw):
        v = {**GOOD, **kw}
        out = ctypes.create_string_buffer(256)
        n = lib.tx_build(kind, fmt, id, (ctypes.c_int64 * len(K))(*[v[k] for k in K]), ctypes.c_uint64(peer), out)
        return out.raw[:n]

    def rx(raw, src=B, dst=A, now=100000):
        return lib.rx_vd(ctypes.c_uint64(src), ctypes.c_uint64(dst), ctypes.c_uint64(A), raw, ctypes.c_size_t(len(raw)),
                         ctypes.c_uint32(now))

    def snap(now=100000):
        o = (ctypes.c_int64 * len(SNAP))()
        lib.rx_snap(ctypes.c_uint64(A), ctypes.c_uint32(now), o)
        return dict(zip(SNAP, o))
    return types.SimpleNamespace(build=build, rx=rx, snap=snap, init=lambda: lib.rx_init(ctypes.c_uint64(B)))


@pytest.fixture(scope="session")
def py(t):
    from m17link import vdata
    from m17link.telemetry import devtel, gws1, locv2d, rc23rx
    from m17link_vgw import gwstatus
    return types.SimpleNamespace(vdata=vdata, devtel=devtel, gws1=gws1, d1=locv2d, rx=rc23rx, gwstatus=gwstatus)


def metres(lat1, lon1, lat2, lon2):
    d = (lon2 - lon1 + 180) % 360 - 180
    return math.hypot((lat2 - lat1) * 111320, d * 111320 * math.cos(math.radians(lat1)))


EDGE_LAT = (-900000000, -899999999, -1, 0, 1, 899999999, 900000000, -5000000, 320794000)
EDGE_LON = (-1800000000, -1799999999, -1, 0, 1, 1799999999, 1800000000, -5000000, 347890000)


def positions(n=4000):
    yield from ((a, o) for a in EDGE_LAT for o in EDGE_LON)
    r = random.Random(2)
    for _ in range(n):
        yield r.randint(-900000000, 900000000), r.randint(-1800000000, 1800000000)


@pytest.mark.parametrize("fmt", [V1, D1])
def test_position_reaches_the_gateway_where_it_is(t, py, fmt):
    for lat, lon in positions():
        p = py.rx.parse(t.build(fmt=fmt, lat=lat, lon=lon))
        assert p.kind == ("v1", "d1")[fmt] and p.vd_id == 7
        e = metres(lat / 1e7, lon / 1e7, p.report.lat, p.report.lon)
        assert e < (.02 if fmt == V1 else .65), (lat, lon, p.report)
        assert -90 <= p.report.lat <= 90 and -180 <= p.report.lon <= 180


def test_motion_altitude_and_age_keep_their_units(t, py):
    r = random.Random(3)
    for _ in range(3000):
        kmh, course = r.choice((0, 1, 5, 36, 100, 457, r.randrange(500), U16)), r.choice((0, 2, 3, 357, 358, 359, r.randrange(360), U16))
        alt, age = r.choice((-500, -430, -1, 0, 1, 7688, r.randint(-500, 7688), ALT_NONE)), r.choice((0, 999, 1000, 61999, 62000, 400000, r.randrange(70000)))
        now = r.choice((500000, 20))                    # the second is just after the millisecond clock wrapped
        d = py.rx.parse(t.build(kmh=kmh, course=course, alt=alt, now=now, fix_ms=(now - age) & 0xFFFFFFFF)).report
        assert d.speed_mps is None if kmh in (U16,) or kmh / 3.6 > 127.25 else abs(d.speed_mps - kmh / 3.6) <= .26, kmh
        assert d.course_deg is None if course == U16 else abs((d.course_deg - course + 180) % 360 - 180) <= 2.5
        assert d.alt_m is None if alt == ALT_NONE else abs(d.alt_m - alt) <= 1
        assert (d.age_s, d.age_older) == (min(age // 1000, 62), age >= 62000)


@pytest.mark.parametrize("kw", [dict(have=0), dict(receiver=0)])
@pytest.mark.parametrize("fmt", [V1, D1])
def test_nothing_is_built_without_the_radios_own_fix(t, kw, fmt):
    assert t.build(fmt=fmt, **kw) == b""


def test_out_of_range_values_are_unknown_not_clamped(t, py):
    d = py.rx.parse(t.build(alt=9000, kmh=900, course=400)).report
    assert (d.alt_m, d.speed_mps, d.course_deg) == (None, None, None)
    d = py.rx.parse(t.build(kind=TEL, mv=41000, pct=0, sats=31, rssi=RSSI_NONE)).report
    assert (d.battery_mv, d.battery_pct, d.satellites, d.rssi_dbm, d.rssi_tag) == (None, None, None, None, 0)


def test_device_telemetry(t, py):
    r = random.Random(4)
    for _ in range(3000):
        mv, pct, rssi, up = r.randrange(1, 40940), r.randrange(1, 101), r.randint(-254, 0), r.choice((0, 119, 120, 122639, 122640, 10**7, r.randrange(200000)))
        heard = r.randrange(1200000)
        d = py.rx.parse(t.build(kind=TEL, mv=mv, pct=pct, rssi=rssi, uptime=up, heard=0, now=heard, gsa=r.randrange(4))).report
        assert abs(d.battery_mv - mv) <= 5 and d.battery_pct == pct and d.charging is None and d.role == "handheld"
        assert d.rssi_dbm == rssi and d.rssi_age_s <= heard / 1000 and (d.rssi_age_older or heard / 1000 - d.rssi_age_s < 4)
        assert d.uptime_s <= up and (d.uptime_longer or up - d.uptime_s < 120)


def test_the_gateways_position_on_the_handheld(t, py):
    r = random.Random(5)
    for i, (lat, lon) in enumerate(positions(1500)):
        age = r.choice((0, 5, 61, 62, 500, None))
        fix = r.choice((1, 2, 3))
        body = py.d1.encode(fix=fix, lat=lat / 1e7, lon=lon / 1e7, age_s=age, alt_m=-100, speed_mps=10, course_deg=270)
        t.init()
        assert t.rx(py.gwstatus.envelope(py.vdata.LOCATION, body, i)) == 1
        s = t.snap(110000)
        assert s["fix"] == fix and metres(lat / 1e7, lon / 1e7, s["lat"] / 1e7, s["lon"] / 1e7) < .65
        assert (s["alt"], s["speed"], s["course"]) == (-100, 1000, 27000)
        if fix != 3:
            assert s["fix_age"] == (-1 if age is None or age >= 62 else age + 10), age
            assert s["stale"] == (age is None or age >= 62)


def test_c_and_python_accept_the_same_random_bodies(t, py):
    r = random.Random(6)
    seen = {True: 0, False: 0}
    for i in range(20000):
        kind = r.choice((py.vdata.LOCATION, py.devtel.VD_TYPE_PROPOSED))
        body = bytearray(r.randbytes(12))
        body[0] &= r.choice((0x3F, 0x3F, 0x0F, 0xFF))
        if r.random() < .5:                         # one flipped bit of a valid body
            body = bytearray(t.build(kind=TEL if kind != py.vdata.LOCATION else POS)[6:18])
            body[r.randrange(12)] ^= 1 << r.randrange(8)
        raw = py.gwstatus.envelope(kind, bytes(body), i & 0xFFFF)
        t.init()
        c = t.rx(raw) in (1, 2)
        try:
            p = py.rx.parse(raw).report
        except py.rx.Rc23Reject:
            p = None
        assert c == (p is not None), raw.hex()
        seen[c] += 1
        if p is not None and kind == py.vdata.LOCATION and p.fix:
            s = t.snap()
            assert abs(s["lat"] / 1e7 - p.lat) < 2e-7 and abs(s["lon"] / 1e7 - p.lon) < 2e-7
    assert min(seen.values()) > 1000


def test_gateway_status_reaches_the_handheld(t, py):
    g = py.gws1.GWS1(host="connected", radio="ok", service="ok", internet="disconnected", bridge="online", caps=("chat_bridge",),
                     status_age_s=0, sw_major=2, sw_minor=1, boot_epoch=3)
    raw = py.gwstatus.envelope(py.gws1.VD_TYPE_PROPOSED, py.gws1.encode(g), 1)
    t.init()
    assert t.rx(raw, dst=0xFFFFFFFFFFFF) == 5 and t.rx(raw, src=0x9999) == 7    # not broadcast, not a stranger's
    assert t.rx(raw) == 11
    assert t.rx(raw) == 3                                                        # the same packet again


GNSS = """
import sys, types
root = sys.argv[1]
sys.path[:0] = [root + "/host/sdk/python", root + "/gateway/vgw", root + "/gateway"]
from m17link.telemetry import locv2d as d1, rc23rx
from m17link_vgw import gwstatus, rc23
from m17link_vgw.radio.base import RxFrame
assert rc23.__file__.startswith(root)
got = {}
me = types.SimpleNamespace(gw=types.SimpleNamespace(location=types.SimpleNamespace(ingest=lambda f, extra: got.update(f.location))))
raw = gwstatus.envelope(2, d1.encode(fix=int(sys.argv[2]), lat=32.0, lon=34.0, age_s=None), 5)
p = rc23rx.parse(raw)
rc23.Rc23Receiver._position(me, RxFrame("rc23", "N0CALL", "N0GWAY", payload=raw), "N0CALL", p, 1, {"fix_time_latest": None})
print(p.report.fix_valid, got["fix_valid"])
"""


@pytest.mark.parametrize("fix,valid", [(1, True), (2, True)])
@pytest.mark.parametrize("name", ["base", "gw", "cand"])
def test_the_gateway_keeps_a_gnss_fix(tree, name, fix, valid):
    assert gnss(tree(name), fix) == f"{valid} {valid}"


@pytest.mark.parametrize("name", ["base", "gw", "cand"])
@pytest.mark.finding("FW-05", on=("base",))
def test_the_gateway_keeps_not_gnss_apart(tree, name):
    """D1 fix 3 means 'not from a GNSS receiver: not a valid fix' (m17l_d1.h, locv2d.D1.fix_valid)."""
    assert gnss(tree(name), 3) == "False False"


def gnss(root, fix):
    r = subprocess.run([sys.executable, "-c", GNSS, str(root), str(fix)], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    return r.stdout.split("\n")[0]
