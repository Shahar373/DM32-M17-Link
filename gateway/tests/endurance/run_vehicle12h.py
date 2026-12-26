# SPDX-License-Identifier: MIT
"""12-hour simulated vehicle endurance run with G16 autonomous sessions (SIMULATION; HOST measurement).

    python gateway/tests/endurance/run_vehicle12h.py --hours 12 --out vehicle12h.json

The gateway runs as ``m17link_vgw sim --autonomy`` (the simulator applies the physical TX rules, [autonomy] on) in
real time. Nothing here touches a radio, RF or the real Telegram.

Traffic all run long:

- the simulated stations' own traffic (texts and positions);
- one text every 2 min, round robin over 4 stations;
- an urgent text every 30 min;
- a 20 s voice message every 20 min;
- an out-of-order position every 10 min.

The timeline is given as fractions of the run, and durations scale with ``--hours``. A short run (``--hours 0.3``)
checks the script. The fault windows that must cross a threshold, such as ``radio_down_s``, keep their real
minimum. Every phase records what was expected and what was observed:

| when | what | expected |
|---|---|---|
| 0 | text before any session | waits ``not_armed``; nothing transmitted |
| 0+ | session S1 (2.5 h) | traffic flows without arming |
| 10 % | Internet down 5 min | radio side unaffected; Telegram outbox retries later |
| 15 % | radio link down 60 s | under ``radio_down_s``: S1 survives |
| 21 % | S1 reaches its end | end reason ``expired``; queue held |
| 22 % | S2 (6 h) | |
| 26-28 % | channel report ``unknown`` | no transmission in the window (G1); traffic waits |
| 30 % | SIGKILL with messages queued | restart: S2 closed as ``restart``, never resumed; nothing sent automatically |
| 31 % | release held, S3 (4 h) | |
| 35-40 % | congestion: a text every 5 s | queue bounded, budgets hold, urgent still out |
| 45 % | Internet down 15 min | |
| 50 % | 3 injected TX failures | S3 ends ``tx_failures`` |
| 52 % | S4 (4 h) | |
| 55 % | radio link down ≥ 150 s | S4 ends ``radio_down`` |
| 58 % | S5 (6 h) | |
| 65 % | SIGTERM (clean stop) | S5 closed as ``gateway_stopping`` |
| 66 % | S6 (4 h) | |
| 75 % | inhibit by a viewer-level stop | S6 ends ``inhibited``; admin clears it |
| 77 % | S7 (2 h) | |
| 80 % | Internet down 2 min | |
| 85 % | admin stop | S7 ends ``stopped`` |
| 86 % | S8 (4 h) | |
| 90 % | SIGKILL | S8 closed as ``restart`` |
| 91 % | S9 (until the end) | closed as ``gateway_stopping`` at the end |

Invariants checked on the stored records afterwards:

- no transmission outside a session (the simulator gate enforces arming, and nobody arms);
- no more than 120 transmissions and 360 s on air in any 60 minutes;
- no session over its airtime limit;
- every session ended with the expected reason.

The script never invents a value. A check that could not be made is reported as ``not_checked``.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_endurance import Gateway, WsClient, db_mb, free_port, http, pct, post_voice, proc_sample, tone_wav  # noqa: E402

STATIONS = ["4X1ABC", "4X5DEF", "4Z4XYZ", "4X1QRP"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=12.0)
    ap.add_argument("--out", default="")
    ap.add_argument("--progress", default="", help="a JSON file rewritten every minute with the run's state")
    a = ap.parse_args()
    R = Run(a.hours, a.out, a.progress)
    try:
        return R.run()
    finally:
        R.gw.kill9()


def judge_heartbeats(rows: list[dict], sessions: list[dict], chats: list[int], interval_s: float,
                     margin_s: float = 5.0) -> dict:
    """``rows``: the Telegram outbox (chat_id, body, created_at). Only real heartbeats count. Each chat must have at
    least one in every session that lived longer than the interval, and none outside a session. ``margin_s`` covers
    the check's own tick and the time a killed gateway was down (its session is closed only at the restart)."""
    from m17link_vgw.core.autonomy import HEARTBEAT_PREFIX     # what is really sent, not a copy of its wording
    beats = [r for r in rows if r["body"].startswith(f"🛰 {HEARTBEAT_PREFIX}")]
    spans = [(s["id"][:8], s["started_at"], s["ended_at"] or 1e12) for s in sessions]
    long_ones = [s for s in spans if s[2] - s[1] > interval_s + margin_s]
    missing = [f"session {sid} chat {c}" for sid, a, b in long_ones for c in chats
               if not any(r["chat_id"] == c and a <= r["created_at"] <= b + 1.0 for r in beats)]
    outside = sum(1 for r in beats if not any(a <= r["created_at"] <= b + 1.0 for _, a, b in spans))
    return {"interval_s": interval_s, "heartbeats": len(beats), "long_sessions": len(long_ones),
            "missing": missing, "outside_a_session": outside,
            "ok": False if missing or outside else (True if long_ones else None)}


