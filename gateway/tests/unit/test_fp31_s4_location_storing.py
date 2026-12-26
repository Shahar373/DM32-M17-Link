# SPDX-License-Identifier: MIT
"""SIMULATION. With storing off, none of the gateway's own records holds the coordinate (S8-22, contract C13 rule 3).
The ``positions`` table is the location service's (S6) and is left out of the search here."""
from __future__ import annotations

import json
import time

import pytest
from m17link.telemetry import rc23rx
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.telegram.transport import MockTransport
from test_rc23_receive import FIELD, GW, d1, frame

LAT, LON = 32.0853, 34.7818


def everything(gw) -> str:
    """Every row of every table but the location service's."""
    out = []
    for t in gw.db.all("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        if t["name"] != "positions":
            out += [t["name"] + " " + json.dumps(r, default=repr) for r in gw.db.all(f"SELECT * FROM {t['name']}")]
    return "\n".join(out)


def make(make_cfg, store, sub="st"):
    c = make_cfg(sub, gateway={"callsign": GW, "latitude": 32.08, "longitude": 34.78}, field={"station": FIELD},
                 location={"store_history": store, "sharing_enabled": True, "telegram_sources": [FIELD]},
                 telemetry={"alerts_enabled": True, "distance_m": 1.0, "cooldown_s": 0},
                 telegram={"enabled": True, "mode": "mock", "allowed_users": [1001]})
    return Gateway(c, telegram_transport=MockTransport())


@pytest.mark.parametrize("store", [False, True])
def test_reports_alerts_and_logs(make_cfg, store):
    gw = make(make_cfg, store)
    raw = d1(7, LAT, LON)
    assert gw.rc23.ingest(frame(raw))["accepted"]
    gw.log("warning", "test", f"seen at {LAT}, {LON}", {"lat": LAT, "lon": LON})
    text = everything(gw)
    has = [x for x in (str(LAT), str(LON), raw.hex()) if x in text]
    assert has == ([str(LAT), str(LON), raw.hex()] if store else []), text[:3000]
    r = gw.rc23.latest(FIELD, rc23rx.D1)
    assert r["rx_time"] and r["fields"]["fix"]                    # that a report came, and its quality, are kept
    assert (r["fields"]["lat"] is None) is (not store)
    gw.db.close()


def test_a_station_that_says_no_is_not_stored(make_cfg):
    gw = make(make_cfg, True)
    gw.stations.ensure(FIELD)
    gw.stations.update(FIELD, {"allow_location": False})
    assert gw.rc23.ingest(frame(d1(8, LAT, LON)))["accepted"]
    assert gw.rc23.latest(FIELD, rc23rx.D1)["fields"]["lat"] is None
    gw.db.close()


@pytest.mark.parametrize("state", ["SENT", "FAILED", "UNCERTAIN", "EXPIRED"])
async def test_a_position_waits_for_telegram_and_is_emptied_when_done(make_cfg, state):
    gw = make(make_cfg, False, "out")
    oid = gw.telegram.enqueue(5001, "location", json.dumps({"lat": LAT, "lon": LON}), ref=FIELD)
    assert str(LAT) in everything(gw)                              # it waits: sharing is on
    gw.db.execute("UPDATE tg_outbox SET state=? WHERE id=?", (state, oid))
    gw.telegram._empty_done_positions()
    assert str(LAT) not in everything(gw)
    assert not gw.telegram.requeue(oid)                            # nothing is left to send again
    gw.db.close()


def test_old_records_are_not_removed_by_age_or_size(make_cfg):
    gw = make(make_cfg, True, "keep")
    since = gw.db.kv_get("location.policy_since")
    day = 86400
    for i, at in enumerate((since - 400 * day, since + 10)):
        gw.db.insert("positions", {"station_id": FIELD, "lat": LAT, "lon": LON, "rx_time": at, "source": "v1",
                                   "out_of_order": 0, "dedup_key": f"k{i}", "simulated": 1})
        gw.db.insert("rc23_reports", gw.rc23._row(frame(d1(i, LAT, LON), t=at), FIELD, GW,
                                                  rc23rx.parse(d1(i, LAT, LON)), i))
    out = gw.retention(now=since + 100 * day)
    assert out["positions"] == 1 and out["rc23_reports"] == 1
    assert [r["rx_time"] for r in gw.db.all("SELECT rx_time FROM positions")] == [since - 400 * day]
    assert [r["rx_time"] for r in gw.db.all("SELECT rx_time FROM rc23_reports")] == [since - 400 * day]
    gw.cfg.retention.max_db_mb = 0
    for i in range(1200):
        gw.db.insert("positions", {"station_id": FIELD, "lat": LAT, "lon": LON, "rx_time": since - 500 * day - i,
                                   "source": "v1", "out_of_order": 0, "dedup_key": f"o{i}", "simulated": 1})
    gw.retention(now=time.time() + 5 * day)
    assert gw.db.scalar("SELECT COUNT(*) FROM positions WHERE rx_time < ?", (since,)) == 1201
    gw.db.close()


def test_the_hd_data_store_keeps_no_position_either(make_cfg):
    gw = Gateway(make_cfg("hd", hddata={"enabled": True, "source": "simulator", "partner": FIELD, "speed": 0}))
    gw.hddata.start()
    assert gw.hddata.session, gw.hddata.why
    store = gw.hddata.session.store
    assert store.keep_positions() is False
    gw.set_location_switch("store_history", True, "test")
    assert store.keep_positions() is True
    gw.hddata.stop()
    gw.db.close()
