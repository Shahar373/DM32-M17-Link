# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "station_map"))

from m17link_station_map import config as cfgmod  # noqa: E402
from m17link_station_map.engine import Engine  # noqa: E402
from m17link_station_map.store import Store  # noqa: E402

T0 = 1_780_000_000.0  # 2026-05-28T20:26:40Z, fixed test clock


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def ts(t):
    from m17link_station_map.timeutil import iso
    return iso(t)


def ev(callsign="SIM-A01", lat=30.61, lon=34.80, t=T0, **kw):
    d = {"schema_version": "m17link.location.v1", "source": "file-replay", "callsign": callsign,
         "latitude": lat, "longitude": lon, "fix_valid": lat is not None, "fix_time_utc": ts(t),
         "received_time_utc": ts(t), "consent_state": "shared", "simulation": True}
    d.update(kw)
    return {k: v for k, v in d.items() if v is not ...}


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def cfg(tmp_path):
    c = cfgmod.Config(data_dir=str(tmp_path))
    c.history.real_enabled = True
    return c


@pytest.fixture
def engine(cfg, clock):
    store = Store(cfg.db_path)
    e = Engine(cfg, store, clock=clock)
    yield e
    store.close()
