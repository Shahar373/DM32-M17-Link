# SPDX-License-Identifier: MIT
"""S8-22, joint: every GET route of the gateway in all 16 combinations of the location switches (docs/fp31/LOCATION_POLICY.md). SIMULATION.

The routes come from the program itself, so a new one cannot be forgotten: an answer with the coordinate from a route where the switches
do not allow it fails, whatever the route is called."""
import itertools
import os
import re
import struct
import time

import pytest
from fastapi.testclient import TestClient
from m17link.location_policy import USES, LocationPolicy, withhold
from vgw_fakes import location_rx_frame

ST, OFF = "4X1ABC", "4X1OFF"
OLD, LIVE, HIS = (31.951234, 35.054321), (31.961235, 35.064322), (31.971236, 35.074323)      # HIS: stored of OFF before it was switched off
CLOCK = r"(?<!\d{8})(?<!\d\d:\d\d:)"             # 1798397835.0612 and 18:20:35.061 are times, not a longitude of 35.061 (the first was seen in CI)
SEEN = re.compile(CLOCK + r"(?:31\.9[567]\d|35\.0[567]\d)")
HIS_SEEN = re.compile(CLOCK + r"(?:31\.971|35\.074)")
FILE = re.compile(r"/export$|/settings/backup$|/report")
COMBOS = list(itertools.product((True, False), repeat=4))


@pytest.fixture
def client(sim_app):
    gw, app = sim_app(field={"station": ST}, security={"auth_required": False, "api_rate_per_min": 60000})
    with TestClient(app) as c:
        c.gw = gw
        yield c


def test_the_search_knows_a_clock_from_a_coordinate():
    for t in ('{"last_ok":1798397835.0612}', "1798397831.9561", '"at": 1798397835.0745', "2026-12-27T18:20:31.961Z"):
        assert not SEEN.search(t) and not HIS_SEEN.search(t)
    for t in ("35.0612", '"lon":35.064322', "31.961235,35.064322", "at 1798397835.1 35.0612", "E035.0612", "12345 31.9612", "4X1ABC:31.9612", "20: 31.9612"):
        assert SEEN.search(t), t
    assert HIS_SEEN.search("31.971236") and HIS_SEEN.search('"lon":35.074323')


def switch(c, policy):
    for k in USES:
        c.gw.set_location_switch(k, getattr(policy, k), "test")
    assert c.gw.location_policy == policy


def dispatch(c, call, where, **kw):
    c.portal.call(c.gw._dispatch, location_rx_frame(call, *where, **kw))


def urls(c):
    out = []
    for path, ops in c.app.openapi()["paths"].items():
        if "get" not in ops or path.startswith("/tiles"):
            continue
        for sid in (ST, OFF) if "{sid}" in path else ("",):
            u = re.sub(r"\{\w+\}", c.exp if "/lab/" in path else "0", path.replace("{sid}", sid))
            fmts = ("csv", "gpx", "geojson", "json", "html") if FILE.search(path) else ("",)
            for ask in ("", "&include_positions=true") if fmts[0] else ("",):          # asked for at this export, or not
                out += [(path, u + (f"?fmt={f}&location=keep{ask}" if f else "")) for f in fmts]
    return out


def coordinate_in(path, r):
    if SEEN.search(r.text):
        return True
    if "/lab/" in path:                                          # its synthetic drive has positions of its own
        try:
            j = r.json()
        except ValueError:
            return bool(re.search(r"<trkpt|\b3[12]\.\d{4,}", r.text))
        return withhold(j) != j
    return False


def on_disk(folder):
    needles = [struct.pack(">d", x) for p in (OLD, LIVE, HIS) for x in p]
    out = []
    for d, _, fs in os.walk(folder):
        for f in fs:
            b = open(os.path.join(d, f), "rb").read()
            if any(n in b for n in needles) or any(str(x).encode() in b for p in (OLD, LIVE, HIS) for x in p):
                out.append(f)
    return out


def old_records(c):
    """What candidate 2 stored without a question: long before the switches, for both stations."""
    c.gw.stations.ensure(ST, simulated=True), c.gw.stations.ensure(OFF, simulated=True)
    switch(c, LocationPolicy(store_history=True))
    dispatch(c, ST, OLD), dispatch(c, OFF, HIS)
    n = c.gw.db.scalar("SELECT COUNT(*) FROM positions")
    assert n == 2
    c.gw.db.kv_set(c.gw.LOCATION_SINCE_KV, time.time() + 1)


