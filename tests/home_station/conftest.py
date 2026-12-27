# SPDX-License-Identifier: MIT
"""Shared fixtures for the home station tests. Everything is offline: temporary directories, loopback only, the
mock Telegram APIs, synthetic and simulated data. No radio, no SDR, no serial port, no real Telegram."""
import json
import os
import sys
import time

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for p in (os.path.join(ROOT, "home_station"), os.path.join(ROOT, "gateway"), os.path.join(ROOT, "sdr"),
          os.path.join(ROOT, "host", "sdk", "python"), os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

from m17link_home import config as C  # noqa: E402


def make_cfg(tmp, **over) -> C.Config:
    tmp = str(tmp)
    d = {"station": {"name": "Test station", "data_dir": os.path.join(tmp, "data"), "run_dir": os.path.join(tmp, "run")},
         "receiver": {"adapter": "sdr-worker", "sessions_dir": os.path.join(tmp, "data", "sessions"),
                      "status_file": os.path.join(tmp, "run", "receiver-status.json"), "poll_interval_s": 0.2},
         "dashboard": {"port": 18020},
         "backup": {"dir": os.path.join(tmp, "data", "backups")},
         "services": {"watch": []}}
    for k, v in over.items():
        d.setdefault(k, {}).update(v)
    return C.from_dict(d)


@pytest.fixture
def cfg(tmp_path):
    return make_cfg(tmp_path)


@pytest.fixture
def station(tmp_path):
    """A home station with the SDR session-log adapter, not started (tests drive ingest_once() themselves)."""
    from m17link_home.station import HomeStation
    hs = HomeStation(make_cfg(tmp_path), start=False)
    yield hs
    try:
        hs.sup.stop()
        hs.db.close()
    except Exception:  # noqa: BLE001
        pass


class Session:
    """An SDR receiver session log written with the receiver's own SessionLog (the real on-disk format)."""

    def __init__(self, sessions_dir: str, label: str = "SYNTHETIC"):
        from m17link_sdr.session import SessionLog
        self.log = SessionLog(sessions_dir, label, store_positions=True)      # as receivers wrote until S8-22, or with the opt-in
        self.label = label
        self.n = 0

    @property
    def id(self) -> str:
        return os.path.basename(self.log.dir)

    def message(self, src="4X1ABC", text="hello", kind="sms", mid=None, dst="@ALL", **kw) -> str:
        self.n += 1
        mid = mid or f"{self.log.id}-{self.n}"
        self.log.event("MESSAGE_DECODED", msg_id=mid, kind=kind, src=src, dst=dst, can=0, text=text,
                       level_dbfs=kw.pop("level_dbfs", -40.0), above_floor_db=20.0, **kw)
        return mid

    def ev(self, name, **kw):
        self.log.event(name, **kw)

    def end(self):
        self.log.close({})

    def raw(self, line: str):
        """Append raw bytes (a partial line, garbage) as a crash or a power cut leaves them."""
        self.log._ev.write(line)
        self.log._ev.flush()


@pytest.fixture
def session_factory(tmp_path):
    made = []

    def f(label="SYNTHETIC", sessions_dir=None):
        time.sleep(0.002)
        s = Session(sessions_dir or os.path.join(str(tmp_path), "data", "sessions"), label)
        made.append(s)
        return s
    yield f
    for s in made:
        try:
            if not s.log._ev.closed:
                s.log._ev.close()
                s.log._msgs_f.close()
        except Exception:  # noqa: BLE001
            pass


def write_heartbeat(path: str, *, state="receiving", status="PACKET_VALID", age=0.0, device="Test RSP1A"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    hb = {"written": time.time() - age, "worker": {"pid": os.getpid(), "version": "test", "state": state,
                                                  "detail": "", "restarts": 0, "lock": "sdrconnect-127.0.0.1-5454",
                                                  "session": None, "source": "sdrconnect",
                                                  "telegram_config": {"enabled": False}, "simulated": False},
          "receiver": {"status": status, "device": device, "source": "sdrconnect"}}
    with open(path, "w") as f:
        json.dump(hb, f)
