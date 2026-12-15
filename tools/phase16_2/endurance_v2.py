#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Phase 16.2I integrated endurance run with an ACTIVE workload. OFFLINE and SIMULATED only.

The Phase 16 run (tools/phase16/endurance.py) only read the three applications. This one also drives them:

* Station Map: N synthetic stations (default 100) report positions over the ingest API; a share of the reports are
  duplicates heard by a second receiver, out of order, without a fix, without a fix time, with invalid coordinates,
  on several channels. A probe station carries a sequence number so the live WebSocket delivery can be counted
  (delivered, dropped, duplicated, latency).
* Home Station: simulated receiver disturbances (disconnect / reconnect, Telegram outage and restore, Telegram
  timeout, burst, crash and restart) and full cursor pagination through the message list.
* Gateway: simulated stations send messages; the message list is paged through.
* Browser behaviour: the pages and their static files are re-loaded ("refresh"); WebSocket clients reconnect.
* Service interruption: the Station Map process (owned by this harness) is stopped and started again; the time to
  answer again and to see the stations again is measured.

Every --sample seconds each process is read from outside (/proc): RSS, peak RSS, threads, open files, CPU time, and
the size of each data folder. The JSON result is rewritten after every sample, so an interrupted run keeps what it
measured (``"complete": false`` and its actual duration).

Nothing here opens a device, a serial port, a radio or the Internet. Loopback only, temporary folders only.

  python tools/phase16_2/endurance_v2.py --minutes 120 --stations 100 --out DIR
  python tools/phase16_2/endurance_v2.py --minutes 5 --stations 1000 --out DIR --no-interruptions   # scale point
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import random
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "demo"))
import launch_demo as LD  # noqa: E402

STOP = threading.Event()


# ---- measurement helpers -----------------------------------------------------------------------------------------
def proc(pid: int) -> dict | None:
    try:
        st = open(f"/proc/{pid}/status").read()
        stat = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
    except OSError:
        return None
    kv = {ln.split(":")[0]: ln.split(":", 1)[1].strip() for ln in st.splitlines() if ":" in ln}
    tck = os.sysconf("SC_CLK_TCK")
    try:
        fds = len(os.listdir(f"/proc/{pid}/fd"))
    except OSError:
        fds = None
    return {"rss_kb": int(kv.get("VmRSS", "0 kB").split()[0]), "hwm_kb": int(kv.get("VmHWM", "0 kB").split()[0]),
            "threads": int(kv.get("Threads", 0)), "fds": fds, "cpu_s": (int(stat[11]) + int(stat[12])) / tck}


def dsize(path: str) -> int:
    total = 0
    for d, _, names in os.walk(path):
        for n in names:
            try:
                total += os.path.getsize(os.path.join(d, n))
            except OSError:
                pass
    return total


def pct(v: list[float], q: float) -> float | None:
    if not v:
        return None
    v = sorted(v)
    return round(v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))], 2)


