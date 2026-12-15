# SPDX-License-Identifier: MIT
"""Backups (manifest, SHA-256, verification, corruption, restore, rotation, no secrets), device locks, the
supervisor (backoff, isolation, recovery), low disk, hardware discovery against a fake sysfs, redaction."""
import io
import json
import os
import tarfile
import threading
import time

import pytest
from .conftest import make_cfg

from m17link_home import backup, discovery, locks
from m17link_home.db import DatabaseError
from m17link_home.station import HomeStation
from m17link_home.supervisor import Component
from m17link_home.sysmon import DiskGuard

TG_TOKEN = "123456789:AAEhBOweik6ad9r_QWERTYUIOPASDFGHJKLZX"


# ---- backups -----------------------------------------------------------------------------------------------------
@pytest.fixture
def hs_with_data(tmp_path, session_factory):
    conf = tmp_path / "home.toml"
    tokf = tmp_path / "tg.token"
    tokf.write_text(TG_TOKEN + "\n")
    os.chmod(tokf, 0o600)
    sdr = tmp_path / "sdr_rx.toml"
    sdr.write_text(f'[telegram]\nenabled = true\ntoken_file = "{tokf}"\nchat_id = 987654321\n')
    data = tmp_path / "data"
    conf.write_text(f'[station]\nname = "B"\ndata_dir = "{data}"\nrun_dir = "{tmp_path}/run"\n'
                    f'[receiver]\nsdr_config = "{sdr}"\nsessions_dir = "{data}/sessions"\n'
                    f'status_file = "{tmp_path}/run/hb.json"\n[backup]\ndir = "{data}/backups"\n'
                    '[services]\nwatch = []\n')
    from m17link_home import config as C
    cfg = C.load(str(conf))
    hs = HomeStation(cfg, start=False)
    s = session_factory("LIVE", sessions_dir=str(data / "sessions"))
    for i in range(20):
        s.message(src="4X1ABC", text=f"שלום {i}")
    hs.ingest_once()
    yield hs
    hs.db.close()


def test_backup_verify_restore_roundtrip(hs_with_data, tmp_path):
    hs = hs_with_data
    info = hs.make_backup("test")
    path = os.path.join(hs.cfg.backup_dir(), info["file"])
    man = backup.verify(path)
    assert man["ok"] and man["counts"]["messages"] == 20 and man["secrets_included"] is False
    with tarfile.open(path) as t:
        names = t.getnames()
        blob = b"".join(t.extractfile(n).read() for n in names)
    assert {"manifest.json", "SHA256SUMS", "home.sqlite3", "stations.json"} <= set(names)
    assert TG_TOKEN.encode() not in blob and b"987654321" not in blob       # no token, no chat id
    assert str(tmp_path / "tg.token").encode() not in blob or b"token_file = <" in blob
    hs.db.execute("DELETE FROM messages")
    db = hs.cfg.db_path()
    hs.db.close()
    r = backup.restore(path, db)
    assert r["restored"] and os.path.exists(r["previous_kept_as"])
    from m17link_home.db import Database
    d2 = Database(db)
    assert d2.scalar("SELECT COUNT(*) FROM messages") == 20
    d2.close()
    hs.db = Database(db)


