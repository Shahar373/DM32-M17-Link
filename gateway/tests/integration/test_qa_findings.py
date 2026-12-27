# SPDX-License-Identifier: MIT
"""The findings of the independent review (branch review/fp3-release-readiness, review/fp3/reports/gateway.md) as tests of this repository. SIMULATION."""
from __future__ import annotations

import asyncio
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time

import pytest
from conftest import TG

from m17link_vgw.core.gateway import Gateway
from m17link_vgw.core.messages import MessageError
from m17link_vgw.radio.base import RxFrame
from m17link_vgw.storage import Database

pytestmark = [pytest.mark.integration]
GATEWAY_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ADMIN = TG["admin_users"][0]


def upd(text, age, uid=ADMIN, n=1):
    return {"update_id": 900 + n, "message": {"message_id": n, "date": int(time.time() - age), "text": text, "from": {"id": uid, "first_name": "A"},
                                              "chat": {"id": uid, "type": "private"}}}


@pytest.fixture
def gw(make_cfg):
    g = Gateway(make_cfg("qa", telegram=TG, simulation={"enforce_arming": True}, radio={"tx_enabled": True}))
    yield g
    g.db.close()


def says(gw):
    rows = gw.db.all("SELECT kind, body FROM tg_outbox ORDER BY rowid")
    return [json.loads(r["body"])["text"] if r["kind"] == "reply" else r["body"] for r in rows]      # a reply is stored as JSON


@pytest.mark.parametrize("age", [6 * 3600, 90, -3600])            # hours old; a little old; from a "future" that a clock without a battery sees
def test_gw01_commands_that_waited_do_not_open_the_transmitter(gw, age):
    async def go():
        gw.set_inhibit(True, "test")
        await gw.telegram.handle_update(upd("/uninhibit", age))
        assert gw.gate.inhibited
        gw.set_inhibit(False, "test")
        await gw.telegram.handle_update(upd("/arm", age, n=2))
        await gw.telegram.handle_update(upd("/autonomy start 1", age, n=3))
        assert not gw.gate.armed and len([s for s in says(gw) if "לא בוצע" in s]) == 3
        await gw.telegram.handle_update(upd("/arm", 5, n=4))
        assert gw.gate.armed
        await gw.telegram.handle_update(upd("/disarm", age, n=5))             # stopping always counts
        assert not gw.gate.armed
        await gw.telegram.handle_update(upd("/inhibit", age, n=6))
        assert gw.gate.inhibited
    asyncio.run(go())


def test_gw01_old_texts_are_not_queued_and_a_late_one_lives_shorter(gw):
    async def go():
        await gw.telegram.handle_update(upd("/send N0HD go to point A", 7200))
        assert gw.db.scalar("SELECT COUNT(*) FROM messages") == 0
        await gw.telegram.handle_update(upd("/send N0HD near", 200, n=2))
        m = gw.db.one("SELECT * FROM messages")
        assert abs(m["expires_at"] - (time.time() - 200 + gw.cfg.messaging.ttl_s)) < 3
    asyncio.run(go())


def test_gw02_the_limit_is_the_radios(gw, monkeypatch):
    caps = gw.backend.capabilities()
    monkeypatch.setattr(gw.backend, "capabilities", lambda: caps)
    caps.text_max = 80
    with pytest.raises(MessageError) as e:
        gw.messages.create("N0HD", "ש" * 41, origin="web")
    assert e.value.code == "too_long" and gw.status()["text_max"] == 80
    assert gw.messages.create("N0HD", "ש" * 40, origin="web")["state"] == "QUEUED"


def test_gw02_the_dm32_says_80(make_cfg):
    from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
    cfg = make_cfg("dm", radio={"backend": "dm32"})
    assert Dm32SimBackend(cfg).capabilities().text_max == 80


def pos(sid="4X1ABC", rx=None, lat=32.0, **loc):
    return RxFrame("location", sid, "GW", location={"lat": lat, "lon": 34.8, "protocol": "t"} | loc, rx_time=rx or time.time(), simulated=True)


