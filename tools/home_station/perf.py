#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M17Link Home Station performance and memory measurement. SIMULATION only, loopback only.

Every process under test is a separate process, started the way systemd starts it, and is measured from outside
through /proc (VmRSS, threads, open files, CPU time). The harness's own memory is never counted.

  Profile A  m17link-home receiver  (the real SDR receiver worker: real decoder, real session log, real Telegram
             bridge with the offline MockBotApi, fed by the SYNTHETIC IQ source)
             m17link-home run       (the station: ingest, database, dashboard API, WebSocket)
  Profile B  tools/home_station/sim_gateway.py (the real gateway with its simulated radio and mock Telegram)
             m17link-home run       (the station reading the gateway through a VIEWER token)

  python3 tools/home_station/perf.py --scenarios all --out DIR          every short scenario (about 12 minutes)
  python3 tools/home_station/perf.py --scenarios soak --soak-minutes 60 --out DIR
  python3 tools/home_station/perf.py --scenarios startup,api,ws --out DIR

Results: DIR/perf.json (every number) and DIR/perf.md (tables). Numbers describe the machine this ran on: in a
development container they are NOT Raspberry Pi numbers.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import shutil
import signal
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME_PKG = ROOT / "home_station"
CLK = os.sysconf("SC_CLK_TCK")
PAGE_KB = os.sysconf("SC_PAGE_SIZE") // 1024
PY = sys.executable
ALL = ["startup", "steady", "api", "ws", "slow_ws", "burst", "large_db", "worker_kill", "telegram_outage",
       "profile_b"]


# ---- measuring other processes ------------------------------------------------------------------------------------
def proc_stats(pid: int) -> dict | None:
    try:
        st = {}
        for line in open(f"/proc/{pid}/status"):
            k, _, v = line.partition(":")
            if k in ("VmRSS", "VmHWM", "RssAnon", "Threads"):
                st[k] = int(v.split()[0])
        f = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
        st["cpu_s"] = (int(f[11]) + int(f[12])) / CLK
        st["fds"] = len(os.listdir(f"/proc/{pid}/fd"))
        return st
    except (OSError, ValueError, IndexError):
        return None


class Sampler(threading.Thread):
    def __init__(self, procs: dict[str, "Proc"], interval: float = 2.0, extra=None):
        super().__init__(daemon=True)
        self.procs, self.interval, self.extra = procs, interval, extra
        self.rows: list[dict] = []
        self.stop_event = threading.Event()

    def run(self) -> None:
        t0 = time.time()
        while not self.stop_event.is_set():
            row = {"t": round(time.time() - t0, 1)}
            for name, p in self.procs.items():
                s = proc_stats(p.pid) if p.alive() else None
                if s:
                    row[name] = {"rss_mb": round(s["VmRSS"] / 1024, 2), "anon_mb": round(s.get("RssAnon", 0) / 1024, 2),
                                 "threads": s["Threads"], "fds": s["fds"], "cpu_s": round(s["cpu_s"], 2)}
            if self.extra:
                row.update(self.extra())
            self.rows.append(row)
            self.stop_event.wait(self.interval)

    def stop(self) -> list[dict]:
        self.stop_event.set()
        self.join(5)
        return self.rows


def series(rows: list[dict], name: str, key: str = "rss_mb") -> list[tuple[float, float]]:
    return [(r["t"], r[name][key]) for r in rows if name in r]


def slope_per_hour(pts: list[tuple[float, float]]) -> float | None:
    if len(pts) < 3:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return None if den == 0 else round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den * 3600, 3)