class Run:
    def __init__(self, hours: float, out: str, progress: str):
        self.hours, self.out, self.progress = hours, out, progress
        self.f = hours / 12.0                          # the timeline's scale
        self.duration = hours * 3600.0
        self.work = tempfile.mkdtemp(prefix="vgw-vehicle12h-")
        self.data = os.path.join(self.work, "data")
        self.port = free_port()
        self.report_every_min = max(1.0, hours)        # the service's 60 min would outlive every session of the timeline
        self.gw = Gateway(self.data, self.port, 1.0, os.path.join(self.work, "gateway.log"),
                          extra=("--autonomy", "--autonomy-report-min", str(self.report_every_min)))
        self.checks: list[dict] = []
        self.phases: list[dict] = []
        self.errors: list[str] = []
        self.refused: dict[str, int] = {}
        self.sent: dict[str, float] = {}
        self.urgent: dict[str, float] = {}
        self.voice_ids: list[str] = []
        self.samples: list[dict] = []
        self.queue_samples: list[dict] = []
        self.restarts: list[dict] = []
        self.expected_end: dict[str, str] = {}         # session id -> expected end reason
        self.session_id: str | None = None
        self.planned_sessions = 0
        self.callsign = ""
        self.i = 0

    # ---- helpers ------------------------------------------------------------------------------------------------
    def T(self, frac: float) -> float:
        return self.t0 + frac * self.duration

    def scaled(self, seconds: float, minimum: float = 1.0) -> float:
        return max(minimum, seconds * self.f)

    def check(self, name: str, ok: bool | None, observed, expected) -> None:
        self.checks.append({"check": name, "result": "pass" if ok else ("not_checked" if ok is None else "FAIL"),
                            "observed": observed, "expected": expected, "t_s": round(time.monotonic() - self.t0, 1)})

    def phase(self, what: str, **kw) -> None:
        self.phases.append({"t_s": round(time.monotonic() - self.t0, 1), "what": what, **kw})

    def api(self, method: str, path: str, body=None, timeout: float = 15.0):
        return http(self.port, method, "/api/v1" + path, body, timeout=timeout)

    def sim(self, action: str, **kw):
        return self.api("POST", "/sim", {"action": action, **kw})

    def start_session(self, hours: float, expect: str) -> str | None:
        self.planned_sessions += 1
        # activation needs a connected radio (an earlier outage may still be ending): wait up to 120 s for it
        end = time.monotonic() + 120.0
        while time.monotonic() < end:
            try:
                if self.api("GET", "/status")["radio"]["state"] in ("connected", "rx", "tx"):
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(1.0)
        try:
            a = self.api("GET", "/autonomy")
            st = self.api("POST", "/autonomy/start", {"hours": round(hours, 4), "terms_digest": a["terms"]["digest"],
                                                      "confirm": self.callsign})
            sid = st["session"]["id"]
            self.session_id = sid
            self.expected_end[sid] = expect
            self.phase("session start", id=sid[:8], hours=round(hours, 3), expect=expect)
            return sid
        except urllib.error.HTTPError as e:
            self.errors.append(f"session start: {e.code} {e.read()[:200]!r}")
        except Exception as e:  # noqa: BLE001
            self.errors.append(f"session start: {e!r}")
        return None

    def autonomy(self) -> dict:
        try:
            return self.api("GET", "/autonomy")
        except Exception as e:  # noqa: BLE001
            self.errors.append(f"autonomy: {e!r}")
            return {}

    def wait_end(self, reason: str, timeout: float = 30.0) -> None:
        t = time.monotonic()
        last = None
        while time.monotonic() - t < timeout:
            a = self.autonomy()
            last = (a.get("last") or {}).get("end_reason")
            if not a.get("active") and last == reason:
                break
            self.tick()
            time.sleep(0.5)
        self.check(f"session ends: {reason}", last == reason, last, reason)
        self.session_id = None

    def post_text(self, body: dict, book: dict, tag: str) -> str | None:
        try:
            m = self.api("POST", "/messages", body)
            book[m["id"]] = time.time()
            return m["id"]
        except urllib.error.HTTPError as e:
            code = "?"
            try:
                code = json.loads(e.read() or b"{}").get("error", "?")
            except ValueError:
                pass
            self.refused[f"{tag}:{e.code}:{code}"] = self.refused.get(f"{tag}:{e.code}:{code}", 0) + 1
        except Exception as e:  # noqa: BLE001
            self.errors.append(f"{tag}: {e!r}")
        return None

    def restart(self, how: str, expect_reason: str) -> None:
        sid = self.session_id
        queued = [q for q in (self.post_text({"station": "4X1QRP", "text": f"before {how} {k}"}, {}, "pre") for k in
                              range(5)) if q]
        if how == "SIGKILL":
            self.gw.kill9()
            rc = None
        else:
            rc = self.gw.stop()
        t = time.monotonic()
        up = self.gw.start()
        self.callsign = self.api("GET", "/status")["gateway"]["callsign"]
        msgs = {q: self.api("GET", f"/messages/{q}") for q in queued}
        time.sleep(3)
        after = {q: self.api("GET", f"/messages/{q}")["state"] for q in queued}
        auto = sum(1 for q in queued if after[q] in ("TRANSMITTING", "TRANSMITTED", "ACKNOWLEDGED")
                   and msgs[q]["state"] not in ("TRANSMITTED", "ACKNOWLEDGED"))
        a = self.autonomy()
        row = self._session_row(sid) if sid else None
        self.restarts.append({"how": how, "t_s": round(t - self.t0, 1), "exit_code": rc,
                              "restart_to_healthy_s": round(up, 2), "queued_before": len(queued),
                              "sent_automatically_after_restart": auto, "session_active_after": a.get("active"),
                              "session_end_reason": row["end_reason"] if row else None})
        self.check(f"{how}: nothing sent automatically", auto == 0, auto, 0)
        self.check(f"{how}: no session after restart", a.get("active") is False, a.get("active"), False)
        if sid:
            self.check(f"{how}: session closed as {expect_reason}", bool(row) and row["end_reason"] == expect_reason,
                       row["end_reason"] if row else None, expect_reason)
        self.session_id = None
        self.ws_reconnects_before = self.ws.reconnects
        try:
            self.api("POST", "/messages/release", {})
            self.api("POST", "/voice/release", {})
        except Exception:  # noqa: BLE001
            pass
        self.phase(f"restart {how}", healthy_s=round(up, 2))

    def _session_row(self, sid: str) -> dict | None:
        try:
            con = sqlite3.connect(os.path.join(self.data, "gateway.sqlite3"), timeout=10)
            con.row_factory = sqlite3.Row
            r = con.execute("SELECT * FROM autonomy_sessions WHERE id=?", (sid,)).fetchone()
            con.close()
            return dict(r) if r else None
        except sqlite3.Error as e:
            self.errors.append(f"session row: {e!r}")
            return None

    # ---- the steady traffic and sampling ---------------------------------------------------------------------------
    def tick(self) -> None:
        now = time.monotonic()
        if now >= self.next_send:
            self.post_text({"station": STATIONS[self.i % 4], "text": f"vehicle {self.i} שלום",
                            "request_id": f"v12-{self.i}"}, self.sent, "text")
            self.i += 1
            self.next_send += self.send_every
        if now >= self.next_urgent:
            self.post_text({"station": "4X1ABC", "text": f"דחוף {len(self.urgent)} urgent", "priority": "urgent"},
                           self.urgent, "urgent")
            self.next_urgent += 1800.0
        if now >= self.next_voice:
            try:
                self.voice_ids.append(post_voice(self.port, STATIONS[len(self.voice_ids) % 4], self.wav)["id"])
            except urllib.error.HTTPError as e:
                self.refused[f"voice:{e.code}"] = self.refused.get(f"voice:{e.code}", 0) + 1
            except Exception as e:  # noqa: BLE001
                self.errors.append(f"voice: {e!r}")
            self.next_voice += 1200.0
        if now >= self.next_ooo:
            try:
                self.sim("out_of_order", station="4X5DEF")
            except Exception as e:  # noqa: BLE001
                self.errors.append(f"ooo: {e!r}")
            self.next_ooo += 600.0
        if now >= self.next_sample:
            self.next_sample += 10.0
            s = proc_sample(self.gw.p.pid) if self.gw.p else None
            if s:
                self.samples.append({"t_s": round(now - self.t0, 1), "rss_mb": round(s[0], 1),
                                     "cpu_s": round(s[1], 2), "db_mb": round(db_mb(self.data), 3)})
            try:
                st = self.api("GET", "/status")
                q, tx = st["queue"].get("detail", {}), st["radio"]["tx"]
                self.queue_samples.append({"t_s": round(now - self.t0, 1), "depth": q.get("depth"),
                                           "oldest_wait_s": q.get("oldest_wait_s"), "held": st["queue"].get("held"),
                                           "waiting": q.get("waiting"), "voice": st["queue"].get("voice"),
                                           "tx_last_hour": tx.get("tx_last_hour"),
                                           "airtime_last_hour_s": tx.get("airtime_last_hour_s"),
                                           "autonomous": tx.get("autonomous"), "internet": st.get("internet"),
                                           "radio": st["radio"]["state"]})
            except Exception as e:  # noqa: BLE001
                self.errors.append(f"status sample: {e!r}")
        if self.progress and now >= self.next_progress:
            self.next_progress = now + 60.0
            try:
                with open(self.progress + ".tmp", "w") as f:
                    json.dump({"t_s": round(now - self.t0), "of_s": round(self.duration), "phases": self.phases[-5:],
                               "checks_failed": [c for c in self.checks if c["result"] == "FAIL"],
                               "errors": len(self.errors), "sent": len(self.sent),
                               "rss_mb": self.samples[-1]["rss_mb"] if self.samples else None}, f)
                os.replace(self.progress + ".tmp", self.progress)
            except OSError:
                pass

    def wait_until(self, t: float) -> None:
        while time.monotonic() < t:
            self.tick()
            time.sleep(0.2)

    # ---- the run ----------------------------------------------------------------------------------------------------
    def run(self) -> int:
        report: dict = {"label": "SIMULATION (HOST measurement)", "machine": {
            "platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(),
            "cpus": os.cpu_count()}, "hours": self.hours, "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        report["startup_s"] = round(self.gw.start(), 2)
        self.callsign = self.api("GET", "/status")["gateway"]["callsign"]
        self.ws = WsClient(self.port)
        self.ws.start()
        self.wav = tone_wav(20.0)
        self.t0 = time.monotonic()
        self.send_every = 120.0
        self.next_send = self.next_sample = self.next_progress = self.t0
        self.next_urgent = self.t0 + 900.0
        self.next_voice = self.t0 + 400.0
        self.next_ooo = self.t0 + 150.0

        # 0: nothing goes out without a session
        m = self.post_text({"station": "4X1ABC", "text": "before any session"}, self.sent, "text")
        self.wait_until(self.t0 + 8)
        st = self.api("GET", f"/messages/{m}") if m else {}
        self.check("no session: text waits not_armed", st.get("state") == "QUEUED" and "not_armed" in
                   (st.get("error") or ""), f"{st.get('state')} / {st.get('error')}", "QUEUED / waiting: not_armed")
        self.start_session(2.5 * self.f, "expired")
        self.wait_until(self.t0 + 60)
        st = self.api("GET", f"/messages/{m}") if m else {}
        self.check("session: the waiting text goes out", st.get("state") in ("TRANSMITTED", "ACKNOWLEDGED"),
                   st.get("state"), "TRANSMITTED or ACKNOWLEDGED")

        def outage(what: str, start: float, secs: float) -> None:
            self.wait_until(self.T(start))
            self.sim(what, value=0)
            self.phase(f"{what} down", seconds=round(secs))
            self.wait_until(time.monotonic() + secs)
            self.sim(what, value=1)
            self.phase(f"{what} up")

        outage("internet", 0.10, self.scaled(300, 30))
        outage("link", 0.15, min(60.0, self.scaled(60, 20)))
        a = self.autonomy()
        self.check("short radio outage (< radio_down_s): session survives", a.get("active") is True,
                   a.get("active"), True)
        self.wait_until(self.T(2.5 / 12) + 2)
        self.wait_end("expired", timeout=max(30.0, self.scaled(60)))
        self.start_session(6 * self.f, "restart")

        # G1: an unknown channel stops every transmission
        self.wait_until(self.T(0.26))
        con_n0 = self._tx_count()
        self.sim("channel", text="unknown")
        self.phase("channel unknown")
        t_fault = time.time()
        self.wait_until(self.T(0.28))
        t_clear = time.time()
        self.sim("channel", text="")
        self.phase("channel normal")
        n_in = self._tx_count(since=t_fault + 2, until=t_clear)
        self.check("channel unknown: no transmission (G1)", n_in == 0, n_in, 0)
        self.check("channel unknown: the session survives (a hold, not an end condition)",
                   self.autonomy().get("active") is True, self.autonomy().get("active"), True)
        _ = con_n0

        self.wait_until(self.T(0.30))
        self.restart("SIGKILL", "restart")
        self.wait_until(self.T(0.31))
        self.start_session(4 * self.f, "tx_failures")

        # congestion
        self.wait_until(self.T(0.35))
        self.send_every = 5.0
        self.next_send = time.monotonic()
        self.phase("congestion on", send_every_s=5)
        self.wait_until(self.T(0.40))
        self.send_every = 120.0
        self.phase("congestion off")

        outage("internet", 0.45, self.scaled(900, 30))
        self.wait_until(self.T(0.50))
        self.sim("tx_fail", value=3)
        self.phase("3 TX failures injected")
        # a transmission must be attempted for the failures to count: give the queue something to send
        self.post_text({"station": "4X5DEF", "text": "after the failures"}, self.sent, "text")
        self.wait_end("tx_failures", timeout=max(300.0, self.scaled(600)))
        self.wait_until(self.T(0.52))
        self.start_session(4 * self.f, "radio_down")
        self.wait_until(self.T(0.55))
        self.sim("link", value=0)
        self.phase("link down (long)")
        self.wait_end("radio_down", timeout=200.0)
        self.wait_until(time.monotonic() + 10)
        self.sim("link", value=1)
        self.phase("link up")

        self.wait_until(self.T(0.58))
        self.start_session(6 * self.f, "gateway_stopping")
        self.wait_until(self.T(0.65))
        self.restart("SIGTERM", "gateway_stopping")
        self.wait_until(self.T(0.66))
        self.start_session(4 * self.f, "inhibited")
        self.wait_until(self.T(0.75))
        self.api("POST", "/radio/inhibit?on=true")
        self.phase("inhibit on")
        self.wait_end("inhibited")
        self.wait_until(time.monotonic() + 30)
        self.api("POST", "/radio/inhibit?on=false")
        self.phase("inhibit off (admin)")
        a = self.autonomy()
        self.check("after the inhibit is cleared: still no session", a.get("active") is False, a.get("active"), False)
        try:
            self.api("POST", "/messages/release", {})
            self.api("POST", "/voice/release", {})
        except Exception:  # noqa: BLE001
            pass
        self.wait_until(self.T(0.77))
        self.start_session(2 * self.f, "stopped")
        outage("internet", 0.80, self.scaled(120, 20))
        self.wait_until(self.T(0.85))
        self.api("POST", "/autonomy/stop")
        self.wait_end("stopped")
        self.wait_until(self.T(0.86))
        self.start_session(4 * self.f, "restart")
        self.wait_until(self.T(0.90))
        self.restart("SIGKILL", "restart")
        self.wait_until(self.T(0.91))
        self.start_session(min(self.hours * 0.09 + 0.05, 12.0), "gateway_stopping")
        self.wait_until(self.t0 + self.duration)

        # the end
        end_cpu = proc_sample(self.gw.p.pid)
        last_sid = self.session_id
        rc = self.gw.stop()
        self.ws.stop_flag = True
        self.ws.join(5)
        if last_sid:
            row = self._session_row(last_sid)
            self.check("final stop: session closed as gateway_stopping",
                       bool(row) and row["end_reason"] == "gateway_stopping", row and row["end_reason"],
                       "gateway_stopping")
        report.update(self.finish(rc, end_cpu))
        text = json.dumps(report, indent=1, ensure_ascii=False)
        print(text)
        if self.out:
            with open(self.out, "w", encoding="utf-8") as f:
                f.write(text)
        return 0 if not any(c["result"] == "FAIL" for c in self.checks) else 1

    def _tx_count(self, since: float = 0.0, until: float | None = None) -> int:
        try:
            con = sqlite3.connect(os.path.join(self.data, "gateway.sqlite3"), timeout=10)
            n = con.execute("SELECT COUNT(*) FROM tx_log WHERE at >= ? AND at <= ?",
                            (since, until if until is not None else 1e12)).fetchone()[0]
            con.close()
            return n
        except sqlite3.Error as e:
            self.errors.append(f"tx count: {e!r}")
            return -1

    def finish(self, rc, end_cpu) -> dict:
        con = sqlite3.connect(os.path.join(self.data, "gateway.sqlite3"))
        con.row_factory = sqlite3.Row
        sessions = [dict(r) for r in con.execute("SELECT id, started_at, planned_end_at, ended_at, end_reason, "
                                                  "ended_by, tx, tx_failed, airtime_s, voice, held FROM "
                                                  "autonomy_sessions ORDER BY started_at")]
        tx = [dict(r) for r in con.execute("SELECT at, airtime_s, kind, ok FROM tx_log ORDER BY at")]
        states = {r[0]: r[1] for r in con.execute("SELECT state, COUNT(*) FROM messages WHERE direction='out' "
                                                  "GROUP BY state")}
        urgent_states = {r[0]: r[1] for r in con.execute("SELECT state, COUNT(*) FROM messages WHERE "
                                                         "direction='out' AND priority=0 GROUP BY state")}
        voice_states = {r[0]: r[1] for r in con.execute("SELECT state, COUNT(*) FROM voice WHERE direction='out' "
                                                        "GROUP BY state")}
        tg_states = {r[0]: r[1] for r in con.execute("SELECT state, COUNT(*) FROM tg_outbox GROUP BY state")}
        outbox = [dict(r) for r in con.execute("SELECT chat_id, body, created_at FROM tg_outbox")]
        received = con.execute("SELECT COUNT(*) FROM messages WHERE direction='in'").fetchone()[0]
        positions = con.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
        con.close()

        # invariant 1: no transmission outside a session (tolerance: a burst that keyed before the end may
        # finish after it, so the end is extended by the longest airtime + 2 s)
        slack = max((t["airtime_s"] for t in tx), default=0.0) + 2.0
        spans = [(s["started_at"], (s["ended_at"] or 1e12) + slack) for s in sessions]
        outside = [t for t in tx if not any(a <= t["at"] <= b for a, b in spans)]
        self.check("no transmission outside an autonomous session", not outside, len(outside), 0)
        # invariant 2: budgets
        max_n, max_air, j, air = 0, 0.0, 0, 0.0
        for k, t in enumerate(tx):
            air += t["airtime_s"]
            while tx[j]["at"] <= t["at"] - 3600:
                air -= tx[j]["airtime_s"]
                j += 1
            max_n, max_air = max(max_n, k - j + 1), max(max_air, air)
        self.check("budget: at most 120 transmissions in any hour", max_n <= 120, max_n, "<= 120")
        self.check("budget: at most 360 s on air in any hour", max_air <= 360.0 + 1e-6, round(max_air, 1), "<= 360")
        # invariant 3: session airtime
        over = [s["id"][:8] for s in sessions if s["airtime_s"] > 1800.0 + 30.0]
        self.check("no session over its 1800 s airtime limit", not over, over, [])
        # invariant 4: end reasons
        wrong = {s["id"][:8]: (s["end_reason"], self.expected_end.get(s["id"])) for s in sessions
                 if self.expected_end.get(s["id"]) and s["end_reason"] != self.expected_end[s["id"]]}
        self.check("every session ended for the expected reason", not wrong, wrong, {})
        self.check("every planned session started", len(self.expected_end) == self.planned_sessions,
                   len(self.expected_end), self.planned_sessions)
        from m17link_vgw.cli import demo_config_path
        from m17link_vgw.config import load
        t = load(demo_config_path()).telegram                  # the simulator's own chats: admins and routed
        chats = list(dict.fromkeys([*t.admin_users, *(r.chat_id for r in t.routes)]))
        hb = judge_heartbeats(outbox, sessions, chats, self.report_every_min * 60.0)
        self.check("heartbeats reached the Telegram admins (mock)", hb.pop("ok"), hb,
                   "one per chat in each session longer than the interval; none outside a session")

        rss = [s["rss_mb"] for s in self.samples]
        depths = [q["depth"] for q in self.queue_samples if q.get("depth") is not None]
        waits = [q["oldest_wait_s"] for q in self.queue_samples if q.get("oldest_wait_s") is not None]
        lat = self.ws.latencies
        to_tx = [self.ws.state_times[m]["TRANSMITTED"] - t for m, t in self.sent.items()
                 if "TRANSMITTED" in self.ws.state_times.get(m, {})]
        to_tx_u = [self.ws.state_times[m]["TRANSMITTED"] - t for m, t in self.urgent.items()
                   if "TRANSMITTED" in self.ws.state_times.get(m, {})]
        first_h = [s["rss_mb"] for s in self.samples if s["t_s"] <= 3600]
        last_h = [s["rss_mb"] for s in self.samples if s["t_s"] >= self.duration - 3600]
        return {
            "duration_s": round(time.monotonic() - self.t0, 1),
            "work_dir": self.work,
            "checks": self.checks,
            "checks_summary": {r: sum(1 for c in self.checks if c["result"] == r) for r in ("pass", "FAIL",
                                                                                             "not_checked")},
            "phases": self.phases,
            "sessions": sessions,
            "restarts": self.restarts,
            "messages_posted": len(self.sent), "urgent_posted": len(self.urgent), "voice_posted": len(self.voice_ids),
            "outgoing_states_at_end": states, "urgent_states_at_end": urgent_states,
            "voice_states_at_end": voice_states, "telegram_outbox_states_at_end": tg_states,
            "incoming_messages_stored": received, "positions_stored": positions,
            "transmissions": len(tx), "transmissions_failed": sum(1 for t in tx if not t["ok"]),
            "tx_budget": {"max_in_any_hour": max_n, "max_airtime_s_in_any_hour": round(max_air, 1)},
            "post_to_transmitted_s": {"n": len(to_tx), "median": round(statistics.median(to_tx), 2) if to_tx else None,
                                      "p95": round(pct(to_tx, 0.95), 2) if to_tx else None},
            "urgent_post_to_transmitted_s": {"n": len(to_tx_u),
                                             "median": round(statistics.median(to_tx_u), 2) if to_tx_u else None,
                                             "max": round(max(to_tx_u), 2) if to_tx_u else None},
            "queue": {"max_depth": max(depths) if depths else None, "last_depth": depths[-1] if depths else None,
                      "max_oldest_wait_s": max(waits) if waits else None},
            "rss_mb": {"first": rss[0] if rss else None, "max": max(rss) if rss else None,
                       "last": rss[-1] if rss else None,
                       "median_first_hour": statistics.median(first_h) if first_h else None,
                       "median_last_hour": statistics.median(last_h) if last_h else None},
            "db_mb": {"first": self.samples[0]["db_mb"] if self.samples else None,
                      "last": self.samples[-1]["db_mb"] if self.samples else None},
            "ws": {"events": self.ws.events, "reconnects": self.ws.reconnects, "seq_gaps": self.ws.gaps,
                   "latency_ms": {"median": round(statistics.median(lat), 2) if lat else None,
                                  "p95": round(pct(lat, 0.95), 2) if lat else None,
                                  "max": round(max(lat), 2) if lat else None}},
            "refused": self.refused,
            "errors": self.errors[:50], "error_count": len(self.errors),
            "clean_exit_code": rc,
            "queue_samples": self.queue_samples, "samples": self.samples,
        }


if __name__ == "__main__":
    sys.exit(main())
