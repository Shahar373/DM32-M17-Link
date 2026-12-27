# SPDX-License-Identifier: MIT
"""What docs/fp3/HOST_CONTRACT.md (firmware branch, revision 2) adds to HDRAW, as the gateway meets it. SIMULATION. Skipped until this checkout's
hddata/ has that revision."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from test_api_hddata_trx import final, hd, ready, trx  # noqa: F401
from vgw_fakes import wait_until

from m17link_vgw import _paths

pytestmark = [pytest.mark.integration]
if not _paths.have("m17link_hd"):
    pytest.skip("hddata/ is not in this checkout", allow_module_level=True)
from m17link_hd import objects, rawif  # noqa: E402

if not hasattr(rawif, "STATUS_GET"):
    pytest.skip("hddata/ here is older than host contract revision 1", allow_module_level=True)


def test_a_radio_that_takes_only_64_frames(trx):  # noqa: F811
    gw, app = trx("f64")
    with TestClient(app) as c:
        gw.backend.hd_radio.radio.max_frames = 64
        ready(c)
        wait_until(lambda: gw.hddata.session.radio.info["max_frames"] == 64, what="a HELLO with the limit", timeout=25)
        body = bytes(range(256)) * 14
        r = c.post("/api/v1/hddata/file", files={"file": ("a.bin", body)}, data={"mcs": "1"})
        assert final(c, r.json()["id"], 100)["state"] == "DELIVERED"
        assert objects.unpack(gw.backend.hd_radio.remote.inbox()[0]["data"]).value()["content"] == body


def test_a_radios_own_position_keeps_its_age(trx):  # noqa: F811
    from m17link.telemetry import locv2d
    gw, app = trx("d1")
    gw.set_location_switch("store_history", True, "test")
    with TestClient(app) as c:
        ready(c)
        gw.backend.hd_receive(objects.position_d1(locv2d.encode(fix=locv2d.FIX_3D, lat=32.08, lon=34.78, age_s=40, alt_m=30), int(time.time())))
        wait_until(lambda: hd(c)["received"], what="the position", timeout=20)
        wait_until(lambda: gw.db.one("SELECT * FROM positions WHERE station_id='N0HD'"), what="its row", timeout=5)
        row = gw.db.one("SELECT * FROM positions WHERE station_id='N0HD'")
        assert row["fix_time_kind"] == "d1_upper_bound" and 39 <= hd(c)["received"][0]["received"] - row["fix_time"] <= 41
