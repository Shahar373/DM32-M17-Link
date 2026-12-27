# SPDX-License-Identifier: MIT
"""Phase 16G system tests: the real components together, with only the physical and external interfaces mocked.

Real: the SDR decoder and ReceiverRun on synthetic IQ, the SDR session log, the Home Station (ingest, store, API),
the Gateway (core, simulated radio, REST API), the Station Map (validation, engine, store, server), the SDK.
Mocked: radios (the gateway's simulated radio), SDR hardware (synthetic IQ), Telegram (offline mocks), the Internet.
Synthetic callsigns (SIM*, SCL*) and synthetic coordinates only.
"""
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for p in ("home_station", "gateway", "sdr", "station_map", os.path.join("host", "sdk", "python"), "tools"):
    if os.path.join(ROOT, p) not in sys.path:
        sys.path.insert(0, os.path.join(ROOT, p))

pytest.importorskip("fastapi")

BASE = "http://127.0.0.1"


def sdr_cfg(**kw):
    from m17link_sdr import config as SC
    cfg = SC.Config()
    cfg.receiver.source = "synthetic"
    cfg.filters.allowed_sources = kw.pop("allowed", ["SIM1", "SIM2", "SIM3"])
    cfg.location.station_id = kw.pop("station_id", "sdr-a")
    cfg.location.format_b = kw.pop("format_b", False)
    cfg.location.decode = kw.pop("decode_location", True)
    for k, v in kw.pop("receiver", {}).items():
        setattr(cfg.receiver, k, v)
    if kw.pop("telegram", False):
        cfg.telegram.enabled = True
        cfg.telegram.chat_id = 12345
    cfg.location.jsonl = kw.pop("jsonl", "")
    cfg.location.store_history = kw.pop("store_history", True)      # these scenarios follow stored positions: switched on by name
    assert not kw, kw
    return cfg


def receive(sessions_dir, items, *, api=None, seconds=30, label=None, close_early=None, **cfg_kw):
    """One receiver session on synthetic IQ: the real decoder, ReceiverRun and SessionLog."""
    from m17link_sdr.runner import ReceiverRun, make_source
    cfg = sdr_cfg(**cfg_kw)
    src = make_source(cfg, items=items, realtime=False, label=label)
    run = ReceiverRun(cfg, src, api, log_root=str(sessions_dir))
    run.open()
    return run, run.run(seconds=seconds)


def home_cfg(tmp, **over):
    """As tests/home_station/conftest.py make_cfg: the SDR session-log adapter, temporary folders, loopback."""
    from m17link_home import config as C
    tmp = str(tmp)
    d = {"station": {"name": "System test", "data_dir": os.path.join(tmp, "data"), "run_dir": os.path.join(tmp, "run")},
         "receiver": {"adapter": "sdr-worker", "sessions_dir": os.path.join(tmp, "data", "sessions"),
                      "status_file": os.path.join(tmp, "run", "receiver-status.json"), "poll_interval_s": 0.2},
         "dashboard": {"port": 18020}, "backup": {"dir": os.path.join(tmp, "data", "backups")},
         "services": {"watch": []}}
    for k, v in over.items():
        d.setdefault(k, {}).update(v)
    return C.from_dict(d)


def ingest_all(hs, rounds=5):
    n = 0
    for _ in range(rounds):
        n += hs.ingest_once()
    return n


@pytest.fixture
def make_home(tmp_path):
    made = []

    def f(name="home", **over):
        from m17link_home.station import HomeStation
        hs = HomeStation(home_cfg(tmp_path / name, **over), start=False)
        made.append(hs)
        return hs
    yield f
    for hs in made:
        try:
            hs.sup.stop()
            hs.db.close()
        except Exception:  # noqa: BLE001
            pass


@pytest.fixture
def make_map(tmp_path):
    made = []

    def f(name="map", sources=("sdr-a", "sdr-b")):
        from m17link_station_map import config as MC
        from m17link_station_map.engine import Engine
        from m17link_station_map.store import Store
        cfg = MC.Config(data_dir=str(tmp_path / name))
        cfg.history.real_enabled = True
        cfg.allowed_sources = list(sources)
        st = Store(cfg.db_path)
        eng = Engine(cfg, st)
        eng.allow_simulation = True
        made.append(st)
        return cfg, st, eng
    yield f
    for st in made:
        try:
            st.close()
        except Exception:  # noqa: BLE001
            pass