def test_every_route_in_every_combination(client):
    c = client
    old_records(c)
    assert c.patch(f"/api/v1/stations/{OFF}", json={"allow_location": False}).status_code == 200
    c.exp = c.post("/api/v1/lab/demo", json={"seed": 1, "policy": "fixed"}).json()["id"]
    n, wrong, shown, asked_for = 0, [], set(), set()
    for combo in COMBOS:
        p = LocationPolicy(*combo)
        switch(c, LocationPolicy())
        dispatch(c, ST, LIVE)
        switch(c, p)
        for path, u in urls(c):
            r = c.get(u)
            n += 1
            if r.status_code >= 500 and "error" not in r.text:
                wrong.append((combo, u, r.status_code))
            assert r.status_code != 429, u                       # or this test looks at nothing
            if coordinate_in(path, r):
                shown.add(path)
                if not (p.export_coordinates if FILE.search(path) else p.local_display) or HIS_SEEN.search(r.text):
                    wrong.append((combo, u, r.status_code))
                asked_for.add((path, u.split("fmt=")[-1])) if FILE.search(path) else None
            if path.endswith("/export") and "fmt=csv" in u and r.status_code == 200:
                if "include" not in u and coordinate_in(path, r):
                    wrong.append((combo, u, "in a table nobody asked to hold them"))
                if not p.export_coordinates and ST in u and not int(r.headers.get("x-location-withheld", 0)):
                    wrong.append((combo, u, "does not say how many are left out"))
            if path.endswith("/export") and "lab" in path and "include" in u and not p.export_coordinates and "gpx" in u and r.status_code != 409:
                wrong.append((combo, u, r.status_code, "not refused"))
            if FILE.search(path) and "tracks" in path and not p.export_coordinates and ("gpx" in u or "geojson" in u):
                if r.status_code != 409 or "location_export_off" not in r.text:
                    wrong.append((combo, u, r.status_code, "not refused"))
    assert not wrong, f"{len(wrong)} of {n}: {sorted({w[1] for w in wrong})}\n" + "\n".join(map(str, wrong[:12]))
    print(n, "answers; coordinates seen in", sorted(shown))
    assert {"/api/v1/positions", "/api/v1/tracks/{sid}", "/api/v1/dashboard"} < shown                          # the search does see them where they belong
    for path in ("/api/v1/tracks/{sid}/export", "/api/v1/stations/{sid}/telemetry/export", "/api/v1/lab/experiments/{exp}/export"):
        assert (path, "csv&location=keep&include_positions=true") in asked_for and (path, "csv&location=keep") not in asked_for, sorted(asked_for)
        assert (path, "gpx&location=keep&include_positions=true") in asked_for
    assert c.gw.db.scalar("SELECT COUNT(*) FROM positions WHERE lat IS NOT NULL") == 2    # and nothing old went, nothing new came


def test_storing_off_leaves_nothing_on_disk(client):
    c = client
    switch(c, LocationPolicy(external_sharing=True, export_coordinates=True))
    c.gw.stations.ensure(ST, simulated=True)
    for i in range(3):
        dispatch(c, ST, LIVE, fix_time=time.time() + i)
    assert SEEN.search(c.get("/api/v1/positions").text)          # live, on the map
    c.gw.db.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)") if hasattr(c.gw.db, "conn") else None
    assert on_disk(c.gw.cfg.gateway.data_dir) == []


def test_the_search_sees_a_stored_one(client):
    c = client
    switch(c, LocationPolicy(store_history=True))
    c.gw.stations.ensure(ST, simulated=True)
    dispatch(c, ST, LIVE)
    assert on_disk(c.gw.cfg.gateway.data_dir)


def test_switches_only_by_an_admin_and_one_at_a_time(client):
    """What the page may send: S4's route. Nothing here switches two at once."""
    c = client
    before = c.gw.location_policy
    for k in USES[1:]:
        c.gw.set_location_switch(k, True, "t")
        assert c.gw.location_policy == before.change(**{k: True})
        c.gw.set_location_switch(k, False, "t")
    for bad in (1, "true", None):
        with pytest.raises((TypeError, ValueError)):
            c.gw.set_location_switch("store_history", bad, "t")


# ---- the other two ways a position comes in: a record of the firmware (D1), and an object over HD DATA --------------------------------------
WAY = (32.0853, 34.7818)


