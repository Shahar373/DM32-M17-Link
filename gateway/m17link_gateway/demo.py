# SPDX-License-Identifier: MIT
"""The offline demo (docs/phase10/OFFLINE_SIMULATION.md). SIMULATION only: virtual radios, a mock Telegram, no RF,
no Internet.

  python -m m17link_gateway demo                 the dashboard with simulated stations (manual authorization)
  python -m m17link_gateway demo --scenario      ... and some background traffic
  python -m m17link_gateway demo-check [--json]  every scenario, headless, with a pass/fail report

Scenarios: the main flow (radio A in Hebrew -> gateway -> database -> dashboard event -> Telegram -> reply -> queue
-> authorization -> radio A -> delivery state), a file from radio B, a voice message, a gateway restart, a radio
disconnect, a Telegram outage, message expiry, a duplicate Telegram update, concurrent Telegram users, queue
overflow, and a corrupted voice message.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
import traceback

from . import config as C
from .core import wait_until

ADMIN, OPER = 1001, 1002


def demo_config(data_dir: str, auto: bool = False, port: int = 8017) -> C.Config:
    return C.from_dict({
        "gateway": {"data_dir": data_dir, "callsign": "4X1GW", "name": "M17Link demo gateway"},
        "radio": {"transport": "simulation"},
        "authorization": {"mode": "simulated-auto" if auto else "manual"},
        "telegram": {"enabled": True, "mode": "mock", "allowed_users": [ADMIN, OPER], "admins": [ADMIN],
                     "readonly": [1003], "notify_users": [ADMIN], "rate_limit_per_min": 60},
        "simulation": {"stations": ["4X1AAA", "4X1BBB", "4X1CCC"], "seed": 7},
        "api": {"port": port}})


def open_station_files(gw) -> None:
    """Open every simulated station's file endpoint, so a station acknowledges a file or voice message sent to it
    even if it never sent one itself. SIMULATION only: the stations' operators are simulated too."""
    sim = gw.core.sim
    if sim is None:
        return
    with gw.core.lock:
        for st in sim.stations.values():
            st.files()


def run_scenario(gw, stop: threading.Event | None = None) -> None:
    """Background traffic for the live demo: stations talk now and then (SIMULATION)."""
    lines = [("4X1AAA", "שלום מהשטח, הכל תקין 73"), ("4X1BBB", "Checking in from the hill, QSL?"),
             ("4X1CCC", "בדרך הביתה, אחזור אליך"), ("4X1AAA", "QRX 5 min")]
    time.sleep(2)
    for i, (cs, text) in enumerate(lines):
        if stop is not None and stop.is_set():
            return
        with gw.core.lock:
            gw.core.sim.station(cs).send(gw.cfg.gateway.callsign, text)
        if i == 1:
            gw.core.sim.sim_stream("4X1BBB", frames=65535, frames_bad=412, lich_bad=9, bits_corrected=5200,
                                   rssi_avg_dbm=-101, scaled=True)
        time.sleep(4)


# ---- headless check ---------------------------------------------------------------------------------------------
class Check:
    def __init__(self, base: str):
        self.base = base
        self.results: list[dict] = []

    def run(self, name: str, fn) -> None:
        d = os.path.join(self.base, name.replace(" ", "_"))
        t0 = time.monotonic()
        try:
            detail = fn(d) or ""
            ok = True
        except AssertionError as e:
            ok, detail = False, f"assertion: {e}"
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"{type(e).__name__}: {e}\n{traceback.format_exc()[-600:]}"
        self.results.append({"scenario": name, "ok": ok, "seconds": round(time.monotonic() - t0, 2),
                             "detail": detail})


def _gw(d: str, auto: bool = False, telegram_api=None, world=None):
    from .app import Gateway
    from .telegram import MockTelegramApi
    api = telegram_api or MockTelegramApi()
    gw = Gateway(demo_config(d, auto), telegram_api=api, sim_world=world, start=False)
    assert _until(gw, lambda: gw.core.radio.connected, 8), "the simulated radio did not connect"
    return gw, api


def _until(gw, fn, t=10.0) -> bool:
    return wait_until(fn, t, step=gw.core.step, interval=0.002)


