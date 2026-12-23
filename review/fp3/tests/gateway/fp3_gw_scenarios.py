# SPDX-License-Identifier: MIT
"""Scenarios of the FP3 gateway review, run in a process of their own against one reviewed worktree:

    python fp3_gw_scenarios.py <worktree> <temporary directory> <scenario>

SIMULATION / HOST only: fake radio, the repository's own DM32 simulator, the in-memory Telegram mock. Any attempt to reach
an address other than loopback raises. The last line printed is ``RESULT <json>``; the tests assert on it."""
from __future__ import annotations

import asyncio
import json
import os
import random
import socket
import sqlite3
import struct
import sys
import time

TREE, TMP, NAME = sys.argv[1:4]
sys.path[:0] = [os.path.join(TREE, "gateway", "vgw"), os.path.join(TREE, "gateway", "tests", "fixtures")]
os.environ["M17LINK_RUN_DIR"] = os.path.join(TMP, "locks")

import m17link_vgw  # noqa: E402,F401  (adds the repository's sibling packages)
from vgw_fakes import FakeRadio, wait_for  # noqa: E402

from m17link import vdata  # noqa: E402
from m17link.telemetry import locv2d  # noqa: E402
from m17link_vgw import fieldtelemetry  # noqa: E402
from m17link_vgw.config import load  # noqa: E402
from m17link_vgw.core.gateway import Gateway  # noqa: E402
from m17link_vgw.radio.base import RxFrame, SignalReport  # noqa: E402
from m17link_vgw.services import system  # noqa: E402
from m17link_vgw.storage import SCHEMA_VERSION, Database, SchemaTooNew  # noqa: E402
from m17link_vgw.telegram.transport import MockTransport  # noqa: E402

_connect = socket.socket.connect


def _local_only(self, addr):
    if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
        raise OSError("the review tests never use the network")
    return _connect(self, addr)


socket.socket.connect = _local_only


async def _probe(host, port, timeout=3.0):
    return True, 1.0, "fake probe"


system.tcp_probe = _probe

GW, FIELD, ADMIN, USER, CHAT = "GW1TST", "4X1ABC", 1000, 1001, 5001