def traces(folder, *bodies):
    """Files with the place in them: as a number, as text, or still in the received record."""
    near = re.compile(rb"(?<!\d{8})(?<!\d\d:\d\d:)(?:32\.08[45]\d|34\.78[12]\d)")      # to about 100 m
    out = []
    for d, _, fs in os.walk(folder):
        for f in fs:
            b = open(os.path.join(d, f), "rb").read()
            nums = any(abs(struct.unpack(">d", b[i:i + 8])[0] - x) < 1e-3 for i in range(len(b) - 7) if b[i] == 0x40 and b[i + 1] in (0x40, 0x41) for x in WAY)
            if nums or near.search(b) or any(x in b or x.hex().encode() in b.lower() for x in bodies):
                out.append(f)
    return out


@pytest.mark.parametrize("keep", [False, True])
def test_a_firmware_record_leaves_no_trace_without_storing(sim_app, keep):
    from m17link.telemetry import locv2d
    from test_rc23_receive import FIELD, GW, d1, frame
    gw, app = sim_app(gateway={"callsign": GW}, field={"station": FIELD}, security={"auth_required": False}, location={"store_history": keep})
    with TestClient(app) as c:
        body = d1(1, lat=WAY[0], lon=WAY[1])
        c.portal.call(gw._dispatch, frame(body))
        assert "32.085" in c.get("/api/v1/positions").text                  # it did arrive
    record = locv2d.encode(fix=locv2d.FIX_3D, lat=WAY[0], lon=WAY[1], age_s=0, alt_m=30)
    assert bool(traces(gw.cfg.gateway.data_dir, record[:8])) is keep


def on_disk_values(folder, x):
    needle = struct.pack(">d", x)
    return [f for d, _, fs in os.walk(folder) for f in fs if needle in open(os.path.join(d, f), "rb").read()]


@pytest.mark.parametrize("keep", [False, True])
def test_a_position_over_hd_data_leaves_no_trace_without_storing(sim_app, keep):
    from vgw_fakes import wait_until
    gw, app = sim_app("hdloc", hddata={"enabled": True, "speed": 0}, location={"store_history": keep})
    with TestClient(app) as c:
        if not c.get("/api/v1/hddata").json()["info"]["enabled"]:
            pytest.skip("hddata/ is not in this checkout")
        assert c.post("/api/v1/hddata/position", json={"lat": WAY[0], "lon": WAY[1]}).status_code == 201
        wait_until(lambda: c.get("/api/v1/hddata").json()["transfers"][0]["final"], what="the end of it", timeout=20)
        assert c.post("/api/v1/hddata/sim/position").status_code == 201                   # and one received
        wait_until(lambda: c.get("/api/v1/hddata").json()["info"]["ingested"], what="the partner's position", timeout=20)
        got = next(r for r in c.get("/api/v1/hddata").json()["received"] if r["kind"] == "position")["value"]
        assert c.get("/api/v1/hddata").json()["info"]["ingested"] == {"position_stored" if keep else "position_not_stored": 1}
    from m17link_hd import objects
    raw = objects.position(got["latitude"], got["longitude"], fix_time=got["fix_time"]).body
    assert bool(traces(gw.cfg.gateway.data_dir, raw[:8])) is keep
    assert bool(on_disk_values(gw.cfg.gateway.data_dir, got["latitude"])) is keep


def test_the_running_gateways_lab_knows_the_storing_switch(client):
    """S8-72: the store was tested with a question of the test's own; here with the one that the program gives it."""
    from m17link.telemetry import measure as M
    c, now = client, time.time()
    c.gw.stations.ensure(ST, simulated=True)
    exp = c.post("/api/v1/lab/experiments", json={"name": "x"}).json()["id"]

    def record(i):
        r = M.Record(event_id=f"r{i}", experiment_id=exp, type="position", utc=now - 5 + i, observer="A", callsign=ST, source="t",
                     position=M.position(LIVE[0], LIVE[1], at=now - 5 + i, fix_time=now - 5 + i, accuracy_m=5.0, source="gps"))
        return c.post(f"/api/v1/lab/experiments/{exp}/records", json={"records": [r.to_dict()]})
    switch(c, LocationPolicy(store_history=False))
    r = record(1)
    assert r.status_code == 200 and r.json()["positions_withheld"] == 1, r.text
    assert not on_disk(c.gw.cfg.gateway.data_dir)
    switch(c, LocationPolicy(store_history=True))
    assert record(2).json()["positions_withheld"] == 0