def _confirm(gw) -> None:
    with gw.core.lock:
        gw.core.request_arm("demo")
    _until(gw, lambda: gw.core.sim.gateway_radio.arm_pending or gw.core.radio.armed, 5)
    with gw.core.lock:
        if not gw.core.radio.armed:
            gw.core.sim.confirm_gateway_tx()


def sc_main_flow(d: str) -> str:
    gw, api = _gw(d)
    core = gw.core
    seen = []
    core.bus.subscribe(lambda e: seen.append(e["event"]))
    try:
        t0 = time.monotonic()
        with core.lock:
            core.sim.station("4X1AAA").send("4X1GW", "שלום, מישהו שומע? 73")
        assert _until(gw, lambda: any("שלום, מישהו שומע?" in x for x in api.to(ADMIN))), "not relayed to Telegram"
        t_in = time.monotonic() - t0
        row = core.db.one("SELECT * FROM messages WHERE direction = 'in' AND text LIKE 'שלום, מישהו%'")
        assert row and row["state"] == "RECEIVED", "not stored"
        assert "message.received" in seen, "no dashboard event"
        relayed = [m for m in api.sent if m["chat_id"] == ADMIN and "4X1AAA" in m["text"]][-1]
        api.user_says(ADMIN, "קיבלתי, תודה", username="shahar", reply_to=relayed["message_id"])
        assert _until(gw, lambda: core.db.scalar("SELECT COUNT(*) FROM messages WHERE src_channel = 'telegram' AND "
                                                 "dst_channel = 'radio'") == 1)
        out = core.db.one("SELECT * FROM messages WHERE src_channel = 'telegram' AND dst_channel = 'radio'")
        assert _until(gw, lambda: core.get_message(out["id"])["state"] == "WAITING_FOR_AUTHORIZATION")
        for _ in range(30):
            core.step()
        assert core.get_message(out["id"])["state"] == "WAITING_FOR_AUTHORIZATION", "sent without authorization"
        api.user_says(ADMIN, f"/approve {out['id'][:8]}")
        assert _until(gw, lambda: core.get_message(out["id"])["authorized_by"] is not None)
        _confirm(gw)
        t1 = time.monotonic()
        assert _until(gw, lambda: core.get_message(out["id"])["state"] == "DELIVERED", 15), \
            core.get_message(out["id"])["detail"]
        t_out = time.monotonic() - t1
        got = [r["text"] for r in core.sim.station("4X1AAA").log.received]
        assert any("קיבלתי, תודה" in t for t in got), "radio A did not receive the reply"
        m = core.get_message(out["id"])
        chain = [m["queued_at"], m["authorized_at"], m["submitted_at"], m["radio_accepted_at"], m["sent_at"],
                 m["delivered_at"]]
        assert all(chain) and chain == sorted(chain), f"evidence timestamps out of order: {chain}"
        return (f"radio->Telegram {t_in:.2f} s; reply DELIVERED {t_out:.2f} s after the radio's confirmation "
                f"(SIMULATED timing); text on radio A: {got[-1]!r}")
    finally:
        gw.stop()


def sc_file_from_b(d: str) -> str:
    gw, _ = _gw(d, auto=True)
    try:
        _until(gw, lambda: gw.transfers.ep is not None, 5)
        data = ("מפת אזור + נקודות ציון\n" * 60).encode()
        with gw.core.lock:
            m = gw.core.sim.station("4X1BBB").send_file("4X1GW", data, "map-notes.txt")
        assert _until(gw, lambda: gw.core.db.scalar("SELECT COUNT(*) FROM file_transfers WHERE direction = 'in'") == 1,
                      30)
        r = gw.core.db.one("SELECT * FROM file_transfers WHERE direction = 'in'")
        with open(r["path"], "rb") as f:
            assert f.read() == data, "file content differs"
        assert wait_until(lambda: m.done, 15, step=gw.core.step) and m.state.value == "delivered"
        return f"{len(data)} B, {m.count} fragment(s), byte-equal, sender saw DELIVERED"
    finally:
        gw.stop()