def merge(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def cfg(sub="gw", **sections):
    return load(None, merge({"gateway": {"data_dir": os.path.join(TMP, sub), "callsign": GW, "latitude": 31.8969,
                                         "longitude": 35.0095},
                             "radio": {"min_tx_gap_s": 0.1}, "telegram": {"enabled": False},
                             "security": {"auth_required": False}}, sections))


def tg(**kw):
    return {"enabled": True, "mode": "mock", "allowed_users": [USER], "admin_users": [ADMIN],
            "routes": [{"chat_id": CHAT, "station": FIELD}], **kw}


def d1_frame(lat, lon, age, vd_id, rx=None):
    body = locv2d.encode(fix=locv2d.FIX_3D, lat=lat, lon=lon, age_s=age, alt_m=30)
    b = bytes([vdata.MAGIC, vdata.LOCATION, 0]) + struct.pack(">H", vd_id) + bytes([len(body)]) + body
    return RxFrame("rc23", FIELD, GW, payload=b + struct.pack(">H", vdata.crc16(b)), rx_time=rx or time.time(),
                   simulated=True, raw_id="t", signal=SignalReport())


def loc_frame(lat, lon, rx, fix=None):
    return RxFrame("location", FIELD, GW, location={"lat": lat, "lon": lon, "fix_valid": True, "fix_time": fix,
                                                    "protocol": "test"}, rx_time=rx, simulated=True)


# ---- Telegram updates that waited while the gateway was away ------------------------------------------------------------
async def stale_telegram():
    """The gateway was off for six hours. Meanwhile an administrator sent /arm and a user sent a text."""
    api = MockTransport()
    for uid, text in ((ADMIN, "/arm"), (USER, "go to point A now")):
        api.user_says(uid, text, chat_id=CHAT)
    for u in api._updates:
        u["message"]["date"] -= 6 * 3600
    radio = FakeRadio(physical=True)
    g = Gateway(cfg(radio={"backend": "dm32", "tx_enabled": True}, telegram=tg()), backend=radio, telegram_transport=api)
    armed_before = g.gate.armed
    await g.start()
    try:
        await wait_for(lambda: g.telegram.counters["updates"] == 2, what="updates read")
        await asyncio.sleep(2.0)
        return {"armed_before_start": bool(armed_before), "updates": g.telegram.counters["updates"],
                "armed": bool(g.gate.armed), "transmitted": [t["text"] for t in radio.transmissions if t["text"]],
                "ttl_s": g.cfg.messaging.ttl_s}
    finally:
        await g.stop()


async def restart_guard():
    """Arming is not kept over a restart, the inhibit is, and what waited is held."""
    c = cfg(radio={"backend": "dm32", "tx_enabled": True})
    g = Gateway(c, backend=FakeRadio(physical=True))
    await g.start()
    armed = g.arm_tx("t").allowed
    g.disarm_tx("t")
    mid = g.messages.create(FIELD, "waiting", origin="web")["id"]
    g.arm_tx("t")
    g.set_inhibit(True, "t")
    await g.stop()
    r = FakeRadio(physical=True)
    g = Gateway(c, backend=r)
    await g.start()
    await asyncio.sleep(0.5)
    out = {"was_armed": armed, "armed": bool(g.gate.armed), "inhibited": bool(g.gate.inhibited),
           "held": bool(g.messages.get(mid)["held"]), "tx": len(r.transmissions)}
    g.set_inhibit(False, "t")
    g.arm_tx("t")
    await asyncio.sleep(1.0)
    out["tx_after_arming_again"] = len(r.transmissions)
    await g.stop()
    return out


# ---- the text limit of the DM32 --------------------------------------------------------------------------------------
async def dm32_text_limit():
    from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
    c = cfg(radio={"backend": "dm32", "tx_enabled": True}, messaging={"ttl_s": 120, "retry_backoff_s": 1.0},
            field={"station": FIELD})
    be = Dm32SimBackend(c, stations=(FIELD,))
    g = Gateway(c, backend=be)
    await g.start()
    try:
        await wait_for(lambda: be.state == "connected", timeout=10, what="connected")
        g.arm_tx("t")
        out = {"configured_limit": c.messaging.max_text_bytes, "sdk_limit": vdata.TEXT_MAX}
        for key, text in (("fits", "a" * 80), ("long", "הגענו לנקודת המפגש, אנחנו ממתינים לכם ליד הכביש הראשי")):
            out[key + "_bytes"] = len(text.encode())
            try:
                mid = g.messages.create(FIELD, text, origin="web")["id"]
            except Exception as e:  # noqa: BLE001
                out[key] = f"refused: {e}"
                continue
            await wait_for(lambda: g.messages.get(mid)["state"] in ("TRANSMITTED", "ACKNOWLEDGED", "FAILED",
                                                                      "DELIVERY_UNKNOWN"), timeout=25, what=key)
            m = g.messages.get(mid)
            out[key], out[key + "_error"], out[key + "_attempts"] = m["state"], m["error"], m["attempts"]
        return out
    finally:
        await g.stop()


# ---- the real serial transport on a pseudo-terminal --------------------------------------------------------------------------
async def pty_unplug():
    """The production backend with pyserial on a pty whose other end is the simulated radio. The "cable" (the pty and its
    by-id style link) goes away and comes back several times, once with half a frame and noise before the loss."""
    import threading
    import tty

    import serial
    serial.Serial._update_dtr_state = serial.Serial._update_rts_state = lambda self: None     # a pty has no such lines

    from m17link_gateway.simworld import SimWorld
    from m17link_vgw.radio.dm32 import Dm32SerialBackend
    link = os.path.join(TMP, "usb-radio")
    world = SimWorld(GW, [FIELD], seed=3, gateway_operator_auto=True, gateway_radio={"report_channel": True})
    radio = world.gateway_radio
    stop = threading.Event()
    port = {"fd": None}
    lock = threading.Lock()

    def plug():
        m, sl = os.openpty()
        tty.setraw(sl)
        os.set_blocking(m, False)
        os.symlink(os.ttyname(sl), link)
        port["slave"] = sl
        with lock:
            port["fd"] = m

    def pull(noise=b""):
        with lock:
            m, port["fd"] = port["fd"], None
            if noise:
                os.write(m, noise)
        time.sleep(0.05)
        os.unlink(link)
        os.close(port["slave"])
        os.close(m)

    def pump():
        while not stop.is_set():
            world.tick()
            with lock:
                if port["fd"] is not None:
                    try:
                        b = os.read(port["fd"], 4096)
                        if b:
                            radio.write(b)
                    except OSError:
                        pass
                    out = radio.read()
                    if out:
                        try:
                            os.write(port["fd"], out)
                        except OSError:
                            pass
            time.sleep(0.003)
    plug()
    th = threading.Thread(target=pump, daemon=True)
    th.start()
    c = cfg(radio={"backend": "dm32", "tx_enabled": True, "dm32": {"port": link, "lock_dir": os.path.join(TMP, "l")}},
            field={"station": FIELD})
    be = Dm32SerialBackend(c, device_simulated=True)
    g = Gateway(c, backend=be)
    heard = world.station(FIELD).log
    out = {"rounds": []}
    await g.start()
    try:
        await wait_for(lambda: be.state == "connected", timeout=15, what="connected")
        threads0 = threading.active_count()
        for i in range(3):
            t0 = time.monotonic()
            pull(b"\xc0\x00\x01\x02half a frame" if i == 1 else b"")
            await wait_for(lambda: be.state != "connected", timeout=15, what="loss noticed")
            lost = time.monotonic() - t0
            waiting = g.messages.create(FIELD, f"while unplugged {i}", origin="web")["id"]
            await asyncio.sleep(0.3)
            t0 = time.monotonic()
            plug()
            await wait_for(lambda: be.state == "connected", timeout=40, what="reconnected")
            out["rounds"].append({"lost_s": round(lost, 1), "back_s": round(time.monotonic() - t0, 1),
                                  "waited": g.messages.get(waiting)["state"]})
        out["armed"] = bool(g.gate.armed)
        out["heard_unarmed"] = len(heard.received)
        g.arm_tx("t")
        await wait_for(lambda: len(heard.received) >= 3, timeout=40, what="all sent after arming")
        await asyncio.sleep(1.0)
        out["heard"] = sorted(t["text"] for t in heard.received)
        for _ in range(100):        # a thread may still be on its way out; one that leaked stays
            out["thread_growth"] = threading.active_count() - threads0
            if out["thread_growth"] <= 0:
                break
            await asyncio.sleep(0.1)
        return out
    finally:
        await g.stop()
        stop.set()
        th.join(2)
        world.close()


# ---- positions ---------------------------------------------------------------------------------------------------------
async def d1_saturated_age():
    g = Gateway(cfg(field={"station": FIELD}, telegram=tg(), location={"sharing_enabled": True}),
                telegram_transport=MockTransport())
    r = g.rc23.ingest(d1_frame(32.0853, 34.7818, 90 * 60, 1))       # the fix is 90 minutes old: D1 says "62 s or older"
    rep = g.rc23.reports(FIELD, "d1")[0]
    p = g.location.current(FIELD)
    api = g.telegram.api
    api.user_says(USER, f"/location {FIELD}", chat_id=CHAT)
    for u in await api.get_updates(0, 0):
        await g.telegram.handle_update(u)
    while await g.telegram.flush():
        pass
    g.db.close()
    return {"accepted": r["accepted"], "report_older": rep["fields"]["age_older"], "status": p["status"],
            "fix_known": p["fix_known"], "age_s": p["age_s"], "says_older": "older" in json.dumps(p),
            "telegram": [m.get("text") or [m["lat"], m["lon"]] for m in api.sent]}


async def stations_when_sharing_is_off():
    api = MockTransport()
    g = Gateway(cfg(telegram=tg(), location={"sharing_enabled": False}), telegram_transport=api)
    g.location.ingest(loc_frame(31.9969, 35.0095, time.time()))
    for text in (f"/location {FIELD}", "/stations"):
        api.user_says(USER, text, chat_id=CHAT)
    for u in await api.get_updates(0, 0):
        await g.telegram.handle_update(u)
    while await g.telegram.flush():
        pass
    g.db.close()
    return {"location": api.sent[0]["text"], "stations": api.sent[1]["text"]}


async def many_positions():
    """The sixth thousand of positions of one station inside the retention window."""
    g = Gateway(cfg(field={"station": FIELD}))
    now = time.time()
    n = 5200
    with g.db.tx():
        for i in range(n):
            t = now - (n - i) * 60 + 30
            g.db.insert("positions", {"station_id": FIELD, "lat": 31.0 + i * 1e-4, "lon": 35.0, "rx_time": t,
                                      "fix_time": t, "source": "vd-location-d1", "dedup_key": f"k{i}"})
    g.stations.touch(FIELD, kind="location", at=now)
    newest = g.location.current(FIELD)
    card = fieldtelemetry.card(g, FIELD)
    points = fieldtelemetry.history(g, FIELD)["points"]
    g.db.close()
    return {"positions": n, "retention_days": g.cfg.retention.positions_days, "newest_age_s": newest["age_s"],
            "newest_status": newest["status"], "card_report_age_s": card["report_age_s"]["value"],
            "card_status": card["position_status"]["value"], "newest_km": newest["distance_m"] / 1000,
            "card_km": card["distance_m"]["value"] / 1000, "history_newest_age_s": now - points[-1]["t"]}


async def clock_stepped_back():
    """A Pi without an RTC: positions stored while the clock ran 1 h ahead, then NTP puts it right."""
    g = Gateway(cfg())
    now = time.time()
    g.location.ingest(loc_frame(31.0, 35.0, now + 3600))
    old = g.location.current(FIELD)
    g.location.ingest(loc_frame(32.0, 35.0, now))
    cur = g.location.current(FIELD)
    g.db.close()
    return {"old_status": old["status"], "current_lat": cur["lat"], "current_age_s": cur["age_s"],
            "current_status": cur["status"]}


async def fuzz_d1():
    rnd = random.Random(20261223)
    g = Gateway(cfg(field={"station": FIELD}))
    bad, garbage = [], 0
    for i in range(150):
        lat, lon = rnd.uniform(-89.9, 89.9), rnd.uniform(-179.9, 179.9)
        r = g.rc23.ingest(d1_frame(lat, lon, 0, i + 1, rx=time.time() + i * 0.001))
        p = g.location.current(FIELD)
        if not r["accepted"] or abs(p["lat"] - lat) > 1e-3 or abs(p["lon"] - lon) > 1e-3:
            bad.append([lat, lon])
    before = g.db.scalar("SELECT COUNT(*) FROM positions")
    for i in range(300):
        f = d1_frame(31.5, 35.1, 0, 1000 + i)
        b = bytearray(f.payload)
        for _ in range(rnd.randint(1, 4)):
            b[rnd.randrange(len(b))] ^= 1 << rnd.randrange(8)
        if bytes(b) == bytes(f.payload):
            continue
        f.payload = bytes(b[:rnd.randint(0, len(b))]) if rnd.random() < 0.3 else bytes(b)
        garbage += bool(g.rc23.ingest(f)["accepted"])
    after = g.db.scalar("SELECT COUNT(*) FROM positions")
    g.db.close()
    return {"bad": bad, "garbage_accepted": garbage, "stored_from_garbage": after - before}


# ---- inbound duplicates --------------------------------------------------------------------------------------------------
async def inbound_dedup():
    g = Gateway(cfg())
    now = time.time()

    def rx(at):
        return g.messages.inbound(RxFrame("text", FIELD, GW, text="OK", vd_id=7, rx_time=at, simulated=True))
    out = {"window_s": g.cfg.messaging.dedup_window_s, "first": bool(rx(now - 5 * 86400)),
           "retry_10s": bool(rx(now - 5 * 86400 + 10)), "five_days_later": bool(rx(now))}
    g.db.close()
    return out


# ---- outbound under random faults ----------------------------------------------------------------------------------------
async def random_outcomes():
    """Seeded mix of radio results. No message may reach the radio more than its attempts allow, never after an unknown
    result, never while inhibited or disarmed."""
    from m17link_vgw.radio.base import TxResult
    rnd = random.Random(7)
    radio = FakeRadio(physical=True)
    log, bad = [], []
    c = cfg(radio={"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": 0.1},
            messaging={"retry_backoff_s": 1.0, "max_attempts": 3})
    c.radio.max_tx_per_hour = 100000
    c.radio.max_airtime_s_per_hour = 1e9
    g = Gateway(c, backend=radio)
    unknown = set()

    async def transmit(frame):
        if frame.ref in unknown:
            bad.append(("again after unknown", frame.ref))
        if not g.gate.armed or g.gate.inhibited:
            bad.append(("while blocked", frame.ref))
        log.append(frame.ref)
        await asyncio.sleep(0)
        k = rnd.choice(("ok", "ok", "fail", "ambiguous", "raise"))
        if k == "raise":
            raise RuntimeError("cable")
        if k == "ambiguous":
            unknown.add(frame.ref)
        return TxResult(k == "ok", time.time(), time.time(), 0.1, k, simulated=False, ambiguous=k == "ambiguous")
    radio.transmit = transmit
    await g.start()
    g.arm_tx("t")
    ids = []
    for i in range(25):
        ids.append(g.messages.create(FIELD, f"m{i}", origin="web")["id"])
        x = rnd.random()
        if x < 0.1:
            g.disarm_tx("t")
        elif x < 0.2:
            g.set_inhibit(True, "t")
        else:
            g.set_inhibit(False, "t")
            g.arm_tx("t")
        await asyncio.sleep(0.02)
    g.set_inhibit(False, "t")
    g.arm_tx("t")
    done = ("TRANSMITTED", "FAILED", "DELIVERY_UNKNOWN")
    try:
        await wait_for(lambda: all(g.messages.get(i)["state"] in done for i in ids), timeout=30, what="all finished")
    finally:
        states = [g.messages.get(i)["state"] for i in ids]
        await g.stop()
    return {"bad": bad, "max_sends": max(log.count(i) for i in ids), "sent": len(log), "unknown": len(unknown),
            "states": {s: states.count(s) for s in set(states)}, "transmissions_unexpected": len(set(log) - set(ids))}


# ---- database ------------------------------------------------------------------------------------------------------------
async def locked_database():
    p = os.path.join(TMP, "x.sqlite3")
    d = Database(p)
    d.kv_set("tx.inhibited", True)
    d.close()
    c = sqlite3.connect(p, isolation_level=None)       # another program holds the file for a while (not corruption)
    c.execute("PRAGMA locking_mode=EXCLUSIVE")
    c.execute("BEGIN EXCLUSIVE")
    real = sqlite3.connect
    import m17link_vgw.storage as st
    st.sqlite3.connect = lambda *a, **k: real(*a, **{**k, "timeout": 0.3})       # shorten the wait only
    err = ""
    try:
        d2 = Database(p)
        inh, rec = d2.kv_get("tx.inhibited"), d2.recovered_from
    except Exception as e:  # noqa: BLE001
        err, inh, rec = repr(e), None, None
    return {"files": sorted(os.listdir(TMP)), "recovered_from": rec, "inhibit_after": inh, "error": err}


async def migration_power_cut():
    """Every migration cut at every statement: the file must open again and finish the migration."""
    import m17link_vgw.storage as st
    bad = []
    n = 0
    for v in range(2, SCHEMA_VERSION + 1):
        for k in range(len(st.MIGRATIONS[v]) + 1):
            n += 1
            p = os.path.join(TMP, f"m{v}_{k}.sqlite3")
            with open(p, "wb"):
                pass
            os.unlink(p)
            c = sqlite3.connect(p, isolation_level=None)
            c.execute("PRAGMA journal_mode=WAL")
            for w in range(1, v):
                for s in st.MIGRATIONS[w]:
                    c.execute(s)
            c.execute("INSERT INTO meta VALUES('schema_version',?)", (str(v - 1),))
            c.execute("INSERT INTO kv VALUES('tx.inhibited','true')")
            c.execute("BEGIN IMMEDIATE")
            for s in st.MIGRATIONS[v][:k]:
                c.execute(s)
            # power cut: copy the files as they are on disk, uncommitted
            q = p + ".cut"
            for e in ("", "-wal"):
                if os.path.exists(p + e):
                    with open(p + e, "rb") as a, open(q + e, "wb") as b:
                        b.write(a.read())
            c.close()
            d = Database(q)
            if d.version() != SCHEMA_VERSION or not d.kv_get("tx.inhibited") or d.recovered_from:
                bad.append([v, k])
            d.close()
    return {"cuts": n, "bad": bad}


async def newer_schema():
    p = os.path.join(TMP, "gateway.sqlite3")
    d = Database(p)
    d.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(SCHEMA_VERSION + 1),))
    d.close()
    try:
        Database(p)
        return {"opened": True}
    except SchemaTooNew as e:
        return {"opened": False, "error": str(e), "files": sorted(os.listdir(TMP))}