def test_gw04_at_least_62_seconds_is_never_valid(gw):
    now = time.time()
    gw.location.ingest(pos(rx=now, fix_time=now - 62), extra={"fix_time_kind": "d1_older"})
    p = gw.location.current("4X1ABC")
    assert p["status"] == "stale" and p["age_at_least"] and p["age_s"] >= 62


def test_gw05_a_position_from_a_wrong_clock_does_not_hide_a_new_one(gw):
    gw.set_location_switch("store_history", True, "test")
    gw.location.ingest(pos(lat=31.0))
    gw.db.execute("UPDATE positions SET rx_time=rx_time+3600")
    p = gw.location.current("4X1ABC")
    assert p["status"] == "lost" and p["age_s"] is None and p["clock_ahead"]
    gw.location.ingest(pos(lat=32.0))
    p = gw.location.current("4X1ABC")
    assert p["lat"] == 32.0 and p["status"] == "valid" and not p["out_of_order"]


def test_gw06_and_gw10_the_newest_rows_count_and_stay(gw):
    from m17link_vgw import fieldtelemetry as F
    now = time.time()
    with gw.db.lock:
        gw.db.conn.executemany("INSERT INTO positions(station_id,lat,lon,rx_time,source,out_of_order,dedup_key,simulated) VALUES('4X1ABC',32,34.8,?,'t',0,?,1)",
                               [(now - 60 * i, f"k{i}") for i in range(5200)])
    r = F._rows(gw, "4X1ABC")
    assert len(r) == 5000 and r[-1]["rx_time"] == pytest.approx(now) and r[0]["rx_time"] < r[-1]["rx_time"]
    assert gw.location.track("4X1ABC")[-1]["time"] == pytest.approx(now)
    gw.cfg.retention.max_db_mb = 0
    gw.db.kv_set("location.policy_since", 0)          # these rows count as stored under the switches, so they age out
    gw.db.used_mb = lambda: 1.0
    gw.retention()
    left = gw.db.one("SELECT COUNT(*) n, MAX(rx_time) t FROM positions")
    assert 1000 <= left["n"] < 5200 and left["t"] == pytest.approx(now)


def test_gw10_deleted_rows_are_not_counted_as_used(gw):
    with gw.db.lock:
        gw.db.conn.executemany("INSERT INTO events(at,level,kind,message) VALUES(?,?,?,?)", [(1.0, "info", "x", "y" * 400)] * 4000)
    full = gw.db.used_mb()
    gw.db.execute("DELETE FROM events")
    assert gw.db.used_mb() < full / 2


def test_gw07_stations_follows_the_same_rule_as_location(gw):
    async def go():
        gw.location.ingest(pos())
        gw.cfg.location.sharing_enabled = False
        await gw.telegram.handle_update(upd("/stations", 1))
        assert "מיקום לא משותף" in says(gw)[-1] and "km" not in says(gw)[-1]
    asyncio.run(go())


def test_gw08_a_locked_database_is_left_alone(tmp_path, monkeypatch):
    p = str(tmp_path / "x.sqlite3")
    d = Database(p)
    d.kv_set("inhibit", 1)
    d.close()
    real = sqlite3.connect
    lock = real(p, isolation_level=None)
    lock.execute("PRAGMA locking_mode=EXCLUSIVE")
    lock.execute("BEGIN EXCLUSIVE")
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, **(k | {"timeout": .1})))
    with pytest.raises(sqlite3.OperationalError):
        Database(p)
    lock.close()
    assert not [f for f in os.listdir(tmp_path) if "corrupt" in f] and Database(p).kv_get("inhibit") == 1
    broken = tmp_path / "b.sqlite3"
    broken.write_bytes(b"not a database" * 100)
    assert Database(str(broken)).recovered_from                           # a damaged one is still set aside


def test_gw09_the_same_number_and_text_much_later_is_new(gw):
    t = time.time() - 6 * 86400
    got = [gw.messages.inbound(RxFrame("text", "4X1ABC", "GW", text="OK", vd_id=7, rx_time=t + d, simulated=True)) for d in (0, 10, 5 * 86400, 5 * 86400 + 30)]
    assert [g is not None for g in got] == [True, False, True, False]


