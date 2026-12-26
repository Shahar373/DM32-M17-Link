# SPDX-License-Identifier: MIT
"""SIMULATION. An installation that stored positions before the switches existed: nothing of it is removed by the
upgrade, by retention, by any of the sixteen combinations or by a restart (S8-22, contract C13 rule 4)."""
from __future__ import annotations

import itertools
import os
import time

from fastapi.testclient import TestClient
from m17link import location_policy
from m17link.location_policy import USES
from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway

POINTS = 40


def make(make_cfg):
    return Gateway(make_cfg("up", security={"auth_required": False}, telegram={"enabled": False},
                            retention={"positions_days": 1, "max_db_mb": 16}))


def count(gw):
    return gw.db.scalar("SELECT COUNT(*) FROM positions")


def test_an_upgrade_keeps_every_point(make_cfg):
    gw = make(make_cfg)
    for i in range(POINTS):
        gw.db.insert("positions", {"station_id": "4X1ABC", "lat": 32.0853, "lon": 34.7818, "rx_time": time.time() - 90 * 86400 - i,
                                   "source": "v1", "out_of_order": 0, "dedup_key": f"old{i}", "simulated": 1})
    gw.stations.ensure("4X1ABC")
    gw.db.execute("DELETE FROM kv WHERE key LIKE 'location.%'")          # as an earlier release left it
    gw.db.close()
    gw = make(make_cfg)
    assert count(gw) == POINTS
    p = gw.location_policy
    assert p.local_display and not (p.store_history or p.external_sharing or p.export_coordinates)
    state = gw.location_state()
    assert state["notice"] and state["kept_points"] == POINTS and state["kept_until"]
    gw.retention()
    assert count(gw) == POINTS
    for combo in itertools.product((False, True), repeat=4):
        for name, value in zip(USES, combo):
            gw.set_location_switch(name, value, "test")
        gw.retention()
        with TestClient(create_app(gw, start=False)) as c:
            body = c.get("/api/v1/positions")
            assert body.status_code == 200 and ("32.0853" in body.text) is combo[0], combo
        assert count(gw) == POINTS, combo
        gw.db.close()
        gw = make(make_cfg)
        assert count(gw) == POINTS, combo
        kept = gw.location_policy
        assert (kept.local_display, kept.store_history, kept.external_sharing, kept.export_coordinates) == \
            (combo[0], combo[1], False, combo[3])                      # sharing: the configuration's word again
    gw.dismiss_location_notice()
    assert not gw.location_state()["notice"]
    assert os.path.isfile(os.path.join(gw.cfg.gateway.data_dir, location_policy.FILE))
    gw.db.close()
