# SPDX-License-Identifier: MIT
"""Phase 16.2G: the 24-hour validation runner for a Raspberry Pi 5 (or any Linux host). READ-ONLY monitoring.

    # the installed services (systemd), as they run on the Pi: watch them, change nothing
    python3 tools/phase16_2/pi_validation.py run --attach --hours 24 --out ~/m17link-validation

    # no installation: the three offline demos (SIMULATED receivers, radios, positions; mock Telegram)
    python3 tools/phase16_2/pi_validation.py run --simulated --hours 24 --out ~/m17link-validation

    # after a power cut, a reboot or Ctrl+C: the same command again continues the same run until its planned end
    python3 tools/phase16_2/pi_validation.py run --attach --out ~/m17link-validation

    # a summary at any time, also of an unfinished run
    python3 tools/phase16_2/pi_validation.py summary ~/m17link-validation

Every --interval seconds (default 60) one line goes to snapshots.jsonl (flushed and fsynced): per process CPU %,
RSS, peak RSS (VmHWM), open file descriptors, threads and its PID (a PID change is a restart); the databases' sizes
(with -wal); free disk; the CPU temperature and throttling flags; each service's health endpoint (latency and
answer) and its queue/backlog numbers when the endpoint gives them; new error lines in the services' journals or log
files. state.json holds the planned end, so a restarted runner continues instead of starting over; a gap in the
samples is reported as a monitoring interruption, never filled in.

It opens no radio, SDR or serial port, sends nothing to Telegram, transmits nothing and does not start, stop or
restart installed services (--simulated starts and stops only its own demo processes). Results are labelled HARDWARE
only when /proc/device-tree/model names a Raspberry Pi and --attach watched the installed services; otherwise
SIMULATION (Pi) or HOST.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PATHS = ["gateway", "home_station", "sdr", "station_map", os.path.join("host", "sdk", "python"), "tools"]

# what --attach looks for: systemd unit -> health URL, databases, log files
UNITS = {
    "gateway": {"unit": "m17link-gateway.service", "match": "m17link-gateway", "health": "http://127.0.0.1:8017/api/v1/livez",
                "dbs": ["/var/lib/m17link-gateway/gateway.sqlite3"]},
    "home": {"unit": "m17link-home.service", "match": "m17link-home", "health": "http://127.0.0.1:8020/api/v1/livez",
             "dbs": ["/var/lib/m17link-home/home.sqlite3"]},
    "home-receiver": {"unit": "m17link-home-receiver.service", "match": "m17link-home-receiver", "health": None,
                      "dbs": []},
    "map": {"unit": "m17link-station-map.service", "match": "m17link_station_map",
            "health": "http://127.0.0.1:8417/api/v1/health", "dbs": []},
}


# ---- /proc readers (Linux; no third-party packages, so it runs on a bare Raspberry Pi OS) ------------------------
def _read(p: str) -> str | None:
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def _status(pid: int) -> dict:
    out = {}
    for ln in (_read(f"/proc/{pid}/status") or "").splitlines():
        k, _, v = ln.partition(":")
        if k in ("VmRSS", "VmHWM", "Threads"):
            out[k] = int(v.split()[0])
    return out


def _cpu_ticks(pid: int) -> int | None:
    s = _read(f"/proc/{pid}/stat")
    if not s:
        return None
    f = s[s.rfind(")") + 2:].split()
    return int(f[11]) + int(f[12])                     # utime + stime


def _fds(pid: int) -> int | None:
    try:
        return len(os.listdir(f"/proc/{pid}/fd"))
    except OSError:
        return None


def _cmdline(pid: int) -> str:
    return (_read(f"/proc/{pid}/cmdline") or "").replace("\0", " ").strip()


def _children(pid: int) -> list[int]:
    out = []
    for d in os.listdir("/proc"):
        if d.isdigit():
            s = _read(f"/proc/{d}/stat")
            if s and int(s[s.rfind(")") + 2:].split()[1]) == pid:
                out.append(int(d))
    return out


def unit_pid(unit: str) -> int | None:
    if not shutil.which("systemctl"):
        return None
    try:
        r = subprocess.run(["systemctl", "show", "-p", "MainPID", "--value", unit], capture_output=True, text=True,
                           timeout=5)
        pid = int((r.stdout or "0").strip() or 0)
        return pid or None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def find_pid(match: str) -> int | None:
    me = os.getpid()
    for d in os.listdir("/proc"):
        if d.isdigit() and int(d) != me and match in _cmdline(int(d)) and "pi_validation" not in _cmdline(int(d)):
            return int(d)
    return None


def http(url: str, timeout: float = 5.0) -> dict:
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json"}),
                                    timeout=timeout) as r:
            body = r.read(200_000)
            code = r.status
    except urllib.error.HTTPError as e:
        body, code = e.read(2000), e.code
    except (OSError, ValueError) as e:
        return {"ok": False, "error": type(e).__name__, "ms": round((time.perf_counter() - t) * 1000, 1)}
    ms = round((time.perf_counter() - t) * 1000, 1)
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    out = {"ok": code == 200, "code": code, "ms": ms}
    if isinstance(data, dict):                              # queue / backlog numbers, when the endpoint gives them
        for k in ("queue", "queues", "backlog", "pending", "ws_clients", "stations", "alive", "status"):
            if k in data and isinstance(data[k], (int, float, str, bool, dict)):
                out[k] = data[k] if not isinstance(data[k], dict) else {kk: vv for kk, vv in list(data[k].items())[:12]
                                                                       if isinstance(vv, (int, float, str, bool))}
    return out


def machine() -> dict:
    model = (_read("/proc/device-tree/model") or "").replace("\0", "").strip()
    mem = {}
    for ln in (_read("/proc/meminfo") or "").splitlines()[:3]:
        k, _, v = ln.partition(":")
        mem[k] = v.strip()
    return {"model": model or None, "is_raspberry_pi": "Raspberry Pi" in model, "arch": os.uname().machine,
            "kernel": os.uname().release, "cpus": os.cpu_count(), "mem": mem, "python": sys.version.split()[0]}


def thermal() -> dict:
    t = _read("/sys/class/thermal/thermal_zone0/temp")
    th = None
    if shutil.which("vcgencmd"):
        try:
            th = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True,
                                timeout=5).stdout.strip().partition("=")[2] or None
        except (OSError, subprocess.SubprocessError):
            pass
    return {"temp_c": round(int(t) / 1000, 1) if t and t.strip().isdigit() else None, "throttled": th}


class Journal:
    """New error lines since the last sample: journalctl for units, or the tail of a log file. Counts only."""

    def __init__(self):
        self.pos: dict[str, int] = {}
        self.since = time.strftime("%Y-%m-%d %H:%M:%S")

    def unit_errors(self, unit: str) -> int | None:
        if not shutil.which("journalctl"):
            return None
        try:
            r = subprocess.run(["journalctl", "-u", unit, "--since", self.since, "-p", "err", "-o", "cat", "-q",
                                "--no-pager"], capture_output=True, text=True, timeout=20)
            return len([ln for ln in r.stdout.splitlines() if ln.strip()])
        except (OSError, subprocess.SubprocessError):
            return None

    def file_errors(self, path: str) -> int | None:
        try:
            size = os.path.getsize(path)
        except OSError:
            return None
        start = self.pos.get(path, 0)
        if size < start:
            start = 0                                       # rotated
        with open(path, "rb") as f:
            f.seek(start)
            chunk = f.read()
        self.pos[path] = start + len(chunk)
        return sum(1 for ln in chunk.splitlines() if b"ERROR" in ln or b"Traceback" in ln)

    def tick(self) -> None:
        self.since = time.strftime("%Y-%m-%d %H:%M:%S")


# ---- the simulated deployment (no installation needed) -----------------------------------------------------------
class SimDeployment:
    """The three offline demos on loopback ports, data in DIR/sim-data. Owned by this runner: stopped at the end."""

    def __init__(self, out: str, ports: dict):
        self.data = os.path.join(out, "sim-data")
        self.logs = os.path.join(out, "sim-logs")
        os.makedirs(self.data, exist_ok=True)
        os.makedirs(self.logs, exist_ok=True)
        self.ports = ports
        self.procs: dict[str, subprocess.Popen] = {}

    def specs(self) -> dict:
        py, d, p = sys.executable, self.data, self.ports
        return {
            "gateway": ([py, "-m", "m17link_gateway", "demo", "--port", str(p["gateway"]), "--scenario", "--data-dir",
                         os.path.join(d, "gateway"), "--token-file", os.path.join(d, "gateway-admin.token")],
                        f"http://127.0.0.1:{p['gateway']}/api/v1/livez", [os.path.join(d, "gateway", "gateway.sqlite3")]),
            "map": ([py, "-m", "m17link_station_map", "demo", "--demo", "--host", "127.0.0.1", "--port",
                     str(p["map"]), "--data-dir", os.path.join(d, "map")],
                    f"http://127.0.0.1:{p['map']}/api/v1/health", [os.path.join(d, "map", "station_map.sqlite3")]),
            "home": ([py, "-m", "m17link_home", "demo", "--port", str(p["home"]), "--data-dir", os.path.join(d, "home"),
                      "--station-map", f"http://127.0.0.1:{p['map']}/"],
                     f"http://127.0.0.1:{p['home']}/api/v1/livez", [os.path.join(d, "home", "home.sqlite3")]),
        }

    def start(self) -> None:
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(os.path.join(ROOT, x) for x in PATHS), PYTHONUNBUFFERED="1")
        for k, (cmd, _, _) in self.specs().items():
            if k in self.procs and self.procs[k].poll() is None:
                continue
            log = open(os.path.join(self.logs, f"{k}.log"), "ab")
            self.procs[k] = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
            log.close()
            if k == "map":
                time.sleep(1.5)                              # the Home Station links to the map

    def stop(self) -> None:
        for p in self.procs.values():
            if p.poll() is None:
                p.send_signal(signal.SIGINT)
        end = time.time() + 15
        for p in self.procs.values():
            try:
                p.wait(max(0.1, end - time.time()))
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(5)


# ---- the run -----------------------------------------------------------------------------------------------------
def load_state(out: str) -> dict | None:
    try:
        with open(os.path.join(out, "state.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save_state(out: str, st: dict) -> None:
    p = os.path.join(out, "state.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(p + ".tmp", p)


def cmd_run(a) -> int:
    if not sys.platform.startswith("linux"):
        print("This runner reads /proc: run it on the Raspberry Pi (Linux).", file=sys.stderr)
        return 2
    out = os.path.abspath(os.path.expanduser(a.out))
    os.makedirs(out, exist_ok=True)
    st = load_state(out)
    now = time.time()
    if st and not st.get("finished"):
        mode = st["mode"]
        print(f"Continuing the run started {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st['started']))}; "
              f"planned end {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st['planned_end']))}")
        st.setdefault("resumes", []).append(now)
    else:
        if st and st.get("finished") and not a.new:
            print(f"{out} holds a finished run: pass --new to start another in it, or choose another --out.")
            return 2
        mode = "attach" if a.attach else "simulated"
        m = machine()
        label = ("HARDWARE" if m["is_raspberry_pi"] and mode == "attach" else
                 "SIMULATION (on a Raspberry Pi)" if m["is_raspberry_pi"] else
                 "HOST (not a Raspberry Pi: these are not Pi numbers)")
        st = {"what": "M17Link 24-hour validation (Phase 16.2G)", "mode": mode, "label": label, "machine": m,
              "started": now, "planned_end": now + a.hours * 3600, "interval_s": a.interval, "resumes": [],
              "ports": {"gateway": a.ports[0], "map": a.ports[1], "home": a.ports[2]}, "finished": False}
        if os.path.exists(os.path.join(out, "snapshots.jsonl")):
            os.replace(os.path.join(out, "snapshots.jsonl"), os.path.join(out, f"snapshots-{int(now)}.old.jsonl"))
    save_state(out, st)
    print(f"mode {st['mode']}, label {st['label']}, output {out}")

    sim = SimDeployment(out, st["ports"]) if st["mode"] == "simulated" else None
    if sim:
        sim.start()
        time.sleep(3)
    stop = {"flag": False}

    def on_sig(*_):
        stop["flag"] = True
    signal.signal(signal.SIGINT, on_sig)
    signal.signal(signal.SIGTERM, on_sig)

    journal = Journal()
    prev_ticks: dict[str, tuple[int, float, int]] = {}
    hz = os.sysconf("SC_CLK_TCK")
    snap_path = os.path.join(out, "snapshots.jsonl")
    try:
        with open(snap_path, "a", encoding="utf-8") as snaps:
            while not stop["flag"] and time.time() < st["planned_end"]:
                t0 = time.time()
                rec = {"t": round(t0, 1), "procs": {}, "dbs": {}, "health": {}, "errors": {}}
                targets = {}
                if sim:
                    for k, (cmd, health, dbs) in sim.specs().items():
                        p = sim.procs.get(k)
                        targets[k] = (p.pid if p and p.poll() is None else None, health, dbs,
                                      ("file", os.path.join(sim.logs, f"{k}.log")))
                else:
                    for k, u in UNITS.items():
                        pid = unit_pid(u["unit"]) or find_pid(u["match"])
                        if pid is None and not a.all_units:
                            continue
                        targets[k] = (pid, u["health"], u["dbs"], ("unit", u["unit"]))
                for k, (pid, health, dbs, logsrc) in targets.items():
                    pr: dict = {"pid": pid}
                    if pid:
                        s = _status(pid)
                        ticks = _cpu_ticks(pid)
                        pr.update(rss_kb=s.get("VmRSS"), peak_rss_kb=s.get("VmHWM"), threads=s.get("Threads"),
                                  fds=_fds(pid), children=len(_children(pid)))
                        last = prev_ticks.get(k)
                        if ticks is not None and last and last[2] == pid:
                            pr["cpu_pct"] = round(100 * (ticks - last[0]) / hz / max(0.001, t0 - last[1]), 1)
                        if ticks is not None:
                            prev_ticks[k] = (ticks, t0, pid)
                    rec["procs"][k] = pr
                    if health:
                        rec["health"][k] = http(health)
                    for db in dbs:
                        rec["dbs"][db] = {sfx or "db": os.path.getsize(db + sfx) for sfx in ("", "-wal")
                                          if os.path.exists(db + sfx)}
                    rec["errors"][k] = (journal.file_errors(logsrc[1]) if logsrc[0] == "file"
                                        else journal.unit_errors(logsrc[1]))
                journal.tick()
                du = shutil.disk_usage(out if sim else "/var/lib" if os.path.isdir("/var/lib") else out)
                rec["disk"] = {"free_mb": du.free // 2**20, "used_pct": round(100 * du.used / du.total, 1)}
                rec["thermal"] = thermal()
                la = (_read("/proc/loadavg") or "0 0 0").split()[:3]
                rec["load"] = [float(x) for x in la]
                snaps.write(json.dumps(rec) + "\n")
                snaps.flush()
                os.fsync(snaps.fileno())
                if sim and a.restart_dead:
                    sim.start()                                # a demo that died comes back (counted as a restart)
                while not stop["flag"] and time.time() < min(st["planned_end"], t0 + st["interval_s"]):
                    time.sleep(0.5)
    finally:
        if sim:
            sim.stop()
        if time.time() >= st["planned_end"]:
            st["finished"] = True
        st["last_exit"] = time.time()
        save_state(out, st)
        summarise(out, write=True)
    print(f"{'finished' if st['finished'] else 'stopped early (run the same command to continue)'}; "
          f"summary in {out}/summary.md")
    return 0


# ---- the summary (works on an unfinished run) ----------------------------------------------------------------------
def _p(xs, q):
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def _slope_per_h(ts, ys):
    pts = [(t, y) for t, y in zip(ts, ys) if y is not None]
    if len(pts) < 3:
        return None
    n = len(pts)
    mt = sum(t for t, _ in pts) / n
    my = sum(y for _, y in pts) / n
    den = sum((t - mt) ** 2 for t, _ in pts)
    return None if den == 0 else sum((t - mt) * (y - my) for t, y in pts) / den * 3600


def summarise(out: str, write: bool = False) -> dict:
    st = load_state(out) or {}
    recs = []
    try:
        with open(os.path.join(out, "snapshots.jsonl"), encoding="utf-8") as f:
            for ln in f:
                try:
                    recs.append(json.loads(ln))
                except ValueError:
                    pass                                     # a line cut by a power loss
    except OSError:
        pass
    iv = st.get("interval_s", 60)
    gaps = [{"from": a["t"], "to": b["t"], "s": round(b["t"] - a["t"])} for a, b in zip(recs, recs[1:])
            if b["t"] - a["t"] > 3 * iv]
    s = {"label": st.get("label"), "mode": st.get("mode"), "machine": st.get("machine"), "samples": len(recs),
         "finished": st.get("finished", False), "resumes": len(st.get("resumes", [])),
         "hours_covered": round((recs[-1]["t"] - recs[0]["t"]) / 3600, 2) if len(recs) > 1 else 0,
         "planned_hours": round((st.get("planned_end", 0) - st.get("started", 0)) / 3600, 2) if st else None,
         "monitoring_gaps": gaps, "procs": {}, "dbs": {}, "health": {}}
    keys = sorted({k for r in recs for k in r.get("procs", {})})
    for k in keys:
        rows = [(r["t"], r["procs"][k]) for r in recs if k in r.get("procs", {})]
        ts = [t for t, _ in rows]
        rss = [p.get("rss_kb") for _, p in rows]
        pids = [p.get("pid") for _, p in rows]
        # a PID change between two samples is a restart; across a monitoring gap (the runner itself was stopped and
        # resumed) it is counted apart, because --simulated starts its demos again on resume
        gap_at = {g["to"] for g in gaps}
        changes = [(ts[i + 1] in gap_at) for i, (a, b) in enumerate(zip(pids, pids[1:])) if a and b and a != b]
        restarts = changes.count(False)
        down = sum(1 for p in pids if not p)
        # leak test on the per-hour MINIMUM RSS: caches and history grow and shrink; a leak lifts the floor
        hours: dict[int, int] = {}
        for t, v in zip(ts, rss):
            if v is not None:
                h = int((t - ts[0]) // 3600)
                hours[h] = min(hours.get(h, v), v)
        fl = sorted(hours.items())
        s["procs"][k] = {
            "rss_mb": {"first": _mb(next((v for v in rss if v), None)), "last": _mb(next((v for v in reversed(rss) if v),
                                                                                       None)),
                       "min": _mb(_p(rss, 0)), "p95": _mb(_p(rss, .95)), "max": _mb(_p(rss, 1))},
            "peak_rss_mb": _mb(max([p.get("peak_rss_kb") or 0 for _, p in rows] or [0])),
            "rss_slope_mb_per_h": _r(_slope_per_h(ts, [v / 1024 if v else None for v in rss])),
            "rss_floor_by_hour_mb": [_mb(v) for _, v in fl],
            "rss_floor_slope_mb_per_h": _r(_slope_per_h([h * 3600 for h, _ in fl], [v / 1024 for _, v in fl])),
            "cpu_pct": {"mean": _r(_mean([p.get("cpu_pct") for _, p in rows])), "p95": _p([p.get("cpu_pct") for _, p in
                                                                                         rows], .95),
                        "max": _p([p.get("cpu_pct") for _, p in rows], 1)},
            "fds": {"first": next((p.get("fds") for _, p in rows if p.get("fds") is not None), None),
                    "last": next((p.get("fds") for _, p in reversed(rows) if p.get("fds") is not None), None),
                    "max": _p([p.get("fds") for _, p in rows], 1),
                    "slope_per_h": _r(_slope_per_h(ts, [p.get("fds") for _, p in rows]))},
            "threads": {"first": next((p.get("threads") for _, p in rows if p.get("threads")), None),
                        "max": _p([p.get("threads") for _, p in rows], 1),
                        "last": next((p.get("threads") for _, p in reversed(rows) if p.get("threads")), None)},
            "restarts": restarts, "restarts_across_monitoring_gaps": changes.count(True), "samples_down": down,
            "errors": sum(r.get("errors", {}).get(k) or 0 for r in recs)}
    for r in recs:
        for k, h in r.get("health", {}).items():
            d = s["health"].setdefault(k, {"ok": 0, "fail": 0, "ms": []})
            d["ok" if h.get("ok") else "fail"] += 1
            d["ms"].append(h.get("ms"))
    for k, d in s["health"].items():
        ms = d.pop("ms")
        d.update(p50_ms=_p(ms, .5), p95_ms=_p(ms, .95), max_ms=_p(ms, 1))
    for db in sorted({db for r in recs for db in r.get("dbs", {})}):
        vals = [(r["t"], r["dbs"][db]) for r in recs if db in r.get("dbs", {})]
        s["dbs"][db] = {"first_mb": _mb((vals[0][1].get("db") or 0) / 1024), "last_mb": _mb((vals[-1][1].get("db")
                                                                                             or 0) / 1024),
                        "wal_max_mb": _mb(max(v.get("-wal", 0) for _, v in vals) / 1024),
                        "slope_mb_per_h": _r(_slope_per_h([t for t, _ in vals], [(v.get("db") or 0) / 2**20
                                                                                 for _, v in vals]))}
    temps = [r.get("thermal", {}).get("temp_c") for r in recs]
    s["thermal"] = {"max_c": _p(temps, 1), "p95_c": _p(temps, .95),
                    "throttled_values": sorted({r.get("thermal", {}).get("throttled") for r in recs} - {None, "0x0"})}
    s["disk_free_mb"] = {"first": recs[0]["disk"]["free_mb"] if recs else None,
                         "last": recs[-1]["disk"]["free_mb"] if recs else None}
    if write:
        with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as f:
            json.dump(s, f, indent=1)
        with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as f:
            f.write(to_md(s))
    return s


def _mb(kb):
    return None if kb is None else round(kb / 1024, 1)


def _r(x, n=2):
    return None if x is None else round(x, n)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def to_md(s: dict) -> str:
    m = s.get("machine") or {}
    lines = [f"# M17Link validation run: {s.get('label')}", "",
             f"Machine: {m.get('model') or 'unknown'} ({m.get('arch')}), {m.get('cpus')} CPUs. Mode: {s.get('mode')}.",
             f"Covered {s['hours_covered']} h of {s.get('planned_hours')} h planned, {s['samples']} samples, "
             f"{'finished' if s['finished'] else 'NOT finished'}, resumed {s['resumes']} time(s).",
             f"Monitoring gaps (no samples for more than 3 intervals): {len(s['monitoring_gaps'])}.", "",
             "| Process | RSS first/last/max MB | peak MB | RSS floor slope MB/h | CPU mean/p95 % | fds first/last/max |"
             " threads max | restarts | errors |", "|---|---|---|---|---|---|---|---|---|"]
    for k, p in s["procs"].items():
        r = p["rss_mb"]
        lines.append(f"| {k} | {r['first']}/{r['last']}/{r['max']} | {p['peak_rss_mb']} | "
                     f"{p['rss_floor_slope_mb_per_h']} | {p['cpu_pct']['mean']}/{p['cpu_pct']['p95']} | "
                     f"{p['fds']['first']}/{p['fds']['last']}/{p['fds']['max']} | {p['threads']['max']} | "
                     f"{p['restarts']} | {p['errors']} |")
    lines += ["", "| Health | ok | failed | p50 ms | p95 ms |", "|---|---|---|---|---|"]
    lines += [f"| {k} | {h['ok']} | {h['fail']} | {h['p50_ms']} | {h['p95_ms']} |" for k, h in s["health"].items()]
    lines += ["", "| Database | first MB | last MB | WAL max MB | growth MB/h |", "|---|---|---|---|---|"]
    lines += [f"| {k} | {d['first_mb']} | {d['last_mb']} | {d['wal_max_mb']} | {d['slope_mb_per_h']} |"
              for k, d in s["dbs"].items()]
    t = s["thermal"]
    lines += ["", f"Temperature max {t['max_c']} °C (p95 {t['p95_c']}); throttling flags seen: "
                  f"{', '.join(t['throttled_values']) or 'none'}. Disk free {s['disk_free_mb']['first']} -> "
                  f"{s['disk_free_mb']['last']} MB.", "",
              "The RSS floor slope uses each hour's minimum RSS: caches and in-memory history raise the average and the "
              "peak, a leak raises the floor. A run shorter than about 6 hours cannot separate the two."]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--attach", action="store_true", help="watch the installed services (read-only)")
    g.add_argument("--simulated", action="store_true", help="run the offline demos (default)")
    p.add_argument("--hours", type=float, default=24.0)
    p.add_argument("--interval", type=float, default=60.0)
    p.add_argument("--out", default=os.path.join(tempfile.gettempdir(), "m17link-validation"))
    p.add_argument("--ports", type=int, nargs=3, default=[18017, 18417, 18020], metavar=("GATEWAY", "MAP", "HOME"))
    p.add_argument("--restart-dead", action="store_true", help="simulated mode: start a demo again if it died")
    p.add_argument("--all-units", action="store_true", help="attach mode: list units that are not running too")
    p.add_argument("--new", action="store_true", help="start a new run over a finished one in the same folder")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("summary")
    p.add_argument("out")
    p.set_defaults(fn=lambda a: print(to_md(summarise(os.path.abspath(os.path.expanduser(a.out)), write=True))) or 0)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