def test_a_receipt_for_what_was_never_sent_and_a_late_refusal(gw):
    m = gw.messages.create("N0HD", "x", origin="web")
    rel = {"wire_id": 5, "tx": 0}
    gw.db.update("messages", "id", m["id"], {"evidence": json.dumps({"reliable": rel})})
    assert gw.messages.acknowledged_wire("N0HD", 5) == "ignored:not_sent_yet" and gw.messages.get(m["id"])["state"] == "QUEUED"
    gw.db.update("messages", "id", m["id"], {"state": "DELIVERY_UNKNOWN", "evidence": json.dumps({"reliable": rel | {"tx": 1}})})
    assert gw.messages.acknowledged_wire("N0HD", 5, 2) == "rejected" and gw.messages.get(m["id"])["state"] == "FAILED"


# ---- m17gw and the system-wide scripts ------------------------------------------------------------------------------------------------
def test_gw12_the_database_is_never_replaced_under_a_running_gateway(tmp_path, monkeypatch):
    unit = "m17link-gateway@dm32.service"
    monkeypatch.setenv("HOME", str(tmp_path))
    ld = importlib.machinery.SourceFileLoader("m17gw_qa", os.path.join(GATEWAY_DIR, "deployment/oldsdr/m17gw"))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader("m17gw_qa", ld))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    ld.exec_module(m)
    running, replaced, stuck = {unit}, [], []

    def sd(*a, timeout=60):
        if a[0] == "stop" and not stuck:
            running.discard(a[1])
        if a[0] in ("start", "restart"):
            running.add(a[1])
        up = a[0] == "is-active" and a[1] in running
        return subprocess.CompletedProcess(a, 0 if a[0] != "is-active" or up else 3, "active" if up else "", "")
    copy = m.shutil.copy2
    monkeypatch.setattr(m, "sd", sd)
    monkeypatch.setattr(m.shutil, "copy2", lambda a, b, **k: (replaced.append(sorted(running)) if str(b).endswith(".restoring") else None, copy(a, b, **k))[1])
    monkeypatch.setattr(m, "health", lambda *a: {"ok": True, "version": "x"})
    data = m.BASE / "data"
    data.mkdir(parents=True)
    m.config_of("dm32").write_text(f'[gateway]\ndata_dir = "{data}"\n')
    (m.RELEASES / "m17link-vgw-two/lib").mkdir(parents=True)
    saved = m.BACKUPS / "b"
    saved.mkdir(parents=True)
    for f in (data / "gateway.sqlite3", saved / "gateway.sqlite3"):
        c = sqlite3.connect(f)
        c.executescript("CREATE TABLE messages(x); CREATE TABLE meta(key, value);")
        c.close()
    m.point("m17link-vgw-two")
    before = {"profile": "dm32", "release": "m17link-vgw-two",
              "before": {"release": "m17link-vgw-two", "units": [unit], "backup": str(saved), "profile": "dm32"}}
    m.STATE.write_text(json.dumps(before))
    m.rollback(True, True)
    assert replaced == [[]] and running == {unit}
    stuck.append(1)                                                        # a service that does not stop: nothing is replaced
    m.STATE.write_text(json.dumps(before))
    with pytest.raises(SystemExit):
        m.rollback(True, True)
    assert replaced == [[]]


OLD, NEW = "m17link-vgw-old", "m17link-vgw-new"