def sc_voice(d: str) -> str:
    from m17link.voice_msg import synthetic_speech
    gw, _ = _gw(d, auto=True)
    try:
        _until(gw, lambda: gw.transfers.ep is not None, 5)
        st = gw.core.sim.station("4X1CCC")
        open_station_files(gw)
        r = gw.voice.create(synthetic_speech(10, seed=2), 3200, "4X1CCC", "demo", synthetic=True)
        tid = r["transfer"]["id"]
        t0 = time.monotonic()
        assert _until(gw, lambda: gw.transfers.get(tid)["state"] in ("delivered", "failed"), 60)
        assert gw.transfers.get(tid)["state"] == "delivered", gw.transfers.get(tid)["detail"]
        assert st.log.files[-1]["data"] == gw.voice.blob(r["id"]), "not byte-equal"
        return (f"10 s Codec2 3200: {r['container_bytes']} B ({r['ratio']}:1), encode {r['encode_ms']} ms, "
                f"simulated transfer {time.monotonic() - t0:.1f} s, byte-equal")
    finally:
        gw.stop()


def sc_restart(d: str) -> str:
    gw, _ = _gw(d)
    m, _ = gw.core.submit_message("web", "op", "radio", "4X1BBB", "נשלח אחרי הפעלה מחדש", actor="demo")
    gw.core.authorize(m["id"], "demo")
    gw.stop()
    gw, _ = _gw(d)
    try:
        msg = gw.core.get_message(m["id"])
        assert msg["state"] in ("QUEUED", "WAITING_FOR_AUTHORIZATION") and msg["authorized_by"] is None
        for _ in range(40):
            gw.core.step()
        assert gw.core.get_message(m["id"])["state"] == "WAITING_FOR_AUTHORIZATION", "transmitted after a restart"
        gw.core.authorize(m["id"], "demo")
        _confirm(gw)
        assert _until(gw, lambda: gw.core.get_message(m["id"])["state"] == "DELIVERED", 15)
        return "kept across the restart, waited for a new authorization, then DELIVERED"
    finally:
        gw.stop()


def sc_disconnect(d: str) -> str:
    gw, _ = _gw(d, auto=True)
    try:
        with gw.core.lock:
            gw.core.sim.unplug_gateway(True)
        assert _until(gw, lambda: not gw.core.radio.connected, 6)
        m, _ = gw.core.submit_message("web", "op", "radio", "4X1AAA", "during the outage", actor="demo")
        assert _until(gw, lambda: gw.core.get_message(m["id"])["state"] == "WAITING_FOR_RADIO")
        t0 = time.monotonic()
        with gw.core.lock:
            gw.core.sim.unplug_gateway(False)
        assert _until(gw, lambda: gw.core.radio.connected, 10)
        t_rec = time.monotonic() - t0
        assert _until(gw, lambda: gw.core.get_message(m["id"])["state"] == "DELIVERED", 15)
        return f"reconnected {t_rec:.2f} s after the replug; the waiting message was then DELIVERED"
    finally:
        gw.stop()


def sc_telegram_outage(d: str) -> str:
    gw, api = _gw(d)
    try:
        api.outage = True
        with gw.core.lock:
            gw.core.sim.station("4X1BBB").send("4X1GW", "while Telegram is down")
        assert _until(gw, lambda: gw.telegram.outage_since is not None)
        mid = gw.core.db.scalar("SELECT id FROM messages WHERE dst_channel = 'telegram'")
        assert gw.core.get_message(mid)["state"] == "QUEUED"
        api.outage = False
        gw.core.db.execute("UPDATE message_queue SET not_before = NULL")
        gw.telegram._next_send = 0
        assert _until(gw, lambda: gw.core.get_message(mid)["state"] == "SENT")
        return "held in the queue during the outage, sent after it"
    finally:
        gw.stop()


def sc_expiry(d: str) -> str:
    gw, _ = _gw(d)
    try:
        m, _ = gw.core.submit_message("web", "op", "radio", "4X1AAA", "short life", actor="demo", ttl_s=1)
        time.sleep(1.1)
        gw.core._next_expire = 0
        gw.core.step()
        assert gw.core.get_message(m["id"])["state"] == "EXPIRED"
        return "EXPIRED after its 1 s lifetime, never transmitted"
    finally:
        gw.stop()


