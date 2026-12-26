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

Profiles (``--profile``) add a traffic mix on top; explicit options still win:

* ``realistic``: real time (time scale 1), the simulated stations' own traffic, one text every 2 min, an urgent
  text every 30 min, a 20 s voice message every 20 min, an out-of-order position every 10 min, a 5 min Internet
  outage at 25 % of the run and a 2 min radio-link outage at 60 %.
* ``congestion``: real time, one text every 5 s (720 per hour against a budget of 120), an urgent text every 5 min,
  a 25 s voice message every 2 min, an out-of-order position every 5 min, a 10 min Internet outage at 25 % and a 3 min
  radio-link outage at 60 %. The queue must stay bounded (limit, TTL), urgent messages must still go out, and the
  TX budgets must hold.

Every 10 s it also records the queue (depth, oldest wait, held, the head's waiting reason) and the TX budgets'
use from ``/api/v1/status``.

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
import urllib.error
import urllib.request
import uuid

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


def post_voice(port: int, station: str, wav: bytes, timeout: float = 60.0) -> dict:
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"station\"\r\n\r\n{station}\r\n"
            f"--{b}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"tone.wav\"\r\n"
            "Content-Type: audio/wav\r\n\r\n").encode() + wav + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/voice", data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def tone_wav(seconds: float) -> bytes:
    """A speech-band test signal (a sweeping tone), 8 kHz mono 16-bit WAV. SYNTHETIC audio."""
    import math
    import struct
    n = int(8000 * seconds)
    pcm = b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * (300 + 500 * (i / n)) * i / 8000)))
                   for i in range(n))
    hdr = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000,
                                                                                    2, 16)
    return hdr + b"data" + struct.pack("<I", len(pcm)) + pcm