async def size_cap():
    g = Gateway(cfg())
    now = time.time()
    with g.db.tx():
        for i in range(20000):
            g.db.insert("positions", {"station_id": FIELD, "lat": 31.0, "lon": 35.0, "rx_time": now - 20000 + i,
                                      "source": "vd-location-d1" + "x" * 60, "dedup_key": f"k{i}" + "y" * 80})
    g.db.checkpoint()
    before = g.db.size_mb()
    g.cfg.retention.max_db_mb = before * 0.95                 # 5 % over the cap
    r = g.retention()
    out = {"before_mb": round(before, 2), "cap_mb": round(before * 0.95, 2), "after_mb": round(g.db.size_mb(), 2),
           "left": g.db.scalar("SELECT COUNT(*) FROM positions"), "trims": r["size_trims"]}
    g.db.close()
    return out


async def data_section():
    try:
        c = load(os.path.join(TMP, "c.toml"))
        return {"loaded": True, "enabled": bool(getattr(getattr(c, "hddata", None), "enabled", False))}
    except Exception as e:  # noqa: BLE001
        return {"loaded": False, "error": str(e)[:300]}


# ---- HD DATA in both directions (integration/fp3-gateway), against the branch's own simulated radio --------------------------------
async def _hd(body, before=lambda b: None, **hd):
    from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
    c = cfg("hd", radio={"backend": "dm32", "tx_enabled": True}, field={"station": FIELD},
            hddata={"enabled": True, "source": "dm32", "partner": "N0HD", "transmit": True, **hd})
    b = Dm32SimBackend(c)
    before(b)
    g = Gateway(c, backend=b)
    await g.start()
    try:
        await wait_for(lambda: g.hddata.session.tx_problem() in ("", "not_armed"), timeout=20, what="HELLO")
        send = lambda kind, **v: asyncio.to_thread(g.hddata.send, kind, **v)     # noqa: E731
        job = lambda i: next(t for t in g.hddata.session.transfers() if t["id"] == i)     # noqa: E731
        return await body(g, b, g.hddata.session, send, job)
    finally:
        await g.stop()


