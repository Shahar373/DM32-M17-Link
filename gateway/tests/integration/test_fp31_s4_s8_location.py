# SPDX-License-Identifier: MIT
"""SIMULATION. What Session 8 found in candidate 3 about locations (S8-63 to S8-67, S8-72): docs/fp31/LOCATION_POLICY.md."""
from __future__ import annotations

import time

from fastapi.testclient import TestClient
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from test_rc23_receive import FIELD, GW, d1, frame
from vgw_fakes import wait_until

LAT, LON = 32.4321, 35.1234
HOME = (32.08, 34.78)


def build(make_cfg, sub="s8", **extra):
    c = make_cfg(sub, gateway={"callsign": GW, "latitude": HOME[0], "longitude": HOME[1]}, field={"station": FIELD},
                 security={"auth_required": False}, **extra)
    gw = Gateway(c)
    return gw, create_app(gw)


def on(gw, *names):
    for n in names:
        gw.set_location_switch(n, True, "test")


def test_s8_63_a_station_that_says_no_is_not_shown_from_the_store(make_cfg):
    gw, app = build(make_cfg, telegram={"enabled": True, "mode": "mock", "allowed_users": [1001]}, hddata={"enabled": True, "speed": 0, "partner": FIELD},
                    telemetry={"alerts_enabled": True, "distance_m": 500.0, "cooldown_s": 0})
    with TestClient(app) as c:
        on(gw, "store_history")
        from m17link_hd import objects
        assert gw.rc23.ingest(frame(d1(1, LAT, LON), src=FIELD))["accepted"]
        gw.hddata.session.partner_sends(objects.position(LAT, LON, fix_time=int(time.time())))
        wait_until(lambda: c.get("/api/v1/hddata").json()["received"], timeout=30, what="received")
        gw.db.execute("INSERT INTO live_locations(station_id,chat_id,state,last_lat,last_lon) VALUES(?,?,?,?,?)", (FIELD, 5, "stopped", LAT, LON))

        def seen():
            reports = c.get(f"/api/v1/stations/{FIELD}/telemetry/reports").json()["reports"]
            alerts = c.get("/api/v1/telemetry/alerts").json()["alerts"]
            tg = c.get("/api/v1/telegram").json()["live_entries"]
            return {"reports": any(r["fields"].get("lat") or r["raw"] for r in reports),
                    "alerts": any("distance_m" in a["detail"] for a in alerts),
                    "hddata": any(r["value"].get("latitude") for r in c.get("/api/v1/hddata").json()["received"]),
                    "telegram": any(e["last_lat"] for e in tg)}
        wait_until(lambda: all(seen().values()), timeout=20, what="all four show it, so the check below can fail")
        assert c.patch(f"/api/v1/stations/{FIELD}", json={"allow_location": False}).status_code == 200
        assert seen() == {"reports": False, "alerts": False, "hddata": False, "telegram": False}
        assert gw.db.scalar("SELECT COUNT(*) FROM rc23_reports WHERE raw<>''")            # nothing stored was deleted
