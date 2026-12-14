#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link Gateway reliability and stress run (Phase 10.13). SIMULATION only: virtual radios, a mock Telegram,
the real REST API and WebSocket over loopback. Nothing leaves this computer.

  python3 tools/gateway_stress.py                      the full run (about 15 minutes with the default long run)
  python3 tools/gateway_stress.py --quick              small numbers, for CI (about 1 minute)
  python3 tools/gateway_stress.py --long-seconds 1800  a longer soak
  python3 tools/gateway_stress.py --json out.json      also write every number as JSON

Every phase is deterministic in what it does (fixed seeds, fixed counts); timing numbers are measured, not modelled.
A phase is run once: there is no retry-until-pass. Losses, duplicates and undetected corruption are counted by
comparing what was sent with what arrived, token by token.

The numbers describe the machine this runs on. Measured in a development container they are NOT Raspberry Pi
numbers.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import random
import socket
import statistics
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "gateway"))

from m17link_gateway import auth as A  # noqa: E402
from m17link_gateway import config as C  # noqa: E402
from m17link_gateway.app import Gateway  # noqa: E402
from m17link_gateway.core import FINAL, wait_until  # noqa: E402
from m17link_gateway.simworld import SimWorld  # noqa: E402
from m17link_gateway.telegram import MockTelegramApi  # noqa: E402

STATIONS = ["4X1AAA", "4X1BBB", "4X1CCC", "4X1DDD"]
GW_CS = "4X1GW"
ADMIN = 1001
CLK = os.sysconf("SC_CLK_TCK")


# ---- measurement helpers --------------------------------------------------------------------------------------------
def pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    k = min(len(s) - 1, max(0, round(p / 100 * (len(s) - 1))))
    return round(s[k], 4)


def dist(xs: list[float]) -> dict:
    if not xs:
        return {"n": 0}
    return {"n": len(xs), "p50": pct(xs, 50), "p95": pct(xs, 95), "p99": pct(xs, 99), "max": round(max(xs), 4),
            "mean": round(statistics.fmean(xs), 4)}


