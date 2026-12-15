# SPDX-License-Identifier: MIT
"""Phase 16 IR-9: one device-lock convention for the Home Station, the SDR receiver and the gateway."""
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for p in ("host/sdk/python", "gateway", "home_station"):
    if os.path.join(ROOT, p) not in sys.path:
        sys.path.insert(0, os.path.join(ROOT, p))

from m17link import devlock as L  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != "posix", reason="flock semantics checked on POSIX")


def test_exclusive_and_owner_record(tmp_path):
    a = L.DeviceLock(str(tmp_path), "sdrconnect-127.0.0.1-5454", "first").acquire()
    with pytest.raises(L.DeviceBusy) as e:
        L.DeviceLock(str(tmp_path), "sdrconnect-127.0.0.1-5454", "second").acquire()
    assert "first" in str(e.value) and str(os.getpid()) in str(e.value)
    h = L.held_locks([str(tmp_path)])
    assert h == [{"pid": os.getpid(), "owner": "first", "path": L.lock_path(str(tmp_path), a.key),
                  "key": "sdrconnect-127.0.0.1-5454"}]
    a.release()
    assert L.held_locks([str(tmp_path)]) == []
    with L.DeviceLock(str(tmp_path), "sdrconnect-127.0.0.1-5454", "third"):
        pass


def test_keys():
    assert L.key_for("sdrconnect") == "sdrconnect-127.0.0.1-5454"
    assert L.key_for("sdrconnect", host="10.0.0.2", port=5455, serial="ABC") == "sdrconnect-10.0.0.2-5455-ABC"
    assert L.key_for("soapy", args="driver=sdrplay,serial=1") == "soapy-driver_sdrplay_serial_1"
    assert L.key_for("pluto") == "soapy-pluto"
    assert L.key_for("COM3") == "COM3"


def test_home_station_reexports_the_shared_module():
    from m17link_home import locks
    assert locks.DeviceLock is L.DeviceLock and locks.key_for is L.key_for


def test_gateway_serial_lock_uses_the_convention(tmp_path):
    from m17link_gateway.radio import ExclusiveSerialTransport, TransportError
    held = L.DeviceLock(str(tmp_path), L.key_for("/dev/ttyFAKE0"), "m17link-home worker").acquire()
    t = ExclusiveSerialTransport("/dev/ttyFAKE0", lock_dir=str(tmp_path))
    assert t._lock_path() == held.path
    with pytest.raises(TransportError) as e:
        t._take_lock()
    assert "m17link-home worker" in str(e.value)
    held.release()
    t._take_lock()                               # free now: taken without opening any device
    assert L.holder(held.path)["owner"] == "m17link-gateway"
    t._drop_lock()
    assert L.holder(held.path) is None


def test_default_run_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path))
    assert L.default_run_dir() == str(tmp_path)
    monkeypatch.delenv("M17LINK_RUN_DIR")
    assert L.default_run_dir()
