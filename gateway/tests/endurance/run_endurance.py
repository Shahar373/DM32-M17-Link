# SPDX-License-Identifier: MIT
"""Endurance run of the vehicle gateway against its simulator (HOST measurement; never a Raspberry Pi number).

    python gateway/tests/endurance/run_endurance.py --minutes 10 --time-scale 10 --out report.json

What it does:

1. Starts ``python -m m17link_vgw sim`` as a child process with a fresh data directory, at the given time scale (the
   simulated stations talk and move faster; wall-clock timers such as WebSocket pings do not).
2. Connects a WebSocket client and timestamps every event: latency = receive time - the event's own ``ts``.
3. Sends one text message every ``--send-every`` seconds to a simulated station and times POST → TRANSMITTED
   (and → ACKNOWLEDGED when the station answers).
4. Samples the process's RSS and CPU time from /proc, and the database size, every 10 s.
5. Halfway through, kills the gateway with SIGKILL while messages are queued, restarts it on the same data, and
   measures the time to a healthy /api/v1/health, the recovery summary and that nothing was transmitted
   automatically (held messages stay held).

It prints and writes a JSON report. Numbers are what this machine measured, nothing else; the script never
invents or extrapolates a value.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

PAGE = os.sysconf("SC_PAGE_SIZE")
TICKS = os.sysconf("SC_CLK_TCK")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(port: int, method: str, path: str, body: dict | None = None, timeout: float = 10.0):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def proc_sample(pid: int) -> tuple[float, float] | None:
    """(rss_mb, cpu_seconds) of one process, from /proc."""
    try:
        with open(f"/proc/{pid}/statm") as f:
            rss = int(f.read().split()[1]) * PAGE / 1e6
        with open(f"/proc/{pid}/stat") as f:
            parts = f.read().rsplit(")", 1)[1].split()
        cpu = (int(parts[11]) + int(parts[12])) / TICKS
        return rss, cpu
    except (OSError, IndexError, ValueError):
        return None


def db_mb(data: str) -> float:
    total = 0
    for name in os.listdir(data):
        if name.startswith("gateway.sqlite3"):
            total += os.path.getsize(os.path.join(data, name))
    return total / 1e6


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


class Gateway:
    def __init__(self, data: str, port: int, time_scale: float, log_path: str):
        self.data, self.port, self.time_scale, self.log_path = data, port, time_scale, log_path
        self.p: subprocess.Popen | None = None

    def start(self) -> float:
        t0 = time.monotonic()
        log = open(self.log_path, "ab")
        self.p = subprocess.Popen([sys.executable, "-m", "m17link_vgw", "sim", "--data", self.data, "--port",
                                   str(self.port), "--time-scale", str(self.time_scale)],
                                  stdout=log, stderr=subprocess.STDOUT)
        while time.monotonic() - t0 < 60:
            if self.p.poll() is not None:
                raise RuntimeError(f"gateway exited with {self.p.returncode}; see {self.log_path}")
            try:
                if http(self.port, "GET", "/api/v1/health", timeout=2).get("ok"):
                    return time.monotonic() - t0
            except OSError:
                pass
            time.sleep(0.1)
        raise RuntimeError("gateway not healthy within 60 s")

    def kill9(self) -> None:
        if self.p and self.p.poll() is None:
            self.p.send_signal(signal.SIGKILL)
            self.p.wait()

    def stop(self) -> int | None:
        if self.p and self.p.poll() is None:
            self.p.send_signal(signal.SIGTERM)
            try:
                return self.p.wait(30)
            except subprocess.TimeoutExpired:
                self.p.kill()
                return None
        return self.p.returncode if self.p else None


class WsClient(threading.Thread):
    def __init__(self, port: int):
        super().__init__(daemon=True)
        self.port = port
        self.latencies: list[float] = []
        self.events = 0
        self.by_type: dict[str, int] = {}
        self.state_times: dict[str, dict[str, float]] = {}
        self.reconnects = 0
        self.stop_flag = False
        self.last_seq = 0
        self.gaps = 0

    def run(self) -> None:
        from websockets.sync.client import connect
        while not self.stop_flag:
            try:
                with connect(f"ws://127.0.0.1:{self.port}/api/v1/ws?since={self.last_seq}", open_timeout=5) as ws:
                    while not self.stop_flag:
                        try:
                            raw = ws.recv(timeout=1)
                        except TimeoutError:
                            continue
                        now = time.time()
                        ev = json.loads(raw)
                        if ev.get("type") == "hello":
                            continue
                        seq = ev.get("seq", 0)
                        if self.last_seq and seq > self.last_seq + 1:
                            self.gaps += 1
                        self.last_seq = max(self.last_seq, seq)
                        self.events += 1
                        t = ev.get("type", "?")
                        self.by_type[t] = self.by_type.get(t, 0) + 1
                        if "ts" in ev:
                            self.latencies.append((now - ev["ts"]) * 1000)
                        if t == "message.state":
                            d = ev.get("data") or {}
                            if d.get("id") and d.get("state"):
                                self.state_times.setdefault(d["id"], {}).setdefault(d["state"], now)
            except Exception:  # noqa: BLE001 - the gateway restarts mid-run on purpose
                if self.stop_flag:
                    return
                self.reconnects += 1
                time.sleep(0.5)


def main() -> int:
    try:
        return _main()
    finally:
        for g in _CHILDREN:
            g.kill9()


_CHILDREN: list[Gateway] = []


def _main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10.0)
    ap.add_argument("--time-scale", type=float, default=10.0)
    ap.add_argument("--send-every", type=float, default=5.0, help="seconds between outgoing text messages")
    ap.add_argument("--no-crash", action="store_true", help="skip the SIGKILL/restart step")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    work = tempfile.mkdtemp(prefix="vgw-endurance-")
    data = os.path.join(work, "data")
    port = free_port()
    gw = Gateway(data, port, a.time_scale, os.path.join(work, "gateway.log"))
    _CHILDREN.append(gw)
    report: dict = {"label": "HOST", "machine": {"platform": platform.platform(), "machine": platform.machine(),
                                                 "python": platform.python_version(), "cpus": os.cpu_count()},
                    "params": vars(a), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    report["startup_s"] = round(gw.start(), 2)
    ws = WsClient(port)
    ws.start()
    stations = ["4X1ABC", "4X5DEF", "4Z4XYZ", "4X1QRP"]
    sent: dict[str, float] = {}
    samples = []
    errors = []
    t_start = time.monotonic()
    duration = a.minutes * 60
    next_send = next_sample = t_start
    crash_done = a.no_crash
    cpu0 = proc_sample(gw.p.pid)
    wall0 = time.monotonic()
    i = 0
    while time.monotonic() - t_start < duration:
        now = time.monotonic()
        if now >= next_send:
            text = f"endurance {i} שלום"
            try:
                m = http(port, "POST", "/api/v1/messages", {"station": stations[i % 4], "text": text,
                                                             "request_id": f"end-{i}"})
                sent[m["id"]] = time.time()
            except Exception as e:  # noqa: BLE001
                errors.append(f"send {i}: {e!r}")
            i += 1
            next_send += a.send_every
        if now >= next_sample:
            s = proc_sample(gw.p.pid)
            if s:
                samples.append({"t_s": round(now - t_start, 1), "rss_mb": round(s[0], 1), "cpu_s": round(s[1], 2),
                                "db_mb": round(db_mb(data), 3)})
            next_sample += 10
        if not crash_done and now - t_start >= duration / 2:
            crash_done = True
            # queue a few messages that cannot all have gone out yet, then kill -9
            queued = []
            for k in range(5):
                try:
                    queued.append(http(port, "POST", "/api/v1/messages",
                                       {"station": "4X1QRP", "text": f"before crash {k}"})["id"])
                except Exception as e:  # noqa: BLE001
                    errors.append(f"pre-crash send: {e!r}")
            pre_cpu = proc_sample(gw.p.pid)
            gw.kill9()
            report["cpu_before_crash"] = {"wall_s": round(time.monotonic() - wall0, 1),
                                          "cpu_s": round(pre_cpu[1] - cpu0[1], 2) if pre_cpu and cpu0 else None}
            restart_s = gw.start()
            st = http(port, "GET", "/api/v1/status")
            msgs = {q: http(port, "GET", f"/api/v1/messages/{q}") for q in queued}
            states = {}
            for q, m in msgs.items():
                key = m["state"] + ("/held" if m.get("held") else "")
                states[key] = states.get(key, 0) + 1
            time.sleep(3)  # give the pump time: held messages must not move
            after = {q: http(port, "GET", f"/api/v1/messages/{q}")["state"] for q in queued}
            report["crash_recovery"] = {
                "restart_to_healthy_s": round(restart_s, 2),
                "queued_before_kill": len(queued),
                "states_after_restart": states,
                "sent_automatically_after_restart": sum(1 for q in queued if after[q] in
                                                        ("TRANSMITTING", "TRANSMITTED", "ACKNOWLEDGED")
                                                        and msgs[q]["state"] not in
                                                        ("TRANSMITTED", "ACKNOWLEDGED")),
                "alerts": [x["code"] for x in st.get("alerts", [])],
            }
            cpu0 = proc_sample(gw.p.pid)
            wall0 = time.monotonic()
            # release the held messages so the rest of the run continues normally
            try:
                http(port, "POST", "/api/v1/messages/release", {})
            except Exception as e:  # noqa: BLE001
                errors.append(f"release: {e!r}")
        time.sleep(0.05)

    end_cpu = proc_sample(gw.p.pid)
    wall = time.monotonic() - wall0
    time.sleep(2)
    rc = gw.stop()
    ws.stop_flag = True
    ws.join(5)
    import sqlite3
    con = sqlite3.connect(os.path.join(data, "gateway.sqlite3"))
    states = dict(con.execute("SELECT state, COUNT(*) FROM messages WHERE direction='out' GROUP BY state").fetchall())
    received = con.execute("SELECT COUNT(*) FROM messages WHERE direction='in'").fetchone()[0]
    positions = con.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
    con.close()

    to_tx = [ws.state_times[m]["TRANSMITTED"] - t for m, t in sent.items()
             if "TRANSMITTED" in ws.state_times.get(m, {})]
    to_ack = [ws.state_times[m]["ACKNOWLEDGED"] - t for m, t in sent.items()
              if "ACKNOWLEDGED" in ws.state_times.get(m, {})]
    rss = [s["rss_mb"] for s in samples]
    report.update({
        "duration_s": round(time.monotonic() - t_start, 1),
        "messages_sent_via_api": len(sent),
        "outgoing_states_at_end": states,
        "incoming_messages_stored": received,
        "positions_stored": positions,
        "post_to_transmitted_s": {"n": len(to_tx), "median": round(statistics.median(to_tx), 3) if to_tx else None,
                                  "p95": round(pct(to_tx, 0.95), 3) if to_tx else None,
                                  "max": round(max(to_tx), 3) if to_tx else None},
        "post_to_acknowledged_s": {"n": len(to_ack),
                                   "median": round(statistics.median(to_ack), 3) if to_ack else None,
                                   "p95": round(pct(to_ack, 0.95), 3) if to_ack else None},
        "ws": {"events": ws.events, "by_type": ws.by_type, "reconnects": ws.reconnects, "seq_gaps": ws.gaps,
               "latency_ms": {"median": round(statistics.median(ws.latencies), 2) if ws.latencies else None,
                              "p95": round(pct(ws.latencies, 0.95), 2) if ws.latencies else None,
                              "p99": round(pct(ws.latencies, 0.99), 2) if ws.latencies else None,
                              "max": round(max(ws.latencies), 2) if ws.latencies else None}},
        "rss_mb": {"first": rss[0] if rss else None, "max": max(rss) if rss else None,
                   "last": rss[-1] if rss else None},
        "cpu_percent_of_one_core_after_restart": round(100 * (end_cpu[1] - cpu0[1]) / wall, 1)
        if end_cpu and cpu0 and wall > 0 else None,
        "db_mb": {"first": samples[0]["db_mb"] if samples else None, "last": samples[-1]["db_mb"] if samples else None},
        "samples": samples,
        "errors": errors[:50],
        "error_count": len(errors),
        "clean_exit_code": rc,
        "work_dir": work,
    })
    text = json.dumps(report, indent=1, ensure_ascii=False)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