async def hd_waiting_too_long():
    """Two positions wait because nobody armed TX. The limit for waiting (here 2 s) passes; then a person arms TX for something else."""
    async def body(g, b, s, send, job):
        s.queue_ttl_s = s.station.STALE_S = 2.0            # the second: from 5050cc6 on, the library's own rule
        i = (await send("position", lat=31.9, lon=35.0))["id"]
        j = (await send("position", lat=31.8, lon=35.1))["id"]
        await asyncio.sleep(5)
        out = {"after_the_limit": [job(i)["state"], job(j)["state"]], "bursts_before": b.hd_radio.radio.stats["bursts"]}
        g.arm_tx("t")
        await asyncio.sleep(8)
        return out | {"bursts": b.hd_radio.radio.stats["bursts"], "at_the_partner": len(b.hd_radio.remote.inbox())}
    return await _hd(body)


async def hd_radio_of_64_frames():
    """The radio of the host contract, revision 1: HELLO says 64 frames. A long text needs more in one block. Then a short text."""
    def small(b):
        from m17link_hd import rawif
        say = b.hd_radio.wire.write
        b.hd_radio.wire.write = None
        real = b.hd_radio.radio._message

        def message(op, x):
            if op == rawif.HELLO:
                r = b.hd_radio.radio
                flags = rawif.CAP_SIMULATED | rawif.CAP_TX | rawif.CAP_ARMED * r.armed | getattr(rawif, "CAP_STATUS", 0)
                return say(rawif.pack(rawif.HELLO_REPLY, bytes([1, flags, 64, 4])))
            return real(op, x)
        b.hd_radio.radio._message, b.hd_radio.wire.write = message, say

    async def body(g, b, s, send, job):
        g.arm_tx("t")
        i = (await send("text", text="x" * 2900, mcs=3))["id"]
        await asyncio.sleep(6)
        alive = s._thread.is_alive()
        out = {"thread_alive": alive, "big": job(i)["state"], "bursts": b.hd_radio.radio.stats["bursts"]}
        try:
            k = (await send("text", text="short"))["id"]
            await asyncio.sleep(8)
            out["short"] = job(k)["state"]
        except Exception as e:  # noqa: BLE001
            out["short"] = f"{type(e).__name__}: {e}"
        return out
    return await _hd(body, small)


res = asyncio.run(globals()[NAME]())
print("RESULT " + json.dumps(res, default=str))