def sc_duplicate_update(d: str) -> str:
    gw, api = _gw(d)
    try:
        u = api.user_says(OPER, "/send 4X1AAA פעם אחת בלבד")
        _until(gw, lambda: gw.telegram.stats["updates"] == 1)
        api.replay(u)
        api.replay(u)
        _until(gw, lambda: gw.telegram.stats["duplicates"] == 2)
        n = gw.core.db.scalar("SELECT COUNT(*) FROM messages WHERE src_channel = 'telegram'")
        assert n == 1, f"{n} messages"
        return "one update delivered three times: one message"
    finally:
        gw.stop()


def sc_concurrent_users(d: str) -> str:
    gw, api = _gw(d)
    try:
        for i in range(10):
            api.user_says(ADMIN, f"/send 4X1AAA a{i}")
            api.user_says(OPER, f"/send 4X1BBB b{i}")
            api.user_says(1003, "/status")
        assert _until(gw, lambda: gw.core.db.scalar("SELECT COUNT(*) FROM messages WHERE src_channel = 'telegram'")
                      == 20)
        assert _until(gw, lambda: len(api.to(1003)) == 10)
        return "3 users, 30 updates interleaved: 20 messages queued, 10 status answers"
    finally:
        gw.stop()


def sc_overflow(d: str) -> str:
    from .core import QueueFull
    gw, _ = _gw(d)
    try:
        gw.cfg.messages.queue_limit = 20
        n = refused = 0
        for i in range(30):
            try:
                gw.core.submit_message("web", "op", "radio", f"4X1A{chr(65 + i % 20)}A", f"m{i}", actor="demo")
                n += 1
            except QueueFull:
                refused += 1
        assert n == 20 and refused == 10
        return f"{n} accepted, {refused} refused with 429 (queue limit 20); nothing dropped silently"
    finally:
        gw.stop()


def sc_corrupted_voice(d: str) -> str:
    from m17link.voice_msg import Codec2, pack, synthetic_speech
    gw, _ = _gw(d, auto=True)
    try:
        _until(gw, lambda: gw.transfers.ep is not None, 5)
        c = Codec2()
        good = pack(c.encode(synthetic_speech(3), 3200), 3200, 8, 160, True)
        bad = bytearray(good)
        bad[200] ^= 0x10
        bad = bytes(bad)        # the APL CRC covers the bytes as sent: only the voice container can tell
        with gw.core.lock:
            gw.core.sim.station("4X1AAA").send_file("4X1GW", bad, "corrupt.vmsg")
        assert _until(gw, lambda: gw.core.db.scalar("SELECT COUNT(*) FROM file_transfers WHERE detail LIKE "
                                                    "'voice rejected%'") == 1, 30)
        assert gw.core.db.scalar("SELECT COUNT(*) FROM voice_messages") == 0
        return "the container's CRC-32 refused it: stored as a file, not decoded, logged"
    finally:
        gw.stop()


SCENARIOS = [("main flow", sc_main_flow), ("file from radio B", sc_file_from_b), ("voice message", sc_voice),
             ("gateway restart", sc_restart), ("radio disconnect", sc_disconnect),
             ("Telegram outage", sc_telegram_outage), ("expiry", sc_expiry),
             ("duplicate Telegram update", sc_duplicate_update), ("concurrent users", sc_concurrent_users),
             ("queue overflow", sc_overflow), ("corrupted voice message", sc_corrupted_voice)]


def check(as_json: bool = False, keep: bool = False) -> int:
    base = tempfile.mkdtemp(prefix="m17gw-demo-check-")
    ch = Check(base)
    for name, fn in SCENARIOS:
        ch.run(name, fn)
        if not as_json:
            r = ch.results[-1]
            print(f"{'PASS' if r['ok'] else 'FAIL'}  {name:<28} {r['seconds']:>6.2f} s  {r['detail'].splitlines()[0]}",
                  flush=True)
    ok = all(r["ok"] for r in ch.results)
    if as_json:
        print(json.dumps({"simulation": True, "ok": ok, "results": ch.results}, ensure_ascii=False, indent=1))
    else:
        print(f"{sum(r['ok'] for r in ch.results)}/{len(ch.results)} scenarios passed (SIMULATION)")
    if not keep:
        shutil.rmtree(base, ignore_errors=True)
    return 0 if ok else 1