def mem_summary(rows: list[dict], name: str, warmup_s: float = 0) -> dict:
    pts = series(rows, name)
    if not pts:
        return {}
    after = [p for p in pts if p[0] >= warmup_s] or pts
    q = max(1, len(after) // 4)
    out = {"start_mb": pts[0][1], "end_mb": pts[-1][1], "max_mb": max(p[1] for p in pts), "samples": len(pts),
           "warmup_s": warmup_s, "after_warmup_start_mb": after[0][1],
           "first_quarter_median_mb": round(statistics.median(p[1] for p in after[:q]), 2),
           "last_quarter_median_mb": round(statistics.median(p[1] for p in after[-q:]), 2),
           "slope_mb_per_h_after_warmup": slope_per_hour(after)}
    thr = series(rows, name, "threads")
    fds = series(rows, name, "fds")
    cpu = series(rows, name, "cpu_s")
    out["threads_end"], out["threads_max"] = thr[-1][1], max(p[1] for p in thr)
    out["fds_end"], out["fds_max"] = fds[-1][1], max(p[1] for p in fds)
    if len(cpu) > 1 and cpu[-1][0] > cpu[0][0]:
        out["cpu_pct_avg"] = round(100 * (cpu[-1][1] - cpu[0][1]) / (cpu[-1][0] - cpu[0][0]), 1)
    return out


def dist(xs: list[float]) -> dict:
    if not xs:
        return {"n": 0}
    s = sorted(xs)
    pick = lambda p: round(s[min(len(s) - 1, int(p * len(s)))] * 1000, 1)  # noqa: E731
    return {"n": len(s), "p50_ms": pick(.5), "p95_ms": pick(.95), "p99_ms": pick(.99), "max_ms": round(s[-1] * 1000, 1)}


# ---- processes under test ------------------------------------------------------------------------------------------
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Proc:
    def __init__(self, name: str, args: list[str], log: str, env=None):
        self.name, self.args, self.log, self.env = name, args, log, env
        self.p: subprocess.Popen | None = None
        self.starts = 0

    def start(self) -> "Proc":
        f = open(self.log, "a")
        self.p = subprocess.Popen(self.args, stdout=f, stderr=subprocess.STDOUT, env=self.env,
                                  cwd=str(HOME_PKG), start_new_session=True)
        self.starts += 1
        return self

    @property
    def pid(self) -> int:
        return self.p.pid

    def alive(self) -> bool:
        return self.p is not None and self.p.poll() is None

    def stop(self, sig=signal.SIGTERM, timeout: float = 20) -> int | None:
        if not self.alive():
            return self.p.returncode if self.p else None
        self.p.send_signal(sig)
        try:
            return self.p.wait(timeout)
        except subprocess.TimeoutExpired:
            self.p.kill()
            return self.p.wait(5)


class Station:
    """One home station installation in a temporary directory."""

    def __init__(self, base: str, *, profile: str = "receive-only", gateway_url: str = "", gateway_token: str = "",
                 telegram: bool = True):
        self.base = base
        self.data, self.run = os.path.join(base, "data"), os.path.join(base, "run")
        os.makedirs(self.data, exist_ok=True)
        os.makedirs(self.run, exist_ok=True)
        self.port = free_port()
        self.conf = os.path.join(base, "home.toml")
        sdr = os.path.join(base, "sdr_rx.toml")
        tokf = os.path.join(base, "telegram-placeholder.token")
        fd = os.open(tokf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:   # never used: the worker runs with --mock-telegram (MockBotApi, offline)
            f.write("0:PLACEHOLDER-NOT-A-TOKEN-mock-only\n")
        with open(sdr, "w") as f:
            f.write(f"""[receiver]
source = "synthetic"
channel_hz = 433475000.0
sample_rate = 250000.0
lo_offset_hz = 50000.0
receiver_name = "perf synthetic"
[filters]
allowed_sources = ["N0CALL"]
[telegram]
enabled = {"true" if telegram else "false"}
token_file = "{tokf}"
chat_id = 1
queue_max = 200
""")
        gw = ""
        if profile == "gateway":
            gtf = os.path.join(base, "gateway-viewer.token")
            fd = os.open(gtf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(gateway_token + "\n")
            gw = f'[gateway]\nurl = "{gateway_url}"\ntoken_file = "{gtf}"\npoll_interval_s = 2\n'
        with open(self.conf, "w") as f:
            f.write(f"""[station]
name = "Perf station (SIMULATED)"
profile = "{profile}"
data_dir = "{self.data}"
run_dir = "{self.run}"
[receiver]
adapter = "{"sdr-worker" if profile == "receive-only" else "none"}"
sdr_config = "{sdr}"
sessions_dir = "{self.data}/sessions"
status_file = "{self.run}/receiver-status.json"
{gw}[dashboard]
port = {self.port}
rate_limit_per_min = 1000000
max_ws_clients = 60
[backup]
dir = "{self.data}/backups"
interval_hours = 0
[services]
watch = []
""")
        os.chmod(self.conf, 0o640)
        self.url = f"http://127.0.0.1:{self.port}"
        self.station = Proc("station", [PY, "-m", "m17link_home", "--config", self.conf, "run"],
                            os.path.join(base, "station.log"))
        self.worker = Proc("worker", [PY, "-m", "m17link_home", "--config", self.conf, "receiver", "--mock-telegram"],
                           os.path.join(base, "worker.log"))
        self.token = ""

    def make_token(self) -> str:
        r = subprocess.run([PY, "-m", "m17link_home", "--config", self.conf, "token", "create",
                            f"perf-{uuid.uuid4().hex[:6]}", "admin"], cwd=str(HOME_PKG), capture_output=True,
                           text=True, check=True)
        self.token = r.stdout.strip()
        return self.token

    def get(self, path: str, timeout: float = 30):
        req = urllib.request.Request(self.url + path, headers={"Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())

    def wait_ready(self, timeout: float = 60) -> float:
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                urllib.request.urlopen(self.url + "/api/v1/livez", timeout=2).read()
                return time.time() - t0
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("the station did not answer")

    def count(self) -> int:
        c = sqlite3.connect(f"file:{self.data}/home.sqlite3?mode=ro", uri=True, timeout=10)
        try:
            return c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        finally:
            c.close()

    def stop(self) -> None:
        for p in (self.station, self.worker):
            p.stop()


def wait_for(fn, timeout: float, interval: float = 0.25) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if fn():
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(interval)
    return False


# ---- load generators -------------------------------------------------------------------------------------------------
class ApiLoad(threading.Thread):
    PATHS = ["/api/v1/overview", "/api/v1/messages?limit=50", "/api/v1/stations", "/api/v1/receiver",
             "/api/v1/telegram", "/api/v1/system", "/api/v1/events?limit=100", "/api/v1/conversations"]

    def __init__(self, st: Station, rps: float, threads: int = 1):
        super().__init__(daemon=True)
        self.st, self.rps, self.threads = st, rps, threads
        self.lat: dict[str, list[float]] = {}
        self.errors = 0
        self.stop_event = threading.Event()

    def run(self) -> None:
        def one(k: int):
            i = k
            per = self.threads / self.rps
            while not self.stop_event.is_set():
                path = self.PATHS[i % len(self.PATHS)]
                t = time.perf_counter()
                try:
                    self.st.get(path)
                    self.lat.setdefault(path.split("?")[0], []).append(time.perf_counter() - t)
                except Exception:  # noqa: BLE001
                    self.errors += 1
                i += self.threads
                self.stop_event.wait(max(0.0, per - (time.perf_counter() - t)))
        ts = [threading.Thread(target=one, args=(k,), daemon=True) for k in range(self.threads)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()

    def summary(self) -> dict:
        allv = [x for v in self.lat.values() for x in v]
        return {"requests": len(allv), "errors": self.errors, "all": dist(allv),
                "by_path": {k: dist(v) for k, v in sorted(self.lat.items())}}


class WsClients(threading.Thread):
    """n reading clients and `slow` clients that authenticate and then never read."""

    def __init__(self, st: Station, n: int, slow: int = 0, reconnect_every: float = 0):
        super().__init__(daemon=True)
        self.st, self.n, self.slow, self.reconnect_every = st, n, slow, reconnect_every
        self.events = 0
        self.resyncs = 0
        self.connects = 0
        self.errors = 0
        self.closed_codes: list[int] = []
        self.stop_event = threading.Event()

    def run(self) -> None:
        import websockets
        url = self.st.url.replace("http", "ws") + "/api/v1/ws"
        hdr = {"Origin": self.st.url}

        async def reader(i: int):
            while not self.stop_event.is_set():
                try:
                    async with websockets.connect(url, additional_headers=hdr, max_size=2 ** 22) as ws:
                        self.connects += 1
                        await ws.send(json.dumps({"type": "auth", "token": self.st.token}))
                        t_end = time.time() + (self.reconnect_every or 1e9)
                        while not self.stop_event.is_set() and time.time() < t_end:
                            try:
                                m = json.loads(await asyncio.wait_for(ws.recv(), 1))
                            except asyncio.TimeoutError:
                                continue
                            if m.get("type") == "event":
                                self.events += 1
                            elif m.get("type") == "resync":
                                self.resyncs += 1
                except Exception as e:  # noqa: BLE001
                    self.errors += 1
                    code = getattr(getattr(e, "rcvd", None), "code", None)
                    if code:
                        self.closed_codes.append(code)
                    await asyncio.sleep(1)

        async def slow(i: int):
            try:
                async with websockets.connect(url, additional_headers=hdr, max_queue=1) as ws:
                    self.connects += 1
                    await ws.send(json.dumps({"type": "auth", "token": self.st.token}))
                    while not self.stop_event.is_set():
                        await asyncio.sleep(0.5)    # never reads: the server's bounded queue must protect itself
            except Exception:  # noqa: BLE001
                self.errors += 1

        async def main():
            await asyncio.gather(*[reader(i) for i in range(self.n)], *[slow(i) for i in range(self.slow)])
        asyncio.run(main())

    def summary(self) -> dict:
        return {"clients": self.n, "slow_clients": self.slow, "connects": self.connects, "events_received": self.events,
                "resyncs": self.resyncs, "errors": self.errors}


# ---- scenarios -------------------------------------------------------------------------------------------------------
def profile_a(base: str, name: str, *, telegram: bool = True) -> Station:
    st = Station(os.path.join(base, name), telegram=telegram)
    st.make_token()
    return st


def sc_startup(base: str, a) -> dict:
    st = profile_a(base, "startup")
    t0 = time.time()
    st.worker.start()
    st.station.start()
    ready = st.wait_ready()
    first = wait_for(lambda: st.count() > 0, 120)
    t_first = time.time() - t0
    rss = {n: proc_stats(p.pid) for n, p in (("station", st.station), ("worker", st.worker))}
    st.stop()
    return {"api_ready_s": round(ready, 2), "first_message_ingested_s": round(t_first, 2) if first else None,
            "rss_mb_after_first_message": {k: round(v["VmRSS"] / 1024, 1) for k, v in rss.items() if v}}


def steady(st: Station, seconds: float, *, api: ApiLoad | None = None, ws: WsClients | None = None,
           interval: float = 2.0, warmup_s: float = 0, during=None) -> dict:
    sam = Sampler({"station": st.station, "worker": st.worker}, interval,
                  extra=lambda: {"messages": _safe(st.count)})
    sam.start()
    for g in (api, ws):
        if g:
            g.start()
    t0 = time.time()
    if during:
        during(t0)
    while time.time() - t0 < seconds:
        time.sleep(1)
    for g in (api, ws):
        if g:
            g.stop_event.set()
    rows = sam.stop()
    for g in (api, ws):
        if g:
            g.join(10)
    msgs = [r.get("messages") for r in rows if r.get("messages") is not None]
    return {"seconds": seconds, "station": mem_summary(rows, "station", warmup_s),
            "worker": mem_summary(rows, "worker", warmup_s), "messages_start": msgs[0] if msgs else None,
            "messages_end": msgs[-1] if msgs else None, "api": api.summary() if api else None,
            "ws": ws.summary() if ws else None, "rows": rows}


def _safe(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return None


def running(base: str, name: str, **kw) -> Station:
    st = profile_a(base, name, **kw)
    st.worker.start()
    st.station.start()
    st.wait_ready()
    return st


def sc_steady(base, a):
    st = running(base, "steady")
    try:
        return steady(st, a.short_s)
    finally:
        st.stop()


def sc_api(base, a):
    st = running(base, "api")
    try:
        return steady(st, a.short_s, api=ApiLoad(st, rps=50, threads=4))
    finally:
        st.stop()


def sc_ws(base, a):
    st = running(base, "ws")
    try:
        return steady(st, a.short_s, ws=WsClients(st, 20, reconnect_every=15), api=ApiLoad(st, rps=5))
    finally:
        st.stop()


def sc_slow_ws(base, a):
    st = running(base, "slow_ws")
    try:
        api = ApiLoad(st, rps=20, threads=2)
        return steady(st, a.short_s, ws=WsClients(st, 2, slow=10), api=api)
    finally:
        st.stop()


def write_session(sessions: str, n: int, src_count: int = 40) -> str:
    """A finished SDR session log written with the receiver's own SessionLog (the real on-disk format), SYNTHETIC."""
    sys.path.insert(0, str(ROOT / "sdr"))
    from m17link_sdr.session import SessionLog
    log = SessionLog(sessions, "SYNTHETIC", receiver={"device": "perf burst (SYNTHETIC)"})
    for i in range(n):
        log.event("MESSAGE_DECODED", msg_id=f"perf-{i}", kind="sms", src=f"N{i % src_count}PERF", dst="@ALL",
                  can=0, text=f"SYNTHETIC burst {i}", level_dbfs=-40.0, above_floor_db=20.0)
    log.close({"note": "perf burst"})
    return log.id


def sc_burst(base, a):
    """A long session log (a burst of n messages) appears at once: how fast is it ingested, and at what memory."""
    st = profile_a(base, "burst", telegram=False)
    st.station.start()
    st.wait_ready()
    n = a.burst
    sam = Sampler({"station": st.station}, 0.5, extra=lambda: {"messages": _safe(st.count)})
    sam.start()
    time.sleep(2)
    t0 = time.time()
    sid = write_session(os.path.join(st.data, "sessions"), n)
    ok = wait_for(lambda: st.count() >= n, 600, 0.2)
    t = time.time() - t0
    api = ApiLoad(st, rps=1e9)
    for _ in range(3):
        for p in ("/api/v1/messages?limit=50", "/api/v1/messages?q=burst%2099&limit=50", "/api/v1/conversations",
                  "/api/v1/stations", "/api/v1/overview"):
            tt = time.perf_counter()
            st.get(p)
            api.lat.setdefault(p, []).append(time.perf_counter() - tt)
    rows = sam.stop()
    got = st.count()
    st.stop()
    return {"messages": n, "session": sid, "all_ingested": ok, "ingested": got, "seconds": round(t, 2),
            "msg_per_s": round(got / t, 1) if t else None, "station": mem_summary(rows, "station"),
            "query_after": {k: dist(v) for k, v in api.lat.items()}}


def seed_db(path: str, n: int) -> None:
    """n stored messages, inserted directly (the station's schema), for query timing at volume. SYNTHETIC."""
    c = sqlite3.connect(path)
    now = time.time()
    rows = []
    for i in range(n):
        t = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - (n - i) * 30)) + f".{i % 1000:03d}Z"
        rows.append((uuid.uuid4().hex, "sdr", f"seed-{i}", "seed", "perf", f"N{i % 300}SEED", "@ALL",
                     f"SYNTHETIC seeded message {i} שלום {i % 97}", "sms", "SYNTHETIC", "crc", t,
                     -40.0 - (i % 30), "forwarded" if i % 5 else "filtered", t, t))
    c.executemany("INSERT INTO messages (id, source, ext_id, session, receiver, src, dst, text, format, label, "
                  "validation, received_at, level_dbfs, fwd_state, created_at, updated_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    c.execute("INSERT OR REPLACE INTO stations (callsign, first_seen, last_seen, messages, last_message, labels) "
              "SELECT src, MIN(received_at), MAX(received_at), COUNT(*), MAX(text), 'SYNTHETIC' FROM messages "
              "GROUP BY src")
    c.commit()
    c.close()


def sc_large_db(base, a):
    st = profile_a(base, "large_db", telegram=False)
    st.station.start()
    st.wait_ready()
    st.station.stop()
    t0 = time.time()
    seed_db(os.path.join(st.data, "home.sqlite3"), a.large_db)
    seed_s = time.time() - t0
    st.station.start()
    ready = st.wait_ready()
    lat: dict[str, list[float]] = {}
    paths = ["/api/v1/overview", "/api/v1/messages?limit=50", "/api/v1/messages?q=SEED%2042&limit=50",
             "/api/v1/messages?q=%D7%A9%D7%9C%D7%95%D7%9D&limit=50", "/api/v1/messages?src=N7SEED&limit=50",
             "/api/v1/messages?fwd=filtered&limit=50", "/api/v1/conversations", "/api/v1/stations",
             "/api/v1/stations?q=N1", "/api/v1/system"]
    for _ in range(5):
        for p in paths:
            t = time.perf_counter()
            st.get(p, timeout=120)
            lat.setdefault(p, []).append(time.perf_counter() - t)
    # paging to the end of a 7-day window: follow the cursor 20 pages deep
    t = time.perf_counter()
    r = st.get("/api/v1/messages?limit=200")
    for _ in range(19):
        if not r.get("next"):
            break
        r = st.get(f"/api/v1/messages?limit=200&before={urllib.request.quote(r['next'])}")
    page_s = time.perf_counter() - t
    t = time.perf_counter()
    req = urllib.request.Request(st.url + "/api/v1/backups", method="POST",
                                 headers={"Authorization": f"Bearer {st.token}"})
    b = json.loads(urllib.request.urlopen(req, timeout=600).read())
    backup_s = time.perf_counter() - t
    s = proc_stats(st.station.pid)
    db_mb = os.path.getsize(os.path.join(st.data, "home.sqlite3")) / 2 ** 20
    st.stop()
    return {"messages": a.large_db, "seed_s": round(seed_s, 1), "startup_s": round(ready, 2), "db_mb": round(db_mb, 1),
            "latency": {k: dist(v) for k, v in lat.items()}, "20_pages_of_200_s": round(page_s, 2),
            "backup_s": round(backup_s, 2), "backup_mb": round(b.get("bytes", 0) / 2 ** 20, 2),
            "station_rss_mb": round(s["VmRSS"] / 1024, 1) if s else None,
            "station_hwm_mb": round(s["VmHWM"] / 1024, 1) if s else None}


def hb(st: Station) -> dict:
    try:
        return json.load(open(os.path.join(st.run, "receiver-status.json")))
    except (OSError, ValueError):
        return {}


def sc_worker_kill(base, a):
    """SIGKILL the receiver worker (what a crash or the OOM killer does); restart it as systemd's Restart= would."""
    st = running(base, "worker_kill")
    out = []
    try:
        wait_for(lambda: st.count() > 0, 120)
        for i in range(a.kills):
            before = st.count()
            old = st.worker.pid
            st.worker.stop(signal.SIGKILL)
            t0 = time.time()
            stale = wait_for(lambda: st.get("/api/v1/receiver")["status"] in ("NOT_RESPONDING", "STOPPED"), 60, 0.5)
            t_stale = time.time() - t0
            time.sleep(1)   # RestartSec
            st.worker.start()
            back = wait_for(lambda: hb(st).get("worker", {}).get("pid") == st.worker.pid and
                            hb(st)["worker"]["state"] == "receiving", 60, 0.2)
            t_back = time.time() - t0
            more = wait_for(lambda: st.count() > before, 120, 0.5)
            ov = st.get("/api/v1/overview")
            out.append({"killed_pid": old, "dashboard_saw_stale_s": round(t_stale, 1) if stale else None,
                        "receiving_again_s": round(t_back, 1) if back else None,
                        "new_messages_after": more, "station_health": ov["health"]["status"]})
        dups = sqlite3.connect(f"file:{st.data}/home.sqlite3?mode=ro", uri=True).execute(
            "SELECT COUNT(*) FROM (SELECT source, ext_id FROM messages GROUP BY 1, 2 HAVING COUNT(*) > 1)").fetchone()[0]
        intr = sqlite3.connect(f"file:{st.data}/home.sqlite3?mode=ro", uri=True).execute(
            "SELECT COUNT(*) FROM events WHERE kind = 'session_interrupted'").fetchone()[0]
    finally:
        st.stop()
    return {"kills": out, "duplicate_rows": dups, "interrupted_session_events": intr}


def sc_telegram_outage(base, a):
    """The demo's simulated receiver with a Telegram outage: the station's view of a growing, then draining, queue."""
    d = os.path.join(base, "telegram_outage")
    os.makedirs(d, exist_ok=True)
    port = free_port()
    p = Proc("station", [PY, "-m", "m17link_home", "demo", "--port", str(port), "--data-dir", d, "--no-scenario"],
             os.path.join(d, "demo.log")).start()
    st = Station.__new__(Station)
    st.url, st.data = f"http://127.0.0.1:{port}", d
    st.station = p
    st.wait_ready = Station.wait_ready.__get__(st)
    st.wait_ready()
    wait_for(lambda: os.path.exists(os.path.join(d, "demo-admin.token")), 10)
    st.token = open(os.path.join(d, "demo-admin.token")).read().strip()
    st.get = Station.get.__get__(st)

    def post(path):
        req = urllib.request.Request(st.url + path, method="POST", headers={"Authorization": f"Bearer {st.token}"})
        return json.loads(urllib.request.urlopen(req, timeout=30).read())
    sam = Sampler({"station": p}, 1.0, extra=lambda: {"queue": _safe(lambda: st.get("/api/v1/telegram")["queue_depth"])})
    sam.start()
    time.sleep(5)
    post("/api/v1/sim/telegram-outage")
    post("/api/v1/sim/burst")
    time.sleep(a.short_s / 2)
    post("/api/v1/sim/telegram-restore")
    drained = wait_for(lambda: st.get("/api/v1/telegram")["queue_depth"] == 0, 300, 1)
    rows = sam.stop()
    t = st.get("/api/v1/telegram")
    p.stop()
    q = [r["queue"] for r in rows if r.get("queue") is not None]
    return {"queue_max": max(q) if q else None, "drained": drained, "counters": t.get("counters"),
            "today": t.get("today"), "station": mem_summary(rows, "station"), "simulated": True}


def sc_profile_b(base, a):
    d = os.path.join(base, "profile_b")
    os.makedirs(d, exist_ok=True)
    vt = os.path.join(d, "viewer.token")
    gw = Proc("gateway", [PY, str(ROOT / "tools" / "home_station" / "sim_gateway.py"), "--data", os.path.join(d, "gw"),
                          "--viewer-token-out", vt, "--interval", "2"], os.path.join(d, "gateway.log")).start()
    if not wait_for(lambda: "READY" in open(gw.log).read(), 60):
        gw.stop()
        raise RuntimeError("the simulated gateway did not start")
    port = int(open(gw.log).read().split("READY")[1].split()[0])
    st = Station(os.path.join(d, "home"), profile="gateway", gateway_url=f"http://127.0.0.1:{port}",
                 gateway_token=open(vt).read().strip())
    st.make_token()
    st.station.start()
    st.wait_ready()
    sam = Sampler({"station": st.station, "gateway": gw}, 2.0, extra=lambda: {"messages": _safe(st.count)})
    sam.start()
    api = ApiLoad(st, rps=5)
    api.start()
    time.sleep(a.short_s)
    api.stop_event.set()
    rows = sam.stop()
    msgs = [r["messages"] for r in rows if r.get("messages") is not None]
    rx = st.get("/api/v1/receiver")
    st.stop()
    gw.stop()
    return {"station": mem_summary(rows, "station"), "gateway": mem_summary(rows, "gateway"),
            "messages_ingested": msgs[-1] if msgs else None, "receiver_status": rx.get("status"),
            "api": api.summary(), "simulated": True}


def sc_soak(base, a):
    """Profile A for --soak-minutes with mixed load: API polling, WebSocket clients (one slow, some reconnecting),
    a worker SIGKILL every 15 minutes and a backup every 20 minutes."""
    st = running(base, "soak")
    kills, backups = [], []
    stop = threading.Event()

    def chaos():
        t0 = time.time()
        nk, nb = 1, 1
        while not stop.wait(5):
            el = time.time() - t0
            if el >= nk * 900:
                nk += 1
                st.worker.stop(signal.SIGKILL)
                time.sleep(1)
                st.worker.start()
                kills.append(round(el))
            if el >= nb * 1200:
                nb += 1
                try:
                    req = urllib.request.Request(st.url + "/api/v1/backups", method="POST",
                                                 headers={"Authorization": f"Bearer {st.token}"})
                    backups.append(json.loads(urllib.request.urlopen(req, timeout=300).read()).get("bytes"))
                except Exception as e:  # noqa: BLE001
                    backups.append(f"error {e}")
    th = threading.Thread(target=chaos, daemon=True)
    try:
        res = steady(st, a.soak_minutes * 60, api=ApiLoad(st, rps=1), ws=WsClients(st, 4, slow=1, reconnect_every=300),
                     interval=10, warmup_s=min(600, a.soak_minutes * 60 / 4), during=lambda t0: th.start())
    finally:
        stop.set()
        st.stop()
    res["worker_kills_at_s"] = kills
    res["backups"] = backups
    db = sqlite3.connect(f"file:{st.data}/home.sqlite3?mode=ro", uri=True)
    res["duplicate_rows"] = db.execute("SELECT COUNT(*) FROM (SELECT source, ext_id FROM messages GROUP BY 1, 2 "
                                       "HAVING COUNT(*) > 1)").fetchone()[0]
    res["integrity"] = db.execute("PRAGMA integrity_check").fetchone()[0]
    res["db_mb"] = round(os.path.getsize(f"{st.data}/home.sqlite3") / 2 ** 20, 2)
    db.close()
    return res


SCENARIOS = {"startup": sc_startup, "steady": sc_steady, "api": sc_api, "ws": sc_ws, "slow_ws": sc_slow_ws,
             "burst": sc_burst, "large_db": sc_large_db, "worker_kill": sc_worker_kill,
             "telegram_outage": sc_telegram_outage, "profile_b": sc_profile_b, "soak": sc_soak}


# ---- report --------------------------------------------------------------------------------------------------------
def machine() -> dict:
    mem = {}
    try:
        for line in open("/proc/meminfo"):
            k, _, v = line.partition(":")
            if k in ("MemTotal", "MemAvailable"):
                mem[k] = int(v.split()[0]) // 1024
    except OSError:
        pass
    model = ""
    try:
        model = open("/proc/device-tree/model").read().strip("\x00")
    except OSError:
        pass
    return {"machine": platform.machine(), "python": platform.python_version(), "cpus": os.cpu_count(),
            "mem_mb": mem, "pi_model": model or None, "kernel": platform.release(),
            "note": "measured in this environment; not a Raspberry Pi unless pi_model says so"}


def md(res: dict) -> str:
    out = ["# Home station performance run", "", f"Machine: `{json.dumps(res['machine'])}`", "",
           f"Started {res['started']}, {res['total_s']} s.", ""]
    for name, r in res["scenarios"].items():
        out.append(f"## {name}")
        if "error" in r:
            out.append(f"ERROR: {r['error']}")
            out.append("")
            continue
        slim = {k: v for k, v in r.items() if k != "rows"}
        out.append("```json")
        out.append(json.dumps(slim, indent=1, ensure_ascii=False))
        out.append("```")
        out.append("")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenarios", default="all")
    ap.add_argument("--out", required=True)
    ap.add_argument("--short-s", type=float, default=60)
    ap.add_argument("--soak-minutes", type=float, default=60)
    ap.add_argument("--burst", type=int, default=20000)
    ap.add_argument("--large-db", type=int, default=200000)
    ap.add_argument("--kills", type=int, default=3)
    ap.add_argument("--keep", action="store_true", help="keep the temporary installation")
    a = ap.parse_args(argv)
    names = ALL if a.scenarios == "all" else a.scenarios.split(",")
    os.makedirs(a.out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="m17home-perf-")
    res = {"machine": machine(), "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "scenarios": {}}
    t0 = time.time()
    for n in names:
        print(f"-- {n} ...", flush=True)
        t = time.time()
        try:
            res["scenarios"][n] = SCENARIOS[n](base, a)
        except Exception as e:  # noqa: BLE001 - one failing scenario is reported, the others still run
            res["scenarios"][n] = {"error": f"{type(e).__name__}: {e}"}
        print(f"   {n}: {round(time.time() - t)} s", flush=True)
        res["total_s"] = round(time.time() - t0)
        with open(os.path.join(a.out, "perf.json"), "w") as f:
            json.dump(res, f, indent=1, ensure_ascii=False)
        with open(os.path.join(a.out, "perf.md"), "w") as f:
            f.write(md(res))
    if not a.keep:
        shutil.rmtree(base, ignore_errors=True)
    else:
        print(f"kept {base}")
    return 0 if all("error" not in r for r in res["scenarios"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