def slope(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else None


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class Http:
    def __init__(self):
        self.lat: dict[str, list[float]] = {}
        self.errors: list[dict] = []
        self.t0 = time.time()
        self.lock = threading.Lock()

    def call(self, name: str, url: str, *, token: str | None = None, data: bytes | None = None,
             method: str | None = None, headers: dict | None = None, timeout: float = 15) -> tuple[int, bytes]:
        h = dict(headers or {})
        if token:
            h["Authorization"] = f"Bearer {token}"
        if data is not None:
            h.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        t0 = time.perf_counter()
        body = b""
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
            body = e.read() or b""
        except (urllib.error.URLError, OSError):
            code = 0
        ms = (time.perf_counter() - t0) * 1000
        with self.lock:
            if 200 <= code < 300:
                self.lat.setdefault(name, []).append(ms)
            else:
                self.errors.append({"t": round(time.time() - self.t0, 1), "probe": name, "code": code})
        return code, body


# ---- the workload ------------------------------------------------------------------------------------------------
class MapLoad:
    """N synthetic stations walking around (simulation: true, source file-replay)."""

    def __init__(self, n: int, seed: int = 7):
        self.rng = random.Random(seed)
        self.n = n
        self.st = [{"id": f"END{i:04d}", "lat": 31.0 + self.rng.uniform(-0.5, 0.5),
                    "lon": 34.8 + self.rng.uniform(-0.5, 0.5), "seq": 0, "boot": f"b{i}"} for i in range(n)]
        self.kinds: dict[str, int] = {}
        self.probe_seq = 0

    def batch(self, now: float, count: int) -> list[dict]:
        out = []
        for _ in range(count):
            s = self.rng.choice(self.st)
            s["seq"] += 1
            s["lat"] = max(-89.0, min(89.0, s["lat"] + self.rng.uniform(-0.001, 0.001)))
            s["lon"] = max(-179.0, min(179.0, s["lon"] + self.rng.uniform(-0.001, 0.001)))
            ev = {"schema_version": "m17link.location.v1", "event_id": f"{s['id']}-{s['seq']}",
                  "source": "file-replay", "callsign": s["id"], "latitude": round(s["lat"], 6),
                  "longitude": round(s["lon"], 6), "fix_valid": True, "fix_time_utc": iso(now - 1),
                  "received_time_utc": iso(now), "receiver_id": "rx-a",
                  "channel": self.rng.choice(["CH1", "CH2", "CH3"]), "simulation": True, "consent_state": "shared",
                  "boot_id": s["boot"], "sequence": s["seq"]}
            r = self.rng.random()
            kind = "normal"
            if r < 0.10:        # the same transmission heard by a second receiver
                out.append(ev)
                ev = dict(ev, receiver_id="rx-b")
                kind = "duplicate"
            elif r < 0.13:      # an older fix arriving late
                ev["fix_time_utc"] = iso(now - 300)
                ev["event_id"] += "-late"
                ev["sequence"] = None
                kind = "late"
            elif r < 0.15:      # GPS lost
                ev.pop("latitude"), ev.pop("longitude")
                ev["fix_valid"] = False
                kind = "no_fix"
            elif r < 0.17:      # no fix time (VD v1-like)
                ev.pop("fix_time_utc")
                kind = "no_fix_time"
            elif r < 0.18:      # invalid coordinates: rejected, never shown
                ev["latitude"] = 123.0
                kind = "invalid"
            self.kinds[kind] = self.kinds.get(kind, 0) + 1
            out.append({k: v for k, v in ev.items() if v is not None})
        return out

    def probe(self, now: float) -> tuple[int, dict]:
        self.probe_seq += 1
        return self.probe_seq, {"schema_version": "m17link.location.v1", "event_id": f"probe-{self.probe_seq}",
                                "source": "file-replay", "callsign": "PROBE1", "latitude": 31.5, "longitude": 34.9,
                                "fix_valid": True, "fix_time_utc": iso(now), "received_time_utc": iso(now),
                                "receiver_id": "rx-a", "simulation": True, "consent_state": "shared",
                                "message": {"text": f"probe {self.probe_seq}"}}


class MapLive(threading.Thread):
    """A page's live connection to the Station Map: counts probe deliveries; reconnects on request or on error."""

    def __init__(self, port_ref: dict, sent: dict):
        super().__init__(daemon=True)
        self.port_ref, self.sent = port_ref, sent
        self.got: dict[int, float] = {}
        self.dups = 0
        self.connects = 0
        self.errors = 0
        self.reconnect = threading.Event()
        self.last_error = ""

    def run(self):
        from websockets.sync.client import connect
        while not STOP.is_set():
            port = self.port_ref["map"]
            try:
                with connect(f"ws://127.0.0.1:{port}/api/v1/live", origin=f"http://127.0.0.1:{port}",
                             open_timeout=5, max_size=64 * 1024 * 1024) as ws:
                    self.connects += 1
                    self.reconnect.clear()
                    while not STOP.is_set() and not self.reconnect.is_set():
                        try:
                            m = json.loads(ws.recv(timeout=1))
                        except TimeoutError:
                            continue
                        now = time.time()
                        for v in m.get("stations") or []:
                            if v.get("station_id") != "M17:PROBE1":
                                continue
                            for msg in v.get("messages") or []:
                                txt = msg.get("text", "")
                                if txt.startswith("probe "):
                                    n = int(txt.split()[1])
                                    if n in self.got:
                                        continue   # the station view repeats its last messages: not a duplicate
                                    if m.get("type") == "delta" and n in self.sent:
                                        self.got[n] = now
            except Exception as e:  # noqa: BLE001 - the service may be restarting: counted, retried
                self.errors += 1
                self.last_error = f"{type(e).__name__}: {e}"[:200]
                time.sleep(1)


class HomeLive(threading.Thread):
    """The Home Station dashboard's WebSocket: counts events and sequence gaps or repeats."""

    def __init__(self, port: int, token_ref: dict):
        super().__init__(daemon=True)
        self.port, self.token_ref = port, token_ref
        self.events = 0
        self.gaps = 0
        self.repeats = 0
        self.resyncs = 0
        self.connects = 0
        self.errors = 0
        self.last_seq: int | None = None
        self.reconnect = threading.Event()

    def run(self):
        from websockets.sync.client import connect
        while not STOP.is_set():
            try:
                with connect(f"ws://127.0.0.1:{self.port}/api/v1/ws", origin=f"http://127.0.0.1:{self.port}",
                             open_timeout=5) as ws:
                    first = {"type": "auth", "token": self.token_ref["home"]}
                    if self.last_seq is not None:
                        first["since"] = self.last_seq
                    ws.send(json.dumps(first))
                    self.connects += 1
                    self.reconnect.clear()
                    while not STOP.is_set() and not self.reconnect.is_set():
                        try:
                            m = json.loads(ws.recv(timeout=1))
                        except TimeoutError:
                            continue
                        if m.get("type") == "resync":
                            self.resyncs += 1
                        if m.get("type") != "event":
                            continue
                        seq = m.get("seq")
                        if isinstance(seq, int):
                            if self.last_seq is not None:
                                if seq <= self.last_seq:
                                    self.repeats += 1
                                    continue
                                if seq > self.last_seq + 1:
                                    self.gaps += seq - self.last_seq - 1
                            self.last_seq = seq
                        self.events += 1
            except Exception:  # noqa: BLE001
                self.errors += 1
                time.sleep(1)


# ---- main --------------------------------------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--minutes", type=float, default=120)
    ap.add_argument("--stations", type=int, default=100)
    ap.add_argument("--events-per-s", type=float, default=0, help="Station Map reports a second (0: stations / 10)")
    ap.add_argument("--sample", type=float, default=30)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ports", default="18117,18517,18120")
    ap.add_argument("--no-interruptions", action="store_true", help="no service restarts or simulated faults")
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    out_json = os.path.join(a.out, "endurance_v2.json")
    tmp = tempfile.mkdtemp(prefix="m17link-endurance2-")
    gp, mp, hp = (int(x) for x in a.ports.split(","))
    ports = {"gateway": gp, "map": mp, "home": hp}
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(os.path.join(ROOT, p) for p in LD.PATHS)
    env["M17LINK_RUN_DIR"] = os.path.join(tmp, "run")
    table = LD.apps(tmp, "en", ports)
    procs: dict[str, list] = {}
    restarts: list[dict] = []
    http = Http()

    def start(name: str):
        cmd, url = table[name]
        log = open(os.path.join(tmp, f"{name}.log"), "a")
        procs[name] = [subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT), url, log]

    for name in table:
        start(name)
    t_up = time.time() + 120
    while time.time() < t_up and not all(LD.answers(u) for _, u, _ in procs.values()):
        time.sleep(0.5)
    gtok = open(os.path.join(tmp, "gateway-admin.token")).read().strip()
    tokens = {"home": open(os.path.join(tmp, "home", "demo-admin.token")).read().strip()}
    mtok = open(os.path.join(tmp, "map", "ingest_token")).read().strip()
    G, M, H = (f"http://127.0.0.1:{p}" for p in (gp, mp, hp))

    def handle_term(*_):
        STOP.set()
    signal.signal(signal.SIGTERM, handle_term)
    signal.signal(signal.SIGINT, handle_term)

    load = MapLoad(a.stations)
    eps = a.events_per_s or max(1.0, a.stations / 10)
    sent_probe: dict[int, float] = {}
    port_ref = {"map": mp}
    mlive = MapLive(port_ref, sent_probe)
    hlive = HomeLive(hp, tokens)
    mlive.start()
    hlive.start()
    gw_sim = {}
    try:
        gw_sim = json.loads(http.call("gateway_sim", G + "/api/v1/sim", token=gtok)[1] or b"{}")
    except ValueError:
        pass
    gw_stations = sorted((gw_sim.get("stations") or {}).keys()) if isinstance(gw_sim.get("stations"), dict) else \
        [s.get("callsign") for s in gw_sim.get("stations") or [] if isinstance(s, dict) and s.get("callsign")]

    samples: list[dict] = []
    ingest = {"events": 0, "batches": 0, "outcomes": {}}
    pages = {"home_pages": 0, "home_items": 0, "home_dup_ids": 0, "gw_pages": 0, "gw_items": 0}
    faults: list[dict] = []
    t0 = time.time()
    end = t0 + a.minutes * 60
    next_sample = t0
    timers = {"probe": t0, "home": t0, "gw": t0, "history": t0, "page": t0, "pagination": t0 + 30,
              "map_restart": t0 + 20 * 60, "home_fault": t0 + 7 * 60, "ws_reconnect": t0 + 5 * 60,
              "gw_send": t0}
    fault_cycle = ["disconnect", "reconnect", "telegram-outage", "telegram-restore", "telegram-timeout", "burst",
                   "crash", "restart"]
    fault_i = 0
    ev_budget = 0.0
    last_tick = time.time()

    def snapshot(complete: bool) -> dict:
        dur = time.time() - t0
        res = {"what": "Phase 16.2 integrated endurance run, active workload (SIMULATED, offline, loopback)",
               "label": a.label, "complete": complete, "minutes_planned": a.minutes,
               "minutes_actual": round(dur / 60, 2), "stations": a.stations, "events_per_s_target": eps,
               "interruptions": not a.no_interruptions,
               "machine": {"platform": platform.platform(), "python": platform.python_version(),
                           "cpus": os.cpu_count(),
                           "note": "development container: NOT Raspberry Pi numbers; other work ran in parallel"},
               "ingest": ingest, "event_kinds": load.kinds, "pagination": pages, "faults": faults,
               "restarts": restarts,
               "map_ws": {"probes_sent": len(sent_probe), "delivered": len(mlive.got),
                          "dropped_or_pending": len(sent_probe) - len(mlive.got),
                          "connects": mlive.connects, "errors": mlive.errors, "last_error": mlive.last_error,
                          "latency_ms": _lat_summary([(mlive.got[k] - sent_probe[k]) * 1000
                                                      for k in mlive.got if k in sent_probe])},
               "home_ws": {"events": hlive.events, "seq_gaps": hlive.gaps, "repeats": hlive.repeats,
                           "resyncs": hlive.resyncs, "connects": hlive.connects, "errors": hlive.errors},
               "api_errors": http.errors[-500:], "api_error_count": len(http.errors),
               "latency_ms": {k: _lat_summary(v) for k, v in http.lat.items()}, "processes": {}}
        for name in table:
            rows = [(s["t"], s[name]) for s in samples if s.get(name)]
            if not rows:
                continue
            rss = [r["rss_kb"] for _, r in rows]
            cpu = [s[name + "_cpu_pct"] for s in samples if s.get(name + "_cpu_pct") is not None]
            # minimum RSS per 10-minute window: allocator peaks come and go, a leak raises the floor
            win: dict[int, int] = {}
            for t, r in rows:
                w = int(t // 600)
                win[w] = min(win.get(w, 1 << 60), r["rss_kb"])
            half = rows[len(rows) // 2:]
            sl = slope([t / 3600 for t, _ in half], [r["rss_kb"] for _, r in half])
            sl_min = slope([w * 600 / 3600 for w in sorted(win)][1:], [win[w] for w in sorted(win)][1:])
            res["processes"][name] = {
                "rss_kb_mean": round(statistics.fmean(rss)), "rss_kb_p95": pct(rss, 0.95), "rss_kb_max": max(rss),
                "rss_kb_first": rss[0], "rss_kb_last": rss[-1], "hwm_kb_last": rows[-1][1]["hwm_kb"],
                "rss_min_per_10min_kb": [win[w] for w in sorted(win)],
                "rss_slope_kb_per_h_second_half": None if sl is None else round(sl, 1),
                "rss_floor_slope_kb_per_h": None if sl_min is None else round(sl_min, 1),
                "threads": [rows[0][1]["threads"], max(r["threads"] for _, r in rows), rows[-1][1]["threads"]],
                "fds": [rows[0][1]["fds"], max((r["fds"] or 0) for _, r in rows), rows[-1][1]["fds"]],
                "cpu_pct_mean": round(statistics.fmean(cpu), 2) if cpu else None,
                "cpu_pct_p95": pct(cpu, 0.95), "cpu_pct_max": round(max(cpu), 2) if cpu else None,
                "data_bytes": [samples[0].get(name + "_data"), samples[-1].get(name + "_data")]}
        res["samples"] = samples
        return res

    def save(complete: bool):
        tmpf = out_json + ".tmp"
        with open(tmpf, "w") as f:
            json.dump(snapshot(complete), f, indent=1)
        os.replace(tmpf, out_json)

    prev_cpu: dict[str, tuple[float, float]] = {}
    try:
        while time.time() < end and not STOP.is_set():
            now = time.time()
            # ---- Station Map ingest at the target rate ----
            ev_budget += (now - last_tick) * eps
            last_tick = now
            n = int(ev_budget)
            if n:
                ev_budget -= n
                batch = load.batch(now, n)
                code, body = http.call("map_ingest", M + "/api/v1/events", token=mtok,
                                       data=json.dumps(batch).encode(), method="POST")
                if code == 200:
                    ingest["events"] += len(batch)
                    ingest["batches"] += 1
                    for r in json.loads(body).get("results", []):
                        ingest["outcomes"][r["outcome"]] = ingest["outcomes"].get(r["outcome"], 0) + 1
            if now >= timers["probe"]:
                timers["probe"] = now + 5
                k, ev = load.probe(now)
                code, _ = http.call("map_probe", M + "/api/v1/events", token=mtok, data=json.dumps([ev]).encode(),
                                    method="POST")
                if code == 200:
                    sent_probe[k] = time.time()
            # ---- dashboards polling ----
            if now >= timers["home"]:
                timers["home"] = now + 5
                http.call("map_stations", M + "/api/v1/stations")
                http.call("home_overview", H + "/api/v1/overview", token=tokens["home"])
                http.call("home_stations", H + "/api/v1/stations", token=tokens["home"])
                http.call("home_messages", H + "/api/v1/messages?limit=50", token=tokens["home"])
                http.call("gateway_status", G + "/api/v1/status", token=gtok)
                http.call("gateway_messages", G + "/api/v1/messages?limit=50", token=gtok)
            if now >= timers["history"]:
                timers["history"] = now + 30
                sid = load.rng.choice(load.st)["id"]
                http.call("map_history_station", M + f"/api/v1/history?station_id=M17:{sid}&limit=5000")
                http.call("map_history_bounds", M + "/api/v1/history/bounds")
                http.call("map_station_detail", M + f"/api/v1/stations/M17:{sid}")
                http.call("home_receiver", H + "/api/v1/receiver", token=tokens["home"])
                http.call("home_system", H + "/api/v1/system", token=tokens["home"])
            if now >= timers["page"]:            # a browser refresh of each page and its static files
                timers["page"] = now + 60
                for base, name in ((M, "map"), (H, "home"), (G, "gateway")):
                    code, html = http.call(f"{name}_page", base + "/")
                    for ref in _static_refs(html.decode("utf-8", "replace"))[:12]:
                        http.call(f"{name}_static", base + ref)
            if now >= timers["pagination"]:      # walk every page of the message lists
                timers["pagination"] = now + 300
                before, seen_ids = "", set()
                for _ in range(200):
                    code, body = http.call("home_page_walk", H + "/api/v1/messages?limit=100"
                                           + (f"&before={urllib.request.quote(before)}" if before else ""),
                                           token=tokens["home"])
                    if code != 200:
                        break
                    d = json.loads(body)
                    pages["home_pages"] += 1
                    for it in d["items"]:
                        if it["id"] in seen_ids:
                            pages["home_dup_ids"] += 1
                        seen_ids.add(it["id"])
                    pages["home_items"] += len(d["items"])
                    if not d.get("next"):
                        break
                    before = d["next"]
                    time.sleep(0.05)
                code, body = http.call("gateway_page_walk", G + "/api/v1/messages?limit=200", token=gtok)
                if code == 200:
                    pages["gw_pages"] += 1
                    pages["gw_items"] += len(json.loads(body).get("items", []))
            if now >= timers["gw_send"] and gw_stations:
                timers["gw_send"] = now + 20
                cs = load.rng.choice(gw_stations)
                http.call("gateway_sim_send", G + f"/api/v1/sim/stations/{cs}/send", token=gtok,
                          data=json.dumps({"text": f"endurance {int(now)}"}).encode(), method="POST")
            if now >= timers["ws_reconnect"]:
                timers["ws_reconnect"] = now + 5 * 60
                mlive.reconnect.set()
                hlive.reconnect.set()
            if not a.no_interruptions and now >= timers["home_fault"]:
                timers["home_fault"] = now + 7 * 60
                act = fault_cycle[fault_i % len(fault_cycle)]
                fault_i += 1
                code, _ = http.call("home_sim_fault", H + f"/api/v1/sim/{act}", token=tokens["home"], data=b"{}",
                                    method="POST")
                faults.append({"t": round(now - t0, 1), "component": "home", "action": act, "code": code})
            if not a.no_interruptions and now >= timers["map_restart"]:
                timers["map_restart"] = now + 20 * 60
                restarts.append(_restart_map(procs, start, M, a.stations, t0))
            # ---- sampling ----
            if now >= next_sample:
                row = {"t": round(now - t0, 1)}
                for name, (p, _, _) in procs.items():
                    pr = proc(p.pid)
                    row[name] = pr
                    row[name + "_pid"] = p.pid
                    row[name + "_data"] = dsize(os.path.join(tmp, name))
                    if pr:
                        last = prev_cpu.get(name)
                        if last and last[0] == p.pid and now > last[1]:
                            row[name + "_cpu_pct"] = round(100 * (pr["cpu_s"] - last[2]) / (now - last[1]), 2)
                        prev_cpu[name] = (p.pid, now, pr["cpu_s"])
                code, body = http.call("map_diagnostics", M + "/api/v1/diagnostics")
                if code == 200:
                    d = json.loads(body)
                    row["map_queue"] = {"live_clients": d.get("server", {}).get("live_clients"),
                                        "db": {k: d.get("database", {}).get(k) for k in
                                               ("stations", "positions", "dedupe_keys", "size_bytes")}}
                code, body = http.call("home_health", H + "/api/v1/health", token=tokens["home"])
                if code == 200:
                    row["home_health"] = _compact_health(json.loads(body))
                samples.append(row)
                next_sample += a.sample
                save(False)
            time.sleep(0.2)
    finally:
        STOP.set()
        for p, _, log in procs.values():
            if p.poll() is None:
                p.terminate()
        for p, _, log in procs.values():
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                p.kill()
            log.close()
        exits = {name: p.returncode for name, (p, _, _) in procs.items()}
        res_complete = time.time() >= end - 1
        save(res_complete)
        with open(out_json) as f:
            res = json.load(f)
        res["exit_codes_on_stop"] = exits
        res["data_dir"] = tmp
        with open(out_json, "w") as f:
            json.dump(res, f, indent=1)
        _markdown(res, os.path.join(a.out, "endurance_v2.md"))
    return 0


def _restart_map(procs, start, M, n_stations, t0) -> dict:
    p, _, log = procs["map"]
    t_stop = time.time()
    p.terminate()
    try:
        rc = p.wait(20)
    except subprocess.TimeoutExpired:
        p.kill()
        rc = "killed"
    log.close()
    stop_s = time.time() - t_stop
    start("map")
    t_start = time.time()
    answered = stations_back = None
    while time.time() - t_start < 120:
        if answered is None and LD.answers(M + "/api/v1/health"):
            answered = time.time() - t_start
        if answered is not None:
            try:
                with urllib.request.urlopen(M + "/api/v1/stations", timeout=5) as r:
                    if json.loads(r.read())["summary"]["stations"] >= n_stations:
                        stations_back = time.time() - t_start
                        break
            except (OSError, ValueError, KeyError):
                pass
        time.sleep(0.2)
    return {"t": round(t_stop - t0, 1), "component": "map", "exit_code": rc, "stop_s": round(stop_s, 2),
            "answer_s": None if answered is None else round(answered, 2),
            "stations_restored_s": None if stations_back is None else round(stations_back, 2)}


def _static_refs(html: str) -> list[str]:
    import re
    return [r for r in re.findall(r'(?:src|href)="(/[^"#?]+)"', html) if not r.endswith("/")]


def _compact_health(h: dict) -> dict:
    out = {}
    for k in ("overall", "state", "queue", "database", "db_bytes"):
        if k in h:
            out[k] = h[k]
    comps = h.get("components")
    if isinstance(comps, dict):
        out["components"] = {k: (v.get("state") if isinstance(v, dict) else v) for k, v in comps.items()}
    elif isinstance(comps, list):
        out["components"] = {c.get("name"): c.get("state") for c in comps if isinstance(c, dict)}
    return out


def _lat_summary(v: list[float]) -> dict:
    return {"n": len(v), "p50": pct(v, 0.5), "p95": pct(v, 0.95), "p99": pct(v, 0.99),
            "max": round(max(v), 2) if v else None}


def _markdown(res: dict, path: str) -> None:
    md = [f"# Integrated endurance run, active workload ({res['minutes_actual']} of {res['minutes_planned']} min, "
          "SIMULATED)", "",
          f"Label: {res.get('label') or '-'}. Complete: **{res['complete']}**. Stations: {res['stations']}. "
          f"Machine: {res['machine']['platform']}, {res['machine']['cpus']} CPUs, Python {res['machine']['python']}."
          " **Development container: not Raspberry Pi numbers.**", "",
          "| Process | RSS mean / p95 / max (KB) | RSS first → last | min RSS per 10 min (KB) | floor slope KB/h |"
          " threads first/max/last | fds first/max/last | CPU % mean / p95 / max |",
          "|---|---|---|---|---|---|---|---|"]
    for name, p in res["processes"].items():
        md.append(f"| {name} | {p['rss_kb_mean']} / {p['rss_kb_p95']} / {p['rss_kb_max']} | {p['rss_kb_first']} → "
                  f"{p['rss_kb_last']} | {' '.join(str(x) for x in p['rss_min_per_10min_kb'])} | "
                  f"{p['rss_floor_slope_kb_per_h']} | {'/'.join(str(x) for x in p['threads'])} | "
                  f"{'/'.join(str(x) for x in p['fds'])} | {p['cpu_pct_mean']} / {p['cpu_pct_p95']} / "
                  f"{p['cpu_pct_max']} |")
    md += ["", "| API probe | n | p50 ms | p95 ms | p99 ms | max ms |", "|---|---|---|---|---|---|"]
    for k, v in sorted(res["latency_ms"].items()):
        md.append(f"| {k} | {v['n']} | {v['p50']} | {v['p95']} | {v['p99']} | {v['max']} |")
    mw, hw = res["map_ws"], res["home_ws"]
    md += ["", f"Station Map live WebSocket: {mw['delivered']}/{mw['probes_sent']} probes delivered, "
               f"latency {mw['latency_ms']}, connects {mw['connects']}, connection errors {mw['errors']}.",
           f"Home Station WebSocket: {hw['events']} events, sequence gaps {hw['seq_gaps']}, repeats "
           f"{hw['repeats']}, resyncs {hw['resyncs']}, connects {hw['connects']}.",
           f"Ingest: {res['ingest']['events']} events, outcomes {res['ingest']['outcomes']}.",
           f"Pagination: {res['pagination']}.",
           f"Map restarts: {res['restarts']}.", f"Home faults: {len(res['faults'])}.",
           f"API errors: {res['api_error_count']} (codes: "
           f"{sorted({(e['probe'], e['code']) for e in res['api_errors']})[:20]})."]
    open(path, "w").write("\n".join(md) + "\n")


if __name__ == "__main__":
    sys.exit(main())