@pytest.mark.parametrize("damage", ["flip", "truncate", "extra", "traversal", "manifest_secret"])
def test_corrupted_backups_are_refused(hs_with_data, tmp_path, damage):
    hs = hs_with_data
    path = os.path.join(hs.cfg.backup_dir(), hs.make_backup("t")["file"])
    bad = str(tmp_path / "bad.tar.gz")
    if damage == "flip":
        # change one byte of the database inside the archive, keep the archive valid
        with tarfile.open(path) as t:
            members = {m.name: t.extractfile(m).read() for m in t.getmembers()}
        dbb = bytearray(members["home.sqlite3"])
        dbb[len(dbb) // 2] ^= 0xFF
        members["home.sqlite3"] = bytes(dbb)
        _write(bad, members)
    elif damage == "truncate":
        data = open(path, "rb").read()
        open(bad, "wb").write(data[: len(data) // 2])
    elif damage == "extra":
        with tarfile.open(path) as t:
            members = {m.name: t.extractfile(m).read() for m in t.getmembers()}
        members["evil.sh"] = b"rm -rf /"
        _write(bad, members)
    elif damage == "traversal":
        with tarfile.open(path) as t:
            members = {m.name: t.extractfile(m).read() for m in t.getmembers()}
        members["../../escape.txt"] = b"x"
        _write(bad, members)
    else:
        with tarfile.open(path) as t:
            members = {m.name: t.extractfile(m).read() for m in t.getmembers()}
        man = json.loads(members["manifest.json"])
        man["secrets_included"] = True
        members["manifest.json"] = json.dumps(man).encode()
        _write(bad, members)
    with pytest.raises(backup.BackupError):
        backup.verify(bad)
    before = hs.db.scalar("SELECT COUNT(*) FROM messages")
    with pytest.raises(backup.BackupError):
        backup.restore(bad, hs.cfg.db_path())
    assert hs.db.scalar("SELECT COUNT(*) FROM messages") == before          # nothing replaced
    assert not (tmp_path / "escape.txt").exists() and not (tmp_path.parent / "escape.txt").exists()


def _write(path, members):
    with tarfile.open(path, "w:gz") as t:
        for n, b in members.items():
            ti = tarfile.TarInfo(n)
            ti.size = len(b)
            t.addfile(ti, io.BytesIO(b))


def test_rotation_keeps_newest(hs_with_data):
    hs = hs_with_data
    d = hs.cfg.backup_dir()
    made = []
    for i in range(4):
        made.append(backup.create(hs.db, hs.cfg, d, tag=f"t{i}")["file"])
        time.sleep(1.05)
    gone = backup.rotate(d, 2)
    left = [b["file"] for b in backup.list_backups(d)]
    assert len(left) == 2 and set(left) == set(made[-2:]) and len(gone) == 2


def test_same_second_backups_and_tags(hs_with_data):
    hs = hs_with_data
    d = hs.cfg.backup_dir()
    a = backup.create(hs.db, hs.cfg, d, tag="pre-upgrade")["file"]
    b = backup.create(hs.db, hs.cfg, d, tag="pre-upgrade")["file"]      # the same second: a new name, not an error
    c = backup.create(hs.db, hs.cfg, d, tag="../../etc/x Y")["file"]    # a tag is a name part, never a path
    assert a != b and "/" not in c and ".." not in c
    listed = {x["file"] for x in backup.list_backups(d)}
    assert {a, b, c} <= listed                                           # hyphenated tags are listed and rotated
    assert set(os.listdir(d)) >= {a, b, c}


# ---- device locks ---------------------------------------------------------------------------------------------------
def test_device_lock_is_exclusive(tmp_path):
    k = locks.key_for("sdrconnect", host="127.0.0.1", port=5454)
    a = locks.DeviceLock(str(tmp_path), k, "worker-a").acquire()
    with pytest.raises(locks.DeviceBusy, match="worker-a"):
        locks.DeviceLock(str(tmp_path), k, "worker-b").acquire()
    h = locks.holder(a.path)
    assert h["pid"] == os.getpid() and h["owner"] == "worker-a"
    assert [x["key"] for x in locks.held_locks([str(tmp_path)])] == [k]
    a.release()
    assert locks.holder(a.path) is None
    locks.DeviceLock(str(tmp_path), k, "worker-b").acquire().release()


def test_lock_keys_distinguish_devices():
    assert locks.key_for("soapy", args="driver=sdrplay,serial=1") != locks.key_for("soapy", args="driver=sdrplay,serial=2")
    assert locks.key_for("sdrconnect", host="127.0.0.1", port=5454) != locks.key_for("sdrconnect", host="127.0.0.1",
                                                                                      port=5455)
    k = locks.key_for("soapy", args="driver=sdrplay; rm -rf /")
    assert "/" not in k and ";" not in k and " " not in k


def test_lock_released_when_process_dies(tmp_path):
    import subprocess
    import sys
    k = "test-dev"
    code = (f"import sys; sys.path.insert(0, {os.path.join(os.path.dirname(__file__), '..', '..', 'home_station')!r});"
            f"from m17link_home.locks import DeviceLock; l = DeviceLock({str(tmp_path)!r}, {k!r}, 'child').acquire();"
            "print('locked', flush=True); import time; time.sleep(60)")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "locked"
    with pytest.raises(locks.DeviceBusy):
        locks.DeviceLock(str(tmp_path), k, "me").acquire()
    p.kill()
    p.wait()
    locks.DeviceLock(str(tmp_path), k, "me").acquire().release()      # a SIGKILLed holder frees the device


# ---- supervisor ---------------------------------------------------------------------------------------------------
def test_component_backoff_and_recovery():
    calls, errs = [], []
    fail = {"n": 3}

    def step():
        calls.append(time.monotonic())
        if fail["n"] > 0:
            fail["n"] -= 1
            raise RuntimeError("boom token=SECRETVALUE")
    c = Component("t", step, interval=0.01, backoff_base=0.05, backoff_max=1.0,
                  on_error=lambda n, e, tr: errs.append(e), min_interval=0.001)
    c.start()
    deadline = time.time() + 5
    while fail["n"] > 0 or c.state != "running":
        assert time.time() < deadline
        time.sleep(0.01)
    c.stop()
    gaps = [b - a for a, b in zip(calls, calls[1:4])]
    assert gaps[1] > gaps[0]                                     # exponential backoff
    assert any(e.startswith("recovered") for e in errs)
    assert all("SECRETVALUE" not in e for e in errs)              # errors are redacted
    assert c.total_failures == 3


def test_failing_component_does_not_stop_others():
    ok = {"n": 0}

    def good():
        ok["n"] += 1

    def bad():
        raise ValueError("always")
    a = Component("good", good, interval=0.01, min_interval=0.001)
    b = Component("bad", bad, interval=0.01, backoff_base=0.01, backoff_max=0.05, min_interval=0.001)
    a.start()
    b.start()
    time.sleep(0.4)
    a.stop()
    b.stop()
    assert ok["n"] > 10 and b.total_failures > 2 and b.snapshot()["state"] == "stopped"


def test_restart_resets_backoff():
    n = {"calls": 0}

    def step():
        n["calls"] += 1
        if n["calls"] == 1:
            raise RuntimeError("first run fails")
    c = Component("t", step, interval=10, backoff_base=30, min_interval=0.001)
    c.run_once()
    assert c.next_delay >= 30 and c.failures == 1
    c.restart()                       # the operator's restart: no waiting out the 30 s backoff
    deadline = time.time() + 3
    while n["calls"] < 2:
        assert time.time() < deadline
        time.sleep(0.01)
    assert c.restarts == 1 and c.failures == 0 and c.state == "running"
    c.stop()


# ---- low disk ------------------------------------------------------------------------------------------------------
def _usage(total_mb, free_mb):
    return lambda p: (total_mb << 20, (total_mb - free_mb) << 20, free_mb << 20)


def test_disk_guard_levels():
    g = DiskGuard("/", 85, 95, 200, usage=_usage(10000, 5000))
    assert g.check() == "ok"
    g.usage = _usage(10000, 1000)
    assert g.check() == "warning"
    g.usage = _usage(10000, 300)
    assert g.check() == "critical"
    g.usage = _usage(100000, 150)
    assert g.check() == "critical"        # under min_free_mb even at a low percentage
    g.usage = _usage(10000, 50)
    assert g.check() == "full"


def test_full_disk_pauses_writes_without_losing_messages(tmp_path, session_factory):
    state = {"u": _usage(10000, 5000)}
    hs = HomeStation(make_cfg(tmp_path), start=False, disk_usage=lambda p: state["u"](p))
    hs.health_once()
    s = session_factory("LIVE")
    s.message(text="before")
    hs.ingest_once()
    state["u"] = _usage(10000, 50)
    hs.health_once()
    assert hs.db.read_only_reason
    assert hs.db.scalar("SELECT COUNT(*) FROM events WHERE component = 'disk' AND level = 'error'") == 1
    s.message(text="while full")
    with pytest.raises(DatabaseError):
        hs.ingest_once()
    assert hs.overview()["health"]["status"] != "ok"         # the dashboard keeps working, read only
    state["u"] = _usage(10000, 5000)
    hs.health_once()
    assert not hs.db.read_only_reason
    hs.ingest_once()
    assert sorted(m["text"] for m in hs.list_messages()["items"]) == ["before", "while full"]   # nothing lost
    hs.db.close()


# ---- discovery -----------------------------------------------------------------------------------------------------
def _fake_usb(root, name, vid, pid, product="", serial="", busnum="1", devnum="4"):
    d = root / name
    d.mkdir(parents=True)
    for k, v in (("idVendor", vid), ("idProduct", pid), ("product", product), ("serial", serial),
                 ("busnum", busnum), ("devnum", devnum), ("speed", "480"), ("bMaxPower", "500mA")):
        (d / k).write_text(v + "\n")


def test_discovery_identifies_receivers(tmp_path):
    usb = tmp_path / "usb"
    _fake_usb(usb, "1-1", "1df7", "3050", "RSP1B", "123ABC")
    _fake_usb(usb, "1-2", "1df7", "3000", "RSP1A")
    _fake_usb(usb, "1-3", "0456", "b673", "PlutoSDR")
    _fake_usb(usb, "1-4", "1d6b", "0002", "hub")
    devs = {d["sysfs"]: d for d in discovery.usb_devices(str(usb))}
    assert "RSP1B" in devs["1-1"]["model"] and "RSP1A" in devs["1-2"]["model"]
    assert devs["1-3"]["kind"] == "pluto" and devs["1-4"]["kind"] == "other"
    assert devs["1-1"]["node"] == "/dev/bus/usb/001/004"


def test_discovery_report_is_read_only_and_complete(tmp_path):
    usb = tmp_path / "usb"
    _fake_usb(usb, "1-1", "1df7", "3050", "RSP1B")
    dev = tmp_path / "dev"
    dev.mkdir()
    rep = discovery.run(run_dirs=[str(tmp_path)], usb_root=str(usb), dev=str(dev), check_native=False)
    d = rep.to_dict()
    secs = {i["section"] for i in d["items"]}
    assert {"platform", "usb"} <= secs
    assert any("RSP1B" in (i["what"] + i["detail"]) for i in d["items"])
    assert isinstance(rep.text(), str)
    rep2 = discovery.run(run_dirs=[], usb_root=str(tmp_path / "none"), dev=str(dev), check_native=False)
    assert any(i["level"] in ("warning", "problem") and "SDR" in i["what"] for i in rep2.to_dict()["items"])


def test_discovery_shows_lock_holder(tmp_path):
    l = locks.DeviceLock(str(tmp_path), "sdrconnect-127.0.0.1-5454", "m17link-home-receiver").acquire()
    try:
        rep = discovery.run(run_dirs=[str(tmp_path)], usb_root=str(tmp_path / "x"), dev=str(tmp_path),
                            check_native=False)
        assert "m17link-home-receiver" in json.dumps(rep.to_dict())
    finally:
        l.release()


def test_native_decoder_check_runs_in_subprocess():
    ok, detail = discovery.native_decoder()
    assert isinstance(ok, bool) and isinstance(detail, str)


# ---- station lifecycle with threads ---------------------------------------------------------------------------------
def test_station_starts_without_receiver_and_stops_cleanly(tmp_path):
    hs = HomeStation(make_cfg(tmp_path))
    time.sleep(0.5)
    ov = hs.overview()
    assert ov["receiver"]["status"] in ("NOT_RUNNING", "NOT_RESPONDING")
    assert all(c["state"] in ("running", "backing_off") for c in ov["components"])
    n = threading.active_count()
    hs.stop()
    time.sleep(0.2)
    assert threading.active_count() < n
