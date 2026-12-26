# SPDX-License-Identifier: MIT
"""HOST. The Phase 10 gateway under the location switches (S8-22, contract C13)."""
from __future__ import annotations

import sqlite3
import time
from types import SimpleNamespace

import pytest
from m17link_gateway import cli
from m17link_gateway.config import from_dict
from m17link_gateway.core import GatewayCore

LAT, LON = 32.0853, 34.7818


def make(tmp_path, **location):
    cfg = from_dict({"gateway": {"data_dir": str(tmp_path), "callsign": "4X1GWY"}, "location": location})
    return GatewayCore(cfg, start_radio=False), cfg


def heard(gw):
    gw._on_station(SimpleNamespace(callsign="4X1ABC", battery_mv=7400, battery_pct=80, lat=LAT, lon=LON, loc_heard=time.time()))


def stored(gw):
    return gw.db.query("SELECT lat, lon, battery_pct FROM contacts WHERE callsign='4X1ABC'")[0]


def test_storing_off_keeps_it_in_memory_only(tmp_path):
    gw, _ = make(tmp_path)
    heard(gw)
    assert stored(gw) == {"lat": None, "lon": None, "battery_pct": 80}
    c = next(x for x in gw.contacts() if x["callsign"] == "4X1ABC")
    assert c["location_v1"]["latitude"] == LAT
    again, _ = make(tmp_path)
    assert next(x for x in again.contacts() if x["callsign"] == "4X1ABC")["location_v1"] is None


def test_storing_on_and_display_off(tmp_path):
    gw, _ = make(tmp_path, store_history=True, local_display=False)
    heard(gw)
    assert stored(gw)["lat"] == LAT
    c = next(x for x in gw.contacts() if x["callsign"] == "4X1ABC")
    assert c["lat"] is None and c["position_withheld"] is True and c["location_v1"]["latitude"] is None


@pytest.mark.parametrize("flags,export,code,has", [([], False, 0, False), (["--include-positions"], False, 2, None),
                                                   (["--include-positions"], True, 0, True), (["--whole-local"], False, 0, True)])
def test_the_backup(tmp_path, monkeypatch, flags, export, code, has):
    gw, cfg = make(tmp_path / "data", store_history=True, export_coordinates=export)
    heard(gw)
    gw.db.close()
    monkeypatch.setattr(cli, "_cfg", lambda *_a: cfg)
    dest = tmp_path / "b.sqlite3"
    assert cli.main(["--config", "x", "backup", str(dest), *flags]) == code
    if has is None:
        assert not dest.exists()
    else:
        with sqlite3.connect(dest) as db:
            assert (db.execute("SELECT lat FROM contacts").fetchone()[0] is not None) is has