def iso_s(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    f = "%Y-%m-%dT%H:%M:%S.%fZ"
    return (datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds()


class Sampler(threading.Thread):
    """This process's RSS and CPU, plus the gateway's queue depth, every interval seconds."""

    def __init__(self, interval: float = 0.5):
        super().__init__(daemon=True, name="sampler")
        self.interval = interval
        self.samples: list[dict] = []
        self.stop_ev = threading.Event()
        self.gw: Gateway | None = None
        self.phase = ""

    @staticmethod
    def _rss_kb() -> int:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
        return 0

    @staticmethod
    def _cpu_s() -> float:
        with open("/proc/self/stat") as f:
            parts = f.read().rsplit(")", 1)[1].split()
        return (int(parts[11]) + int(parts[12])) / CLK

    def run(self) -> None:
        last_t, last_c = time.monotonic(), self._cpu_s()
        while not self.stop_ev.wait(self.interval):
            t, c = time.monotonic(), self._cpu_s()
            qd = None
            gw = self.gw
            if gw is not None:
                try:
                    qd = gw.core.db.scalar("SELECT COUNT(*) FROM message_queue")
                except Exception:  # noqa: BLE001  the gateway may be restarting
                    qd = None
            self.samples.append({"t": t, "phase": self.phase, "rss_kb": self._rss_kb(),
                                 "cpu_pct": round(100 * (c - last_c) / max(t - last_t, 1e-6), 1), "queue": qd})
            last_t, last_c = t, c

    def summary(self, phase: str | None = None) -> dict:
        s = [x for x in self.samples if phase is None or x["phase"] == phase]
        if not s:
            return {}
        rss = [x["rss_kb"] for x in s]
        cpu = [x["cpu_pct"] for x in s]
        q = [x["queue"] for x in s if x["queue"] is not None]
        return {"rss_mb_peak": round(max(rss) / 1024, 1), "rss_mb_avg": round(statistics.fmean(rss) / 1024, 1),
                "cpu_pct_peak": max(cpu), "cpu_pct_avg": round(statistics.fmean(cpu), 1),
                "queue_peak": max(q) if q else None, "samples": len(s)}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---- the gateway under test, with its HTTP server ---------------------------------------------------------------
def make_cfg(data_dir: str, port: int, auto: bool = True, telegram: bool = True) -> C.Config:
    return C.from_dict({
        "gateway": {"data_dir": data_dir, "callsign": GW_CS, "name": "stress"},
        "radio": {"transport": "simulation"},
        "authorization": {"mode": "simulated-auto" if auto else "manual"},
        # the stress run lifts the API rate limit and the queue limits so that they are not what is measured;
        # their refusals are covered by the tests and the demo check (queue overflow)
        "messages": {"queue_limit": 5000, "per_destination_limit": 5000},
        "api": {"port": port, "rate_limit_per_min": 1_000_000},
        "telegram": {"enabled": telegram, "mode": "mock", "allowed_users": [ADMIN], "admins": [ADMIN],
                     "notify_users": [ADMIN], "rate_limit_per_min": 1_000_000},
        "simulation": {"stations": STATIONS, "seed": 7}})


class Live:
    """A running gateway (pump thread) and its API on a loopback port."""

    def __init__(self, data_dir: str, world: SimWorld | None = None, auto: bool = True, telegram: bool = True,
                 tg_api: MockTelegramApi | None = None):
        import uvicorn

        from m17link_gateway.web.server import create_app
        self.port = free_port()
        self.cfg = make_cfg(data_dir, self.port, auto, telegram)
        self.tg = tg_api or MockTelegramApi()
        t0 = time.monotonic()
        self.gw = Gateway(self.cfg, sim_world=world, telegram_api=self.tg, start=True)
        self.token = A.create_token(self.gw.db, f"stress-{uuid.uuid4().hex[:6]}", "admin")
        self.server = uvicorn.Server(uvicorn.Config(create_app(self.gw), host="127.0.0.1", port=self.port,
                                                    log_level="error", access_log=False, ws_ping_interval=None,
                                                    lifespan="off"))
        self.server.install_signal_handlers = lambda: None   # older uvicorn
        self.thread = threading.Thread(target=self.server.run, daemon=True, name="uvicorn")
        self.thread.start()
        if not wait_until(lambda: self.server.started, 15):
            raise RuntimeError("the API did not start")
        if not wait_until(lambda: self.gw.core.radio.connected, 15):
            raise RuntimeError("the simulated radio did not connect")
        self.startup_s = time.monotonic() - t0
        import httpx
        self.http = httpx.Client(base_url=f"http://127.0.0.1:{self.port}",
                                 headers={"Authorization": f"Bearer {self.token}"}, timeout=30)

    @property
    def ws_url(self) -> str:
        return f"ws://127.0.0.1:{self.port}/api/v1/ws"

    def stop(self) -> None:
        self.http.close()
        self.server.should_exit = True
        self.thread.join(10)
        self.gw.stop()


# ---- WebSocket clients ------------------------------------------------------------------------------------------
class WsClients(threading.Thread):
    """N dashboard clients on one asyncio loop: every event's seq is checked for gaps; a resync is counted."""

    def __init__(self, url: str, token: str, n: int, slow: int = 0):
        super().__init__(daemon=True, name="ws-clients")
        self.url, self.token, self.n, self.slow = url, token, n, slow
        self.stats = [{"events": 0, "gaps": 0, "resyncs": 0, "pongs": 0, "last_seq": None, "errors": 0,
                       "latency": []} for _ in range(n)]
        self.stop_ev = threading.Event()
        self.ready = threading.Event()
        self._connected = 0

    async def _client(self, i: int) -> None:
        import websockets
        st = self.stats[i]
        try:
            async with websockets.connect(self.url, max_size=2 ** 22, ping_interval=None) as ws:   # like a browser
                await ws.send(json.dumps({"type": "auth", "token": self.token}))
                hello = json.loads(await ws.recv())
                assert hello["type"] == "hello"
                st["last_seq"] = hello["seq"]
                self._connected += 1
                if self._connected == self.n:
                    self.ready.set()
                next_ping = time.monotonic() + 2
                draining = False
                while True:
                    if self.stop_ev.is_set() and not draining:
                        draining = True          # read what is still queued for this client, then stop
                    if time.monotonic() >= next_ping and not draining:
                        await ws.send("ping")
                        next_ping = time.monotonic() + 2
                    try:
                        raw = await asyncio.wait_for(ws.recv(), 2.0 if draining else 0.5)
                    except asyncio.TimeoutError:
                        if draining:
                            break                # nothing more for 2 s: the backlog is read
                        continue
                    m = json.loads(raw)
                    if m["type"] == "event":
                        st["events"] += 1
                        if st["last_seq"] is not None and m["seq"] != st["last_seq"] + 1:
                            st["gaps"] += 1
                        st["last_seq"] = m["seq"]
                        if "t" in m:
                            st["latency"].append(time.time() - m["t"])
                        if i < self.slow and not draining:
                            await asyncio.sleep(0.05)       # a deliberately slow client
                    elif m["type"] == "resync":
                        st["resyncs"] += 1
                        st["last_seq"] = m.get("seq")
                    elif m["type"] == "pong":
                        st["pongs"] += 1
        except Exception:  # noqa: BLE001
            st["errors"] += 1
            self.ready.set()

    def run(self) -> None:
        async def main():
            await asyncio.gather(*(self._client(i) for i in range(self.n)))
        asyncio.run(main())

    def summary(self, published: int) -> dict:
        fast = self.stats[self.slow:]
        lat = [x for s in fast for x in s["latency"]]
        return {"clients": self.n, "slow_clients": self.slow, "events_published": published,
                "events_per_fast_client": sorted({s["events"] for s in fast}),
                "seq_gaps_fast": sum(s["gaps"] for s in fast), "resyncs_fast": sum(s["resyncs"] for s in fast),
                "slow_events": [s["events"] for s in self.stats[:self.slow]],
                "slow_resyncs": [s["resyncs"] for s in self.stats[:self.slow]],
                "slow_unannounced_gaps": sum(max(0, s["gaps"] - s["resyncs"]) for s in self.stats[:self.slow]),
                "errors": sum(s["errors"] for s in self.stats), "pongs": sum(s["pongs"] for s in self.stats),
                "delivery_latency_s": dist(lat)}


# ---- token bookkeeping: losses, duplicates, corruption ----------------------------------------------------------
def tally(sent: dict[str, str], received: list[str], framed: bool = False,
          states: dict[str, str] | None = None) -> dict:
    """sent: token -> full text. received: the texts that arrived. Every received text is matched to its token.
    framed: the text arrives inside a wrapper (Telegram adds a header), so it must be contained, not the ending."""
    seen: dict[str, int] = {}
    corrupt = foreign = 0
    for text in received:
        tok = next((w for w in text.split() if w.startswith("T") and len(w) == 9 and w[1:].isalnum()), None)
        if tok is None:
            tok = next((w.strip(".,:;()[]") for w in text.split() if w.strip(".,:;()[]") in sent), None)
        if tok is None or tok not in sent:
            foreign += 1
            continue
        seen[tok] = seen.get(tok, 0) + 1
        if not (sent[tok] in text if framed else text.endswith(sent[tok])):
            corrupt += 1
    lost = [t for t in sent if t not in seen]
    dups = sum(n - 1 for n in seen.values() if n > 1)
    out = {"sent": len(sent), "arrived_unique": len(seen), "lost": len(lost), "duplicates": dups,
           "corrupt_undetected": corrupt, "unmatched": foreign}
    if states is not None:
        # what the gateway said about each message that did not arrive: a reported failure is accounted for; a
        # DELIVERED that never arrived, or a message left pending, would be a silent loss
        cls = {"reported_failed": 0, "sent_unconfirmed": 0, "claimed_delivered": 0, "still_pending": 0}
        for t in lost:
            st = states.get(t)
            if st in ("FAILED", "EXPIRED", "CANCELLED"):
                cls["reported_failed"] += 1
            elif st in ("SENT", "AWAITING_ACK"):
                cls["sent_unconfirmed"] += 1
            elif st == "DELIVERED":
                cls["claimed_delivered"] += 1
            else:
                cls["still_pending"] += 1
        out["not_arrived_by_gateway_state"] = cls
        out["lost_silently"] = cls["claimed_delivered"] + cls["still_pending"]
        out["arrived_but_reported_failed"] = sum(1 for t in seen if states.get(t) in ("FAILED", "EXPIRED",
                                                                                       "CANCELLED"))
    return out


def states_by_token(db, tok_ids: dict[str, str]) -> dict[str, str]:
    ids = list(tok_ids.values())
    rows = {}
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        q = ",".join("?" * len(chunk))
        rows.update({r["id"]: r["state"] for r in db.query(f"SELECT id, state FROM messages WHERE id IN ({q})",
                                                           tuple(chunk))})
    return {t: rows.get(i) for t, i in tok_ids.items()}


def token() -> str:
    return "T" + uuid.uuid4().hex[:8]


TEXTS = ["status ok, all quiet", "שלום, הכל תקין בשטח", "QRX 5 min, back soon", "מגיע בעוד עשר דקות 73"]


# ---- phases -----------------------------------------------------------------------------------------------------
def phase_outbound(live: Live, n: int, ws: WsClients | None) -> dict:
    """n messages from the API to the simulated stations, authorized by the simulated operators."""
    gw = live.gw
    sent: dict[str, str] = {}
    ids: list[str] = []
    post_lat: list[float] = []
    t0 = time.monotonic()
    for i in range(n):
        tok = token()
        text = f"{tok} {TEXTS[i % len(TEXTS)]}"
        cs = STATIONS[i % len(STATIONS)]
        a = time.monotonic()
        r = live.http.post("/api/v1/messages", json={"channel": "radio", "to": cs, "text": text},
                           headers={"Idempotency-Key": tok})
        post_lat.append(time.monotonic() - a)
        if r.status_code != 201:
            raise RuntimeError(f"POST refused: {r.status_code} {r.text}")
        sent[tok] = text
        ids.append(r.json()["id"])
    t_submit = time.monotonic() - t0
    # one duplicate POST with a repeated Idempotency-Key must not create a second message
    tok0 = next(iter(sent))
    r = live.http.post("/api/v1/messages", json={"channel": "radio", "to": STATIONS[0], "text": sent[tok0]},
                       headers={"Idempotency-Key": tok0})
    idem_ok = r.status_code == 200 and r.json()["id"] == ids[0]
    db = gw.core.db
    q = ",".join("?" * len(ids))

    def done() -> bool:
        return db.scalar(f"SELECT COUNT(*) FROM messages WHERE id IN ({q}) AND state IN "
                         f"({','.join('?' * len(FINAL))})", (*ids, *FINAL)) == len(ids)
    ok = wait_until(done, max(120, n * 0.6), interval=0.25)
    t_all = time.monotonic() - t0
    rows = db.query(f"SELECT state, queued_at, sent_at, delivered_at FROM messages WHERE id IN ({q})", tuple(ids))
    states: dict[str, int] = {}
    for r_ in rows:
        states[r_["state"]] = states.get(r_["state"], 0) + 1
    lat_deliver = [x for x in (iso_s(r_["queued_at"], r_["delivered_at"]) for r_ in rows) if x is not None]
    lat_sent = [x for x in (iso_s(r_["queued_at"], r_["sent_at"]) for r_ in rows) if x is not None]
    received = []
    with gw.core.lock:
        for cs in STATIONS:
            received += [x["text"] for x in gw.core.sim.station(cs).log.received]
    return {"messages": n, "all_final": ok, "states": states, "submit_s": round(t_submit, 2),
            "total_s": round(t_all, 2), "throughput_msg_per_s": round(n / t_all, 2),
            "post_latency_s": dist(post_lat), "queued_to_sent_s": dist(lat_sent),
            "queued_to_delivered_s": dist(lat_deliver), "idempotent_repeat_ok": idem_ok,
            "evidence": tally(sent, received, states=states_by_token(db, dict(zip(sent, ids)))), "simulated_radio": True}


def _station_send(gw, cs: str, text: str) -> int | None:
    """A station's operator types a message when the station's outbox (SDK limit 32) has room. Returns the
    station's local message id, or None when the outbox is full."""
    from m17link.messenger import OUTBOX_MAX, State
    with gw.core.lock:
        st = gw.core.sim.station(cs)
        if sum(m.state in (State.QUEUED, State.SUBMITTED) for m in st.m.messages) >= OUTBOX_MAX - 4:
            return None
        return st.send(GW_CS, text)


def phase_inbound(live: Live, n: int) -> dict:
    """n messages from the simulated stations to the gateway; each is stored once and relayed to the mock Telegram."""
    gw = live.gw
    sent: dict[str, str] = {}
    t_sent: dict[str, float] = {}
    t0 = time.monotonic()
    send_deadline = t0 + max(300, n)
    for i in range(n):
        tok = token()
        text = f"{tok} {TEXTS[(i + 1) % len(TEXTS)]}"
        st_cs = STATIONS[i % len(STATIONS)]
        while _station_send(gw, st_cs, text) is None:
            if time.monotonic() > send_deadline:
                raise RuntimeError("the stations could not hand their messages over in time")
            time.sleep(0.02)
        sent[tok] = text
        t_sent[tok] = time.time()
    db = gw.core.db
    ok = wait_until(lambda: db.scalar("SELECT COUNT(*) FROM messages WHERE direction = 'in' AND text LIKE 'T%'")
                    >= n, max(120, n * 0.6), interval=0.25)
    t_all = time.monotonic() - t0
    rows = db.query("SELECT text, created_at FROM messages WHERE direction = 'in' AND src_channel = 'radio'")
    lat = []
    for r in rows:
        tok = r["text"].split()[0] if r["text"] else ""
        if tok in t_sent:
            at = datetime.strptime(r["created_at"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc).timestamp()
            lat.append(at - t_sent[tok])
    relayed_ok = wait_until(lambda: sum(1 for m in live.tg.sent if m["chat_id"] == ADMIN and " T" in m["text"])
                            >= n, 60, interval=0.25)
    relayed = [m["text"] for m in live.tg.sent if m["chat_id"] == ADMIN]
    return {"messages": n, "all_stored": ok, "total_s": round(t_all, 2),
            "throughput_msg_per_s": round(n / t_all, 2), "sent_to_stored_s": dist(lat),
            "stored": tally(sent, [r["text"] for r in rows]),
            "telegram_relay_complete": relayed_ok, "telegram": tally(sent, relayed, framed=True), "simulated_radio": True}


def phase_records(live: Live, target: int) -> dict:
    """Grow the history to target messages, then time the API pages the dashboard uses."""
    db = live.gw.core.db
    have = db.scalar("SELECT COUNT(*) FROM messages")
    cols = [r["name"] for r in db.query("PRAGMA table_info(messages)")]
    t0 = time.monotonic()
    add = max(0, target - have)
    sel = ", ".join("lower(hex(randomblob(16)))" if c == "id" else ("NULL" if c in ("dedup_key", "idempotency_key")
                                                                    else c) for c in cols)
    while add > 0:
        before = db.scalar("SELECT COUNT(*) FROM messages")
        db.execute(f"INSERT INTO messages ({', '.join(cols)}) SELECT {sel} FROM messages "
                   f"WHERE state IN ('DELIVERED', 'RECEIVED', 'SENT') LIMIT {add}")
        got = db.scalar("SELECT COUNT(*) FROM messages") - before
        if got <= 0:
            raise RuntimeError("no finished messages to copy")
        add -= got
    t_fill = time.monotonic() - t0
    total = db.scalar("SELECT COUNT(*) FROM messages")
    timings = {}
    paths = ["/api/v1/messages?limit=50", "/api/v1/messages?limit=50&peer=4X1BBB", "/api/v1/conversations",
             "/api/v1/status", "/api/v1/queue", "/api/v1/devices", "/api/v1/metrics", "/api/v1/health"]
    for p in paths:
        lat = []
        for _ in range(30):
            a = time.monotonic()
            r = live.http.get(p)
            lat.append(time.monotonic() - a)
            assert r.status_code == 200, (p, r.status_code, r.text[:200])
        timings[p] = dist(lat)
    # deep pagination: walk 2000 messages by cursor
    a = time.monotonic()
    cur, walked = None, 0
    while walked < 2000:
        r = live.http.get("/api/v1/messages", params={"limit": 200, **({"before": cur} if cur else {})}).json()
        walked += len(r["items"])
        cur = r.get("next")
        if not cur:
            break
    t_walk = time.monotonic() - a
    a = time.monotonic()
    with live.gw.core.lock:
        ret = live.gw.core.retention()
    t_ret = time.monotonic() - a
    path = db.path
    sizes = {k: os.path.getsize(path + s) if os.path.exists(path + s) else 0
             for k, s in (("db", ""), ("wal", "-wal"))}
    a = time.monotonic()
    bk = db.backup(os.path.join(os.path.dirname(path), "stress-backup.sqlite3"))
    t_bk = time.monotonic() - a
    return {"messages_total": total, "fill_s": round(t_fill, 2), "api_latency_s": timings,
            "paginate_2000_s": round(t_walk, 3), "paginated": walked, "retention_s": round(t_ret, 3),
            "retention": ret, "db_bytes": sizes["db"], "wal_bytes": sizes["wal"], "backup_s": round(t_bk, 3),
            "backup_integrity": bk["integrity"], "backup_bytes": bk["bytes"]}


def phase_disconnects(live: Live, cycles: int) -> dict:
    """Unplug the gateway's radio cycles times with traffic waiting; count reconnect times and losses."""
    gw = live.gw
    rec, sent, ids = [], {}, []
    for c in range(cycles):
        with gw.core.lock:
            gw.core.sim.unplug_gateway(True)
        if not wait_until(lambda: not gw.core.radio.connected, 10, interval=0.02):
            raise RuntimeError("the unplug was not noticed")
        for k in range(2):
            tok = token()
            text = f"{tok} during outage {c}.{k}"
            m, _ = gw.core.submit_message("web", "stress", "radio", STATIONS[(c + k) % len(STATIONS)], text,
                                          actor="stress")
            sent[tok] = text
            ids.append(m["id"])
        t0 = time.monotonic()
        with gw.core.lock:
            gw.core.sim.unplug_gateway(False)
        if not wait_until(lambda: gw.core.radio.connected, 20, interval=0.01):
            raise RuntimeError("no reconnect")
        rec.append(time.monotonic() - t0)
    db = gw.core.db
    q = ",".join("?" * len(ids))
    ok = wait_until(lambda: db.scalar(f"SELECT COUNT(*) FROM messages WHERE id IN ({q}) AND state = 'DELIVERED'",
                                      tuple(ids)) == len(ids), 120, interval=0.25)
    received = []
    with gw.core.lock:
        for cs in STATIONS:
            received += [x["text"] for x in gw.core.sim.station(cs).log.received]
    return {"cycles": cycles, "reconnect_s": dist(rec), "all_delivered": ok,
            "evidence": tally(sent, received, states=states_by_token(db, dict(zip(sent, ids)))),
            "radio_disconnects_logged": db.scalar("SELECT COUNT(*) FROM connection_events WHERE channel = 'radio' "
                                                  "AND state = 'reconnecting'")}


def phase_restarts(base: str, cycles: int, per_cycle: int) -> dict:
    """Stop and start the whole gateway cycles times with messages in every state; the simulated world (the
    stations) lives on across the restarts, so a message transmitted twice would show up as a duplicate."""
    d = os.path.join(base, "restarts")
    world = SimWorld(GW_CS, STATIONS, seed=11, gateway_operator_auto=True)
    sent: dict[str, str] = {}
    ids: list[str] = []
    recovery, stop_s = [], []
    live = Live(d, world=world)
    rng = random.Random(5)
    try:
        for c in range(cycles):
            for k in range(per_cycle):
                tok = token()
                text = f"{tok} restart {c}.{k}"
                r = live.http.post("/api/v1/messages", json={"channel": "radio", "to": STATIONS[k % len(STATIONS)],
                                                             "text": text})
                assert r.status_code == 201, r.text
                sent[tok] = text
                ids.append(r.json()["id"])
            time.sleep(rng.uniform(0.2, 1.5))      # stop at a different point in the traffic each time
            a = time.monotonic()
            live.stop()
            stop_s.append(time.monotonic() - a)
            a = time.monotonic()
            live = Live(d, world=world)
            recovery.append(time.monotonic() - a)
        db = live.gw.core.db
        q = ",".join("?" * len(ids))
        ok = wait_until(lambda: db.scalar(f"SELECT COUNT(*) FROM messages WHERE id IN ({q}) AND state IN "
                                          f"({','.join('?' * len(FINAL))})", (*ids, *FINAL)) == len(ids),
                        180, interval=0.25)
        states: dict[str, int] = {}
        for r_ in db.query(f"SELECT state FROM messages WHERE id IN ({q})", tuple(ids)):
            states[r_["state"]] = states.get(r_["state"], 0) + 1
        received = []
        with live.gw.core.lock:
            for cs in STATIONS:
                received += [x["text"] for x in world.station(cs).log.received]
        integrity = db.scalar("PRAGMA integrity_check")
        evidence = tally(sent, received, states=states_by_token(db, dict(zip(sent, ids))))
    finally:
        live.stop()
        world.close()
    return {"cycles": cycles, "messages": len(ids), "all_final": ok, "states": states,
            "stop_s": dist(stop_s), "restart_to_ready_s": dist(recovery), "evidence": evidence,
            "db_integrity": integrity}


def phase_faults(base: str, n: int, files: int, seed: int) -> dict:
    """A hostile channel (seeded): frame loss, bursts, bit flips, duplicated frames, jitter. Every outcome must be
    either correct or reported as failed: nothing corrupted may be accepted silently."""
    from m17link.peer_sim import ChannelModel
    ch = ChannelModel(loss=0.03, burst_start=0.01, burst_len=3, corrupt=0.02, duplicate=0.02, jitter_s=0.01,
                      seed=seed)
    world = SimWorld(GW_CS, STATIONS, seed=seed, channel=ch, gateway_operator_auto=True)
    live = Live(os.path.join(base, "faults"), world=world)
    gw = live.gw
    try:
        out_sent, ids = {}, []
        for i in range(n):
            tok = token()
            text = f"{tok} {TEXTS[i % len(TEXTS)]}"
            m, _ = gw.core.submit_message("web", "stress", "radio", STATIONS[i % len(STATIONS)], text, actor="stress")
            out_sent[tok] = text
            ids.append(m["id"])
        in_sent, in_local = {}, {}
        for i in range(n):
            tok = token()
            text = f"{tok} {TEXTS[(i + 2) % len(TEXTS)]}"
            cs = STATIONS[i % len(STATIONS)]
            while (local := _station_send(gw, cs, text)) is None:
                time.sleep(0.02)
            in_sent[tok] = text
            in_local[tok] = (cs, local)
        db = gw.core.db
        q = ",".join("?" * len(ids))
        # a lost receipt leaves a message AWAITING_ACK (never inferred as delivered): that is a settled outcome here
        settled = (*FINAL, "AWAITING_ACK")
        wait_until(lambda: db.scalar(f"SELECT COUNT(*) FROM messages WHERE id IN ({q}) AND state IN "
                                     f"({','.join('?' * len(settled))})", (*ids, *settled)) == len(ids),
                   max(180, n * 1.5), interval=0.25)
        time.sleep(3)
        states: dict[str, int] = {}
        for r_ in db.query(f"SELECT state FROM messages WHERE id IN ({q})", tuple(ids)):
            states[r_["state"]] = states.get(r_["state"], 0) + 1
        # files: each must arrive byte-equal or be reported as not delivered
        wait_until(lambda: gw.transfers.ep is not None, 10)
        rng = random.Random(seed)
        f_ok = f_failed = f_bad = 0
        tids = []
        payloads = []
        with gw.core.lock:
            st = world.station("4X1BBB")
            st.files()
        for k in range(files):
            data = bytes(rng.getrandbits(8) for _ in range(rng.randint(800, 6000)))
            payloads.append(data)
            r = gw.transfers.queue_send("4X1BBB", data, f"f{k}.bin", "stress")
            tids.append(r["id"])
        if tids:
            wait_until(lambda: all(gw.transfers.get(t)["state"] in ("delivered", "failed", "sent_unconfirmed")
                                   for t in tids), 240, interval=0.25)
            got = {f["name"]: f["data"] for f in st.log.files}
            for k, t in enumerate(tids):
                s = gw.transfers.get(t)["state"]
                name = f"f{k}.bin"
                if name in got and got[name] != payloads[k]:
                    f_bad += 1
                elif s == "delivered" and name in got:
                    f_ok += 1
                else:
                    f_failed += 1
        received = []
        with gw.core.lock:
            for cs in STATIONS:
                received += [x["text"] for x in world.station(cs).log.received]
        stored = [r["text"] for r in db.query("SELECT text FROM messages WHERE direction = 'in' "
                                              "AND src_channel = 'radio'")]
        # the sending stations' own view of the inbound messages that did not reach the gateway
        got_tok = {t.split()[0] for t in stored if t}
        st_view: dict[str, int] = {}
        with gw.core.lock:
            for tok, (cs, local) in in_local.items():
                if tok not in got_tok:
                    v = world.station(cs).state_of(local)
                    st_view[v] = st_view.get(v, 0) + 1
        delivered_but_missing = 0
        for r_ in db.query(f"SELECT text, state FROM messages WHERE id IN ({q})", tuple(ids)):
            tok = r_["text"].split()[0]
            if r_["state"] == "DELIVERED" and not any(x.endswith(out_sent.get(tok, "\0")) for x in received):
                delivered_but_missing += 1
        medium = world.medium.log if hasattr(world.medium, "log") else []
        kinds: dict[str, int] = {}
        for e in medium:
            kinds[str(e[1])] = kinds.get(str(e[1]), 0) + 1
        return {"seed": seed, "channel": {"loss": ch.loss, "burst_start": ch.burst_start, "burst_len": ch.burst_len,
                                          "corrupt": ch.corrupt, "duplicate": ch.duplicate, "jitter_s": ch.jitter_s},
                "outbound_states": states,
                "outbound": tally(out_sent, received, states=states_by_token(db, dict(zip(out_sent, ids)))),
                "inbound": tally(in_sent, stored), "inbound_not_arrived_station_view": st_view,
                "delivered_without_evidence": delivered_but_missing,
                "files": {"sent": len(tids), "byte_equal_delivered": f_ok, "reported_not_delivered": f_failed,
                          "corrupt_undetected": f_bad}, "medium_events": kinds}
    finally:
        live.stop()
        world.close()


def phase_long(base: str, seconds: int, sampler: Sampler) -> dict:
    """A steady mixed load for seconds: one message each way about every second, a dashboard client, API reads.
    Looks for growth: RSS at the start and the end, and the trend."""
    live = Live(os.path.join(base, "long"))
    sampler.gw = live.gw
    ws = WsClients(live.ws_url, live.token, 2)
    ws.start()
    ws.ready.wait(10)
    gw = live.gw
    rng = random.Random(3)
    out_sent, in_sent, out_ids = {}, {}, {}
    t_end = time.monotonic() + seconds
    reads = []
    i = 0
    rss_marks = []
    try:
        while time.monotonic() < t_end:
            tok = token()
            text = f"{tok} {TEXTS[i % len(TEXTS)]}"
            r = live.http.post("/api/v1/messages", json={"channel": "radio", "to": STATIONS[i % len(STATIONS)],
                                                         "text": text})
            assert r.status_code == 201, r.text
            out_sent[tok] = text
            out_ids[tok] = r.json()["id"]
            tok = token()
            text = f"{tok} {TEXTS[(i + 1) % len(TEXTS)]}"
            with gw.core.lock:
                gw.core.sim.station(STATIONS[(i + 1) % len(STATIONS)]).send(GW_CS, text)
            in_sent[tok] = text
            a = time.monotonic()
            live.http.get("/api/v1/messages?limit=50")
            live.http.get("/api/v1/status")
            reads.append(time.monotonic() - a)
            if i % 30 == 0:
                rss_marks.append((time.monotonic(), Sampler._rss_kb()))
            i += 1
            time.sleep(max(0.0, 1.0 + rng.uniform(-0.2, 0.2) - (time.monotonic() - a)))
        db = gw.core.db
        wait_until(lambda: db.scalar("SELECT COUNT(*) FROM message_queue") == 0, 120, interval=0.5)
        time.sleep(2)
        received = []
        with gw.core.lock:
            for cs in STATIONS:
                received += [x["text"] for x in gw.core.sim.station(cs).log.received]
        stored = [r["text"] for r in db.query("SELECT text FROM messages WHERE direction = 'in' "
                                              "AND src_channel = 'radio'")]
        states: dict[str, int] = {}
        for r_ in db.query("SELECT state FROM messages WHERE direction = 'out' AND dst_channel = 'radio'"):
            states[r_["state"]] = states.get(r_["state"], 0) + 1
        # RSS trend after the first minute (warm-up): least squares, KB per minute
        pts = [(t, kb) for t, kb in rss_marks if t - rss_marks[0][0] > 60] if rss_marks else []
        slope = None
        if len(pts) >= 3:
            mt = statistics.fmean(t for t, _ in pts)
            mk = statistics.fmean(k for _, k in pts)
            den = sum((t - mt) ** 2 for t, _ in pts)
            slope = round(60 * sum((t - mt) * (k - mk) for t, k in pts) / den, 1) if den else None
        ws.stop_ev.set()
        ws.join(5)
        return {"seconds": seconds, "iterations": i, "outbound_states": states,
                "outbound": tally(out_sent, received, states=states_by_token(db, out_ids)),
                "inbound": tally(in_sent, stored),
                "api_read_pair_s": dist(reads), "rss_mb_first": round(rss_marks[0][1] / 1024, 1) if rss_marks else None,
                "rss_mb_last": round(rss_marks[-1][1] / 1024, 1) if rss_marks else None,
                "rss_trend_kb_per_min_after_warmup": slope, "ws": ws.summary(gw.core.bus.published),
                "pump_ms_max": round(gw.core.pump_ms_max, 1), "loop_errors": gw.core.loop_errors}
    finally:
        sampler.gw = None
        live.stop()


# ---- driver -----------------------------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--messages", type=int)
    ap.add_argument("--records", type=int)
    ap.add_argument("--ws-clients", type=int)
    ap.add_argument("--long-seconds", type=int)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--json")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--only", choices=["restarts", "faults", "long"], help="run one standalone phase")
    a = ap.parse_args(argv)
    q = a.quick
    n = a.messages or (60 if q else 1000)
    records = a.records or (2000 if q else 10000)
    nws = a.ws_clients or (3 if q else 10)
    long_s = a.long_seconds if a.long_seconds is not None else (20 if q else 600)
    base = tempfile.mkdtemp(prefix="m17gw-stress-")
    sampler = Sampler()
    sampler.start()
    res: dict = {"label": "SIMULATION: virtual radios, mock Telegram, loopback API. Development container "
                          "measurements, NOT Raspberry Pi measurements.",
                 "host": {"machine": platform.machine(), "python": platform.python_version(),
                          "cpus": os.cpu_count(), "system": platform.platform()},
                 "params": {"messages": n, "records": records, "ws_clients": nws, "long_seconds": long_s,
                            "seed": a.seed, "quick": q}, "phases": {}}
    t0 = time.monotonic()

    def run(name, fn, *args):
        sampler.phase = name
        print(f"-- {name} ...", flush=True)
        a_ = time.monotonic()
        try:
            r = fn(*args)
            r["ok"] = True
        except Exception as e:  # noqa: BLE001  a phase that breaks is reported, not hidden
            import traceback
            r = {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
        r["phase_s"] = round(time.monotonic() - a_, 1)
        r["resources"] = sampler.summary(name)
        res["phases"][name] = r
        print(f"   {'ok' if r['ok'] else 'ERROR ' + r['error']} in {r['phase_s']} s", flush=True)

    if a.only:
        if a.only == "restarts":
            run("restarts", phase_restarts, base, 2 if q else 5, 10 if q else 30)
        elif a.only == "faults":
            run("faults", phase_faults, base, 20 if q else 200, 2 if q else 6, a.seed)
        else:
            run("long", phase_long, base, long_s, sampler)
        return finish(res, a, sampler, base, t0)
    live = Live(os.path.join(base, "main"))
    sampler.gw = live.gw
    res["startup_s"] = round(live.startup_s, 2)
    ws = WsClients(live.ws_url, live.token, nws, slow=1)
    ws.start()
    ws.ready.wait(15)
    run("outbound", phase_outbound, live, n, ws)
    run("inbound", phase_inbound, live, n)
    time.sleep(1)
    ws.stop_ev.set()
    ws.join(60)
    res["phases"]["websocket"] = dict(ws.summary(live.gw.core.bus.published), ok=True,
                                      bus_dropped_for_slow=live.gw.core.bus.dropped)
    run("records", phase_records, live, records)
    run("disconnects", phase_disconnects, live, 5 if q else 20)
    sampler.gw = None
    live.stop()
    run("restarts", phase_restarts, base, 2 if q else 5, 10 if q else 30)
    run("faults", phase_faults, base, 20 if q else 200, 2 if q else 6, a.seed)
    run("long", phase_long, base, long_s, sampler)
    return finish(res, a, sampler, base, t0)


def finish(res: dict, a, sampler: Sampler, base: str, t0: float) -> int:
    sampler.stop_ev.set()
    sampler.join(2)
    res["total_s"] = round(time.monotonic() - t0, 1)
    res["resources_all"] = sampler.summary()
    res["verdict"] = verdict(res)
    out = json.dumps(res, indent=1, ensure_ascii=False, default=str)
    if a.json:
        Path(a.json).write_text(out + "\n", encoding="utf-8")
    print(report(res))
    if not a.keep:
        import shutil
        shutil.rmtree(base, ignore_errors=True)
    else:
        print(f"data kept in {base}")
    return 0 if res["verdict"]["pass"] else 1


def verdict(res: dict) -> dict:
    """The hard requirements: no phase broke; nothing lost or duplicated on a clean channel; nothing corrupted
    accepted anywhere; no delivery claimed without evidence; every dashboard client in order."""
    ph = res["phases"]
    problems = [f"{k}: {v.get('error')}" for k, v in ph.items() if not v.get("ok")]

    def ev(name, key="evidence"):
        return ph.get(name, {}).get(key) or {}
    for name, key in (("outbound", "evidence"), ("disconnects", "evidence"), ("restarts", "evidence"),
                      ("inbound", "stored"), ("long", "outbound"), ("long", "inbound")):
        e = ev(name, key)
        # a message that did not arrive and that the gateway reported as FAILED (e.g. the gateway was stopped while
        # it was on air) is accounted for; a silent loss is one the gateway called DELIVERED or left pending. For the
        # inbound side (no gateway state), every loss counts.
        lost = e.get("lost_silently", e.get("lost", 0)) if e else 0
        if e and (lost or e["duplicates"] or e["corrupt_undetected"]):
            problems.append(f"{name}.{key}: lost silently {lost}, duplicates {e['duplicates']}, "
                            f"corrupt {e['corrupt_undetected']}")
        if name in ("outbound", "long") and key != "inbound" and e and e.get("lost"):
            problems.append(f"{name}.{key}: {e['lost']} not delivered on a clean channel without a stop")
    f = ph.get("faults", {})
    for key in ("outbound", "inbound"):
        if f.get(key, {}).get("corrupt_undetected"):
            problems.append(f"faults.{key}: corruption accepted")
    if f.get("files", {}).get("corrupt_undetected"):
        problems.append("faults.files: corruption accepted")
    if f.get("delivered_without_evidence"):
        problems.append("faults: DELIVERED without the text at the station")
    w = ph.get("websocket", {})
    if w.get("seq_gaps_fast") or w.get("errors") or w.get("slow_unannounced_gaps"):
        problems.append(f"websocket: gaps {w.get('seq_gaps_fast')}, errors {w.get('errors')}, "
                        f"unannounced {w.get('slow_unannounced_gaps')}")
    if ph.get("records", {}).get("backup_integrity") not in (None, "ok"):
        problems.append("records: backup integrity")
    return {"pass": not problems, "problems": problems}


def report(res: dict) -> str:
    ph = res["phases"]
    L = [f"\nM17Link Gateway stress run ({res['label']})",
         f"host {res['host']['machine']}, Python {res['host']['python']}, {res['host']['cpus']} CPUs; "
         f"total {res['total_s']} s; startup {res.get('startup_s')} s"]
    for name, r in ph.items():
        L.append(f"\n[{name}] {'ok' if r.get('ok') else 'ERROR'}  {r.get('phase_s', '')} s  "
                 f"{json.dumps(r.get('resources', {}))}")
        for k, v in r.items():
            if k in ("ok", "phase_s", "resources", "trace"):
                continue
            L.append(f"  {k}: {json.dumps(v, ensure_ascii=False, default=str)}")
    L.append(f"\nresources (whole run): {json.dumps(res['resources_all'])}")
    v = res["verdict"]
    L.append(f"VERDICT: {'PASS' if v['pass'] else 'FAIL'}" + ("" if v["pass"] else f" {v['problems']}"))
    return "\n".join(L)


if __name__ == "__main__":
    sys.exit(main())