PROFILES = {
    "realistic": {"time_scale": 1.0, "send_every": 120.0, "urgent_every": 1800.0, "voice_every": 1200.0,
                  "voice_seconds": 20.0, "ooo_every": 600.0, "internet_outage": (0.25, 300.0),
                  "link_outage": (0.60, 120.0)},
    "congestion": {"time_scale": 1.0, "send_every": 5.0, "urgent_every": 300.0, "voice_every": 120.0,
                   "voice_seconds": 25.0, "ooo_every": 300.0, "internet_outage": (0.25, 600.0),
                   "link_outage": (0.60, 180.0)},
}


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
    def __init__(self, data: str, port: int, time_scale: float, log_path: str, extra: tuple = ()):
        self.data, self.port, self.time_scale, self.log_path = data, port, time_scale, log_path
        self.extra = list(extra)
        self.p: subprocess.Popen | None = None

    def start(self) -> float:
        t0 = time.monotonic()
        log = open(self.log_path, "ab")
        self.p = subprocess.Popen([sys.executable, "-m", "m17link_vgw", "sim", "--data", self.data, "--port",
                                   str(self.port), "--time-scale", str(self.time_scale), *self.extra],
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
        self.last_type = ""
        self.gaps = 0
        self.jumps: list[dict] = []      # each gap: the two numbers, their types, and whether a missing number came later

    def run(self) -> None:
        from websockets.sync.client import connect
        while not self.stop_flag:
            try:
                with connect(f"ws://127.0.0.1:{self.port}/api/v1/ws?since={self.last_seq}", open_timeout=5) as ws:
                    open_jumps: list[dict] = []      # of this connection only: a restarted gateway numbers from 1 again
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
                            jump = {"after": self.last_seq, "got": seq, "after_type": self.last_type,
                                    "got_type": ev.get("type", "?"), "came_later": []}
                            open_jumps.append(jump)
                            self.jumps.append(jump)
                        for jump in open_jumps:
                            if jump["after"] < seq < jump["got"]:
                                jump["came_later"].append({"seq": seq, "type": ev.get("type", "?")})
                        if seq >= self.last_seq:
                            self.last_type = ev.get("type", "?")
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
    ap.add_argument("--profile", choices=sorted(PROFILES), default=None)
    ap.add_argument("--time-scale", type=float, default=None, help="default 10, or the profile's")
    ap.add_argument("--send-every", type=float, default=None, help="seconds between outgoing text messages (5)")
    ap.add_argument("--no-crash", action="store_true", help="skip the SIGKILL/restart step")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    prof = dict(PROFILES.get(a.profile or "", {}))
    a.time_scale = a.time_scale if a.time_scale is not None else prof.get("time_scale", 10.0)
    a.send_every = a.send_every if a.send_every is not None else prof.get("send_every", 5.0)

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
    urgent_sent: dict[str, float] = {}
    refused: dict[str, int] = {}
    voice_ids: list[str] = []
    ooo_checks = {"injected": 0, "newer_fix_stayed_current": 0, "older_fix_shown_current": 0, "not_received": 0}
    queue_samples = []
    outages = []
    wav = tone_wav(prof.get("voice_seconds", 20.0)) if prof.get("voice_every") else b""
    next_urgent = next_voice = next_ooo = None
    samples = []
    errors = []
    t_start = time.monotonic()
    duration = a.minutes * 60
    next_send = next_sample = t_start
    crash_done = a.no_crash
    cpu0 = proc_sample(gw.p.pid)
    wall0 = time.monotonic()
    i = 0
    if prof.get("urgent_every"):
        next_urgent = t_start + prof["urgent_every"] / 2
    if prof.get("voice_every"):
        next_voice = t_start + prof["voice_every"] / 3
    if prof.get("ooo_every"):
        next_ooo = t_start + prof["ooo_every"] / 4
    pending_outages = []
    for what, key in (("internet", "internet_outage"), ("link", "link_outage")):
        if prof.get(key):
            frac, secs = prof[key]
            pending_outages.append([t_start + frac * duration, t_start + frac * duration + secs, what, "pending"])

    def post_text(body: dict, book: dict, tag: str) -> None:
        try:
            m = http(port, "POST", "/api/v1/messages", body)
            book[m["id"]] = time.time()
        except urllib.error.HTTPError as e:
            code = "?"
            try:
                code = json.loads(e.read() or b"{}").get("error", "?")
            except ValueError:
                pass
            refused[f"{tag}:{e.code}:{code}"] = refused.get(f"{tag}:{e.code}:{code}", 0) + 1
        except Exception as e:  # noqa: BLE001
            errors.append(f"{tag}: {e!r}")

    while time.monotonic() - t_start < duration:
        now = time.monotonic()
        if now >= next_send:
            post_text({"station": stations[i % 4], "text": f"endurance {i} שלום", "request_id": f"end-{i}"},
                      sent, "text")
            i += 1
            next_send += a.send_every
        if next_urgent is not None and now >= next_urgent:
            post_text({"station": "4X1ABC", "text": f"דחוף {len(urgent_sent)} urgent", "priority": "urgent"},
                      urgent_sent, "urgent")
            next_urgent += prof["urgent_every"]
        if next_voice is not None and now >= next_voice:
            try:
                voice_ids.append(post_voice(port, stations[len(voice_ids) % 4], wav)["id"])
            except urllib.error.HTTPError as e:
                refused[f"voice:{e.code}"] = refused.get(f"voice:{e.code}", 0) + 1
            except Exception as e:  # noqa: BLE001
                errors.append(f"voice: {e!r}")
            next_voice += prof["voice_every"]
        if next_ooo is not None and now >= next_ooo:
            try:
                t_inj = time.time()
                http(port, "POST", "/api/v1/sim", {"action": "out_of_order", "station": "4X5DEF"})
                ooo_checks["injected"] += 1
                cur = {s["station_id"]: s for s in http(port, "GET", "/api/v1/positions")["stations"]}
                pos = (cur.get("4X5DEF") or {}).get("position") or {}
                # Compare with what the gateway really stored, not with the age of the current fix: the simulated
                # receiver drops frames while it transmits (half duplex), so an injection can go unheard.
                track = http(port, "GET", f"/api/v1/tracks/4X5DEF?since={t_inj - 120:.3f}")
                heard = [p for p in track if p["rx_time"] >= t_inj - 0.5]
                newest = max((p["time"] for p in track), default=None)
                if not heard:
                    ooo_checks["not_received"] += 1
                elif pos.get("out_of_order") or (newest is not None and pos.get("time", 0) < newest - 0.01):
                    ooo_checks["older_fix_shown_current"] += 1
                else:
                    ooo_checks["newer_fix_stayed_current"] += 1
            except Exception as e:  # noqa: BLE001
                errors.append(f"ooo: {e!r}")
            next_ooo += prof["ooo_every"]
        for o in pending_outages:
            if o[3] == "pending" and now >= o[0]:
                try:
                    http(port, "POST", "/api/v1/sim", {"action": o[2], "value": 0})
                    o[3] = "down"
                    outages.append({"what": o[2], "down_at_s": round(now - t_start, 1)})
                except Exception as e:  # noqa: BLE001
                    errors.append(f"outage {o[2]}: {e!r}")
            elif o[3] == "down" and now >= o[1]:
                try:
                    http(port, "POST", "/api/v1/sim", {"action": o[2], "value": 1})
                    o[3] = "up"
                    for rec in reversed(outages):
                        if rec["what"] == o[2] and "up_at_s" not in rec:
                            rec["up_at_s"] = round(now - t_start, 1)
                            break
                except Exception as e:  # noqa: BLE001
                    errors.append(f"outage end {o[2]}: {e!r}")
        if now >= next_sample:
            s = proc_sample(gw.p.pid)
            if s:
                samples.append({"t_s": round(now - t_start, 1), "rss_mb": round(s[0], 1), "cpu_s": round(s[1], 2),
                                "db_mb": round(db_mb(data), 3)})
            try:
                st = http(port, "GET", "/api/v1/status")
                q, tx = st["queue"].get("detail", {}), st["radio"]["tx"]
                queue_samples.append({"t_s": round(now - t_start, 1), "depth": q.get("depth"),
                                      "oldest_wait_s": q.get("oldest_wait_s"), "held": q.get("held"),
                                      "waiting": q.get("waiting"), "voice": st["queue"].get("voice"),
                                      "tx_last_hour": tx.get("tx_last_hour"),
                                      "airtime_last_hour_s": tx.get("airtime_last_hour_s"),
                                      "internet": st.get("internet"), "radio": st["radio"]["state"]})
            except Exception as e:  # noqa: BLE001
                errors.append(f"status sample: {e!r}")
            next_sample += 10
        if not crash_done and now - t_start >= duration / 2:
            crash_done = True
            # queue a few messages that cannot all have gone out yet, then kill -9
            queued = []
            for k in range(5):
                try:
                    queued.append(http(port, "POST", "/api/v1/messages",
                                       {"station": "4X1QRP", "text": f"before crash {k}"})["id"])
                except urllib.error.HTTPError as e:
                    try:
                        code = json.loads(e.read() or b"{}").get("error", "?")
                    except ValueError:
                        code = "?"
                    if (e.code, code) == (429, "queue_full"):      # the queue is at its limit: what waits there is watched
                        refused["pre-crash:429:queue_full"] = refused.get("pre-crash:429:queue_full", 0) + 1
                    else:
                        errors.append(f"pre-crash send: {e.code} {code}")
                except Exception as e:  # noqa: BLE001
                    errors.append(f"pre-crash send: {e!r}")
            try:
                waiting = http(port, "GET", "/api/v1/messages?direction=out&state=QUEUED&limit=500")
                queued += [m["id"] for m in waiting if m["id"] not in queued]
            except Exception as e:  # noqa: BLE001
                errors.append(f"pre-crash list: {e!r}")
            if not queued:
                errors.append("pre-crash: nothing was queued, so nothing shows that nothing is sent by itself")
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
    urgent_states = dict(con.execute("SELECT state, COUNT(*) FROM messages WHERE direction='out' AND priority=0 "
                                     "GROUP BY state").fetchall())
    voice_states = dict(con.execute("SELECT state, COUNT(*) FROM voice WHERE direction='out' GROUP BY state")
                        .fetchall())
    tx_rows = con.execute("SELECT at, airtime_s FROM tx_log ORDER BY at").fetchall()
    tg_states = dict(con.execute("SELECT state, COUNT(*) FROM tg_outbox GROUP BY state").fetchall())
    received = con.execute("SELECT COUNT(*) FROM messages WHERE direction='in'").fetchone()[0]
    positions = con.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
    con.close()

    to_tx = [ws.state_times[m]["TRANSMITTED"] - t for m, t in sent.items()
             if "TRANSMITTED" in ws.state_times.get(m, {})]
    to_ack = [ws.state_times[m]["ACKNOWLEDGED"] - t for m, t in sent.items()
              if "ACKNOWLEDGED" in ws.state_times.get(m, {})]
    rss = [s["rss_mb"] for s in samples]
    to_tx_urgent = [ws.state_times[m]["TRANSMITTED"] - t for m, t in urgent_sent.items()
                    if "TRANSMITTED" in ws.state_times.get(m, {})]
    # the budgets, checked afterwards from the stored transmissions: the most in any 60-minute window
    max_n, max_air, j, air = 0, 0.0, 0, 0.0
    for k, (at, a_s) in enumerate(tx_rows):
        air += a_s
        while tx_rows[j][0] <= at - 3600:
            air -= tx_rows[j][1]
            j += 1
        max_n, max_air = max(max_n, k - j + 1), max(max_air, air)
    depths = [q["depth"] for q in queue_samples if q.get("depth") is not None]
    waits = [q["oldest_wait_s"] for q in queue_samples if q.get("oldest_wait_s") is not None]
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
               "seq_jumps": ws.jumps[:50],
               "latency_ms": {"median": round(statistics.median(ws.latencies), 2) if ws.latencies else None,
                              "p95": round(pct(ws.latencies, 0.95), 2) if ws.latencies else None,
                              "p99": round(pct(ws.latencies, 0.99), 2) if ws.latencies else None,
                              "max": round(max(ws.latencies), 2) if ws.latencies else None}},
        "rss_mb": {"first": rss[0] if rss else None, "max": max(rss) if rss else None,
                   "last": rss[-1] if rss else None},
        "cpu_percent_of_one_core_after_restart": round(100 * (end_cpu[1] - cpu0[1]) / wall, 1)
        if end_cpu and cpu0 and wall > 0 else None,
        "db_mb": {"first": samples[0]["db_mb"] if samples else None, "last": samples[-1]["db_mb"] if samples else None},
        "profile": a.profile,
        "profile_params": {k: v for k, v in prof.items()},
        "urgent": {"sent": len(urgent_sent), "states_at_end": urgent_states,
                   "post_to_transmitted_s": {"n": len(to_tx_urgent),
                                             "median": round(statistics.median(to_tx_urgent), 3)
                                             if to_tx_urgent else None,
                                             "max": round(max(to_tx_urgent), 3) if to_tx_urgent else None}},
        "voice": {"posted": len(voice_ids), "states_at_end": voice_states},
        "refused": refused,
        "out_of_order_positions": ooo_checks,
        "outages": outages,
        "telegram_outbox_states_at_end": tg_states,
        "tx_budget_check": {"transmissions": len(tx_rows), "max_in_any_hour": max_n,
                            "max_airtime_s_in_any_hour": round(max_air, 1)},
        "queue": {"max_depth": max(depths) if depths else None, "last_depth": depths[-1] if depths else None,
                  "max_oldest_wait_s": max(waits) if waits else None},
        "queue_samples": queue_samples,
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