@pytest.mark.parametrize("raised", [True, False])
def test_gw03_an_automatic_rollback_leaves_a_gateway_that_starts(tmp_path, raised):
    root, src = tmp_path / "root", os.path.join(GATEWAY_DIR, "deployment/raspberry-pi")
    opt, data, etc = root / "opt/m17link-gateway", root / "var/lib/m17link-gateway/vehicle", root / "etc/m17link-gateway"
    new = tmp_path / NEW
    for d in (opt / "releases" / OLD, opt / "releases" / NEW, new):
        shutil.copytree(src, d / "deployment/raspberry-pi")
        py = d / "venv/bin/python"
        py.parent.mkdir(parents=True)
        py.write_text(f'#!/bin/sh\nPYTHONPATH="{GATEWAY_DIR}/vgw" exec "{sys.executable}" "$@"\n')
        py.chmod(0o755)
    (opt / "current").symlink_to(f"releases/{OLD}")
    data.mkdir(parents=True)
    etc.mkdir(parents=True)
    cfg = f'[gateway]\ncallsign = "GW1TST"\ndata_dir = "{data}"\n'
    (etc / "vehicle-gateway.toml").write_text(cfg)
    db = str(data / "gateway.sqlite3")
    d = Database(db)
    d.kv_set("mark", 1)
    v = d.version()
    d.close()
    sql = f"UPDATE meta SET value='{v + int(raised)}' WHERE key='schema_version'"
    (new / "deployment/raspberry-pi/install.sh").write_text(
        f'. "$(dirname "$0")/common.sh"\necho {OLD} > "$OPT/previous"\nln -sfn releases/{NEW} "$OPT/current.new" && mv -Tf "$OPT/current.new" "$CURRENT"\n'
        f'echo "# changed" >> "$CONFIG"\n"{sys.executable}" - "$DATA/gateway.sqlite3" <<E\nimport sqlite3, sys\nc = sqlite3.connect(sys.argv[1])\n'
        f'c.execute("{sql}"); c.execute("INSERT OR REPLACE INTO kv(key,value) VALUES(\'later\',\'1\')"); c.commit()\nE\nexit 1\n')
    env = os.environ | {"M17VGW_ROOT": str(root), "PYTHONDONTWRITEBYTECODE": "1"}

    def sh(p, *a):
        return subprocess.run(["sh", str(p), *map(str, a)], env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    r = sh(new / "deployment/raspberry-pi/upgrade.sh", "--yes")
    assert r.returncode and f"{OLD} restored" in r.stderr, r.stdout + r.stderr
    d = Database(db)
    assert d.kv_get("mark") == 1 and (d.kv_get("later") is None) == raised              # what came since is lost only when it has to be
    d.close()
    assert os.readlink(opt / "current").endswith(OLD) and (etc / "vehicle-gateway.toml").read_text() == cfg
    b = next((root / "var/lib/m17link-gateway/vehicle-backups").iterdir())
    r = sh(opt / "releases" / OLD / "deployment/raspberry-pi/rollback.sh", "--restore-db", b, "--yes")       # the documented form
    assert r.returncode == 0 and os.readlink(opt / "current").endswith(OLD), r.stdout + r.stderr
    r = sh(opt / "releases" / OLD / "deployment/raspberry-pi/rollback.sh", "--restore-db", tmp_path / "none", "--yes")
    assert r.returncode and "not found" in r.stderr


def test_rollback_sh_does_not_stop_a_gateway_for_a_release_that_would_not_start(tmp_path):
    """The older release refuses a section that is newer than it (as FP2.1 does with [hdlive]): said before anything is stopped or changed."""
    root, src = tmp_path / "root", os.path.join(GATEWAY_DIR, "deployment/raspberry-pi")
    opt, etc = root / "opt/m17link-gateway", root / "etc/m17link-gateway"
    for n, code in ((OLD, "echo 'hdlive: Extra inputs are not permitted' >&2; exit 1"), (NEW, "exit 0")):
        shutil.copytree(src, opt / "releases" / n / "deployment/raspberry-pi")
        py = opt / "releases" / n / "venv/bin/python"
        py.parent.mkdir(parents=True)
        py.write_text(f"#!/bin/sh\n{code}\n")
        py.chmod(0o755)
    (opt / "current").symlink_to(f"releases/{NEW}")
    etc.mkdir(parents=True)
    (etc / "vehicle-gateway.toml").write_text("[hdlive]\nenabled = true\n")
    r = subprocess.run(["sh", str(opt / "releases" / NEW / "deployment/raspberry-pi/rollback.sh"), "--to", OLD, "--yes"], capture_output=True, text=True, timeout=60,
                       env=os.environ | {"M17VGW_ROOT": str(root)})
    assert r.returncode and "does not accept" in r.stderr and "Extra inputs" in r.stderr, r.stdout + r.stderr
    assert os.readlink(opt / "current").endswith(NEW) and (etc / "vehicle-gateway.toml").read_text().startswith("[hdlive]")
