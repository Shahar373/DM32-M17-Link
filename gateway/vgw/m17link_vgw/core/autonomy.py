# SPDX-License-Identifier: MIT
"""G16: the authorized autonomous session (docs/architecture/AUTONOMOUS_OPERATION.md).

What it is: an administrator's explicit, bounded permission for the gateway to transmit queued traffic without
re-arming every 10 minutes. It replaces the arming (rules 2-3 of the TX gate) and nothing else: the inhibit, the
budgets, listen before talk (G1), the device's own readiness and the TX watchdog all still apply.

What it is not: unattended transmission through a physical radio. That is **not authorized**. A session is
refused on any physical backend (``physical_autonomy_not_authorized``), and the gate refuses it again
(``txgate.PHYSICAL_AUTONOMY_AUTHORIZED``). Today a session can run only against the simulator with
``simulation.enforce_arming = true``.

Rules, all enforced here and tested in tests/unit/test_autonomy.py:

* off unless ``[autonomy] enabled = true`` and ``radio.tx_enabled = true``;
* explicit activation: an administrator reads the terms (GET), and starts with the terms' digest, a duration of
  at most ``max_session_h`` and the gateway's callsign typed as confirmation. Never from a configuration file, an
  API default, a radio message or a restart;
* a hard end time (monotonic clock), enforced by this manager and by the gate;
* the session ends, TX returns to disarmed, queued traffic is held and the admins are told, at any of: the end
  time; an administrator's stop or disarm; an inhibit (web, Telegram ``/inhibit`` from any allowed user, an M17
  SMS STOP from ``stop_callsigns``); the radio not connected for ``radio_down_s``; a stuck transmission;
  ``max_consecutive_tx_failures`` failed transmissions in a row; a changed radio identity; the device lock lost;
  CPU temperature above ``max_temp_c``; free disk below ``min_free_disk_mb``; a wall-clock jump above
  ``max_clock_jump_s``; an internal error in this manager; a restart (the session is never resumed);
* during a session: at most ``max_airtime_s_per_session`` seconds on air and ``max_voice_per_hour`` voice
  messages, voice only from administrators. Reaching a limit holds traffic; it never drops it;
* a heartbeat to the Telegram admins every ``report_every_min``. A missing heartbeat is itself the alarm.

Labels: everything about this is SIMULATION until the licence holder authorizes physical use.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import uuid

from ..telegram import he as tg_he
from ..radio.txgate import PHYSICAL_AUTONOMY_AUTHORIZED, GateDecision

log = logging.getLogger("m17link_vgw.autonomy")

UP_STATES = ("connected", "rx", "tx")


# how every heartbeat to the admins begins; the endurance harness counts them by it
HEARTBEAT_PREFIX = "סשן אוטונומי: נותרו"


class AutonomyError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class AutonomyManager:
    def __init__(self, gw, *, mono=None, wall=time.time):
        self.gw = gw
        self.cfg = gw.cfg
        self.a = gw.cfg.autonomy
        self.db = gw.db
        self.bus = gw.bus
        self.gate = gw.gate
        self.mono = mono or (lambda: self.gate._clock())       # the gate's clock: one notion of "the end time"
        self.wall = wall
        self.session: dict | None = None
        self._task: asyncio.Task | None = None
        self._consecutive_failures = 0
        self._down_since: float | None = None
        self._skew: float | None = None                         # wall - mono at the last check
        self._next_report: float | None = None
        self._voice_times: list[float] = []
        self.counters = {"started": 0, "refused": 0, "ended": 0, "held_frames": 0, "heartbeats": 0,
                         "radio_stops": 0}
        gw.scheduler.frame_checks.append(self.frame_check)
        gw.scheduler.tx_hooks.append(self._on_tx)
        gw.messages.inbound_hooks.append(self._on_inbound)

    # ---- terms and availability -----------------------------------------------------------------------------------
    def terms(self) -> dict:
        c, a = self.cfg, self.a
        t = {"callsign": c.gateway.callsign, "frequency_hz": c.radio.frequency_hz, "backend": c.radio.backend,
             "physical": self.gw.backend.physical, "simulated": not self.gw.backend.physical,
             "max_session_h": a.max_session_h, "max_tx_per_hour": c.radio.max_tx_per_hour,
             "max_airtime_s_per_hour": c.radio.max_airtime_s_per_hour,
             "max_airtime_s_per_session": a.max_airtime_s_per_session, "max_voice_per_hour": a.max_voice_per_hour,
             "voice_admin_only": a.voice_admin_only, "radio_down_s": a.radio_down_s,
             "max_consecutive_tx_failures": a.max_consecutive_tx_failures, "max_temp_c": a.max_temp_c,
             "stop_callsigns": list(a.stop_callsigns), "stop_words": list(a.stop_words),
             "report_every_min": a.report_every_min, "resume_after_reboot": False,
             "listen_before_talk": "required: unknown channel = no transmission (G1)"}
        t["digest"] = hashlib.sha256(json.dumps(t, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
        return t

    def available(self) -> GateDecision:
        if not self.a.enabled:
            return GateDecision(False, "autonomy_disabled", "[autonomy] enabled is false in the configuration")
        if self.gw.backend.physical and not PHYSICAL_AUTONOMY_AUTHORIZED:
            return GateDecision(False, "physical_autonomy_not_authorized",
                                "unattended transmission through a physical radio is not authorized")
        if not self.gate.needs_arming:
            return GateDecision(False, "not_applicable", "the simulator transmits without arming; set "
                                                         "simulation.enforce_arming = true to run a session")
        if not self.cfg.radio.tx_enabled:
            return GateDecision(False, "tx_disabled", "radio.tx_enabled is false in the configuration")
        if self.gate.inhibited:
            return GateDecision(False, "inhibited", "the TX inhibit is on")
        return GateDecision(True)

    # ---- start / stop -----------------------------------------------------------------------------------------------
    def start(self, *, hours: float, by: str, terms_digest: str, confirm: str, source: str = "web") -> dict:
        def refuse(code, msg, status=409):
            self.counters["refused"] += 1
            self.gw.log("warning", "autonomy", f"session refused for {by} ({source}): {code}")
            raise AutonomyError(code, msg, status)
        if self.session is not None:
            refuse("already_running", "an autonomous session is already running")
        d = self.available()
        if not d.allowed:
            refuse(d.reason, d.detail)
        try:
            hours = float(hours)
        except (TypeError, ValueError):
            refuse("bad_duration", "hours must be a number", 422)
        if not 0 < hours <= self.a.max_session_h:
            refuse("bad_duration", f"the session must last more than 0 and at most {self.a.max_session_h:g} h", 422)
        t = self.terms()
        if terms_digest != t["digest"]:
            refuse("terms_changed", "the terms shown are not the current terms; read them again", 409)
        if (confirm or "").strip().upper() != self.cfg.gateway.callsign.upper():
            refuse("confirmation", "type the gateway's callsign to confirm", 422)
        if not self.gw.backend.state in UP_STATES:
            refuse("radio_not_connected", f"the radio is {self.gw.backend.state}")
        g = self.gate.start_autonomous(hours * 3600.0, by)
        if not g.allowed:
            refuse(g.reason, g.detail)
        now_w, now_m = self.wall(), self.mono()
        ident = self._identity()
        self.session = {"id": uuid.uuid4().hex, "started_at": now_w, "ends_at": now_w + hours * 3600.0,
                        "mono_end": now_m + hours * 3600.0, "by": by, "source": source, "hours": hours,
                        "terms": t, "identity": ident, "tx": 0, "tx_failed": 0, "airtime_s": 0.0, "voice": 0,
                        "held": 0}
        self._consecutive_failures = 0
        self._down_since = None
        self._skew = now_w - now_m
        self._next_report = now_m + self.a.report_every_min * 60.0
        self._voice_times = []
        self.db.insert("autonomy_sessions", {
            "id": self.session["id"], "started_at": now_w, "planned_end_at": self.session["ends_at"], "by": by,
            "source": source, "terms": json.dumps(t, ensure_ascii=False), "identity": json.dumps(ident),
            "simulated": int(not self.gw.backend.physical)})
        self.counters["started"] += 1
        self.gw.log("warning", "autonomy",
                    f"autonomous session started by {by} ({source}) for {hours:g} h"
                    + (" [SIMULATION]" if not self.gw.backend.physical else ""))
        self._notify(f"הסשן האוטונומי התחיל, על ידי {tg_he.ltr(by)}, ל-{hours:g} שעות"
                     + (" [סימולציה]" if not self.gw.backend.physical else "")
                     + f". עצירה: {tg_he.ltr('/inhibit')} או {tg_he.ltr('/autonomy stop')}")
        self._publish("started")
        self.gw.messages.kick()
        return self.status()

    def stop(self, reason: str, by: str = "", detail: str = "", *, disarm: bool = True) -> dict | None:
        """End the session (if any). Always leaves TX disarmed. Safe to call more than once.
        ``disarm=False``: the caller has just disarmed the gate with its own reason, which the radio's stop status keeps."""
        s = self.session
        self.session = None
        if disarm:
            try:
                self.gate.disarm("autonomy_ended" if s else "disarmed")  # arming and session both: back to not transmitting
            except Exception:  # noqa: BLE001
                log.exception("disarm")
        if s is None:
            return None
        held = self._hold_queue()
        now = self.wall()
        try:
            self.db.update("autonomy_sessions", "id", s["id"], {
                "ended_at": now, "end_reason": reason, "ended_by": by, "detail": detail[:500],
                "tx": s["tx"], "tx_failed": s["tx_failed"], "airtime_s": round(s["airtime_s"], 2),
                "voice": s["voice"], "held": s["held"] + held})
        except Exception:  # noqa: BLE001
            log.exception("session record")
        self.counters["ended"] += 1
        txt = (f"Autonomous session ended: {reason}" + (f" ({detail})" if detail else "") + (f" by {by}" if by else "")
               + f". {s['tx']} transmissions, {s['airtime_s']:.0f} s on air. TX is disarmed"
               + (f"; {held} queued item(s) held for an operator" if held else "") + ".")
        self.gw.log("warning", "autonomy", txt, {"reason": reason, "session": s["id"]})
        self._notify(f"הסשן האוטונומי הסתיים: {tg_he.ENDED.get(reason) or tg_he.why(reason)}. {s['tx']} שידורים, "
                     f"{s['airtime_s']:.0f} שניות באוויר. השידור לא דרוך"
                     + (f"; {held} פריטים בתור מוחזקים לאישור" if held else "") + ".")
        self._publish("ended", reason=reason, detail=detail, by=by, held=held)
        return {"reason": reason, "held": held}

    def _hold_queue(self) -> int:
        """Nothing queued is sent at a later arming or session without an operator looking at it."""
        n = 0
        try:
            n += self.db.execute("UPDATE messages SET held=1 WHERE state='QUEUED' AND direction='out' AND held=0"
                                 ).rowcount
            n += self.db.execute("UPDATE voice SET held=1 WHERE state='QUEUED' AND direction='out' AND held=0"
                                 ).rowcount
        except Exception:  # noqa: BLE001
            log.exception("hold queue")
        return n

    # ---- start-up and the check loop -------------------------------------------------------------------------------
    def recover(self) -> int:
        """At start: a session left open by a crash or a power cut is closed. It is never resumed."""
        n = 0
        for r in self.db.all("SELECT id FROM autonomy_sessions WHERE ended_at IS NULL"):
            self.db.update("autonomy_sessions", "id", r["id"], {"ended_at": self.wall(), "end_reason": "restart",
                                                               "detail": "the gateway restarted; sessions never "
                                                                         "resume"})
            n += 1
        if n:
            self.gw.log("warning", "autonomy", "the gateway restarted during an autonomous session: the session is "
                                               "ended and TX is disarmed")
            self._notify("השער הופעל מחדש בזמן סשן אוטונומי: הסשן הסתיים והשידור לא דרוך.")
        return n

    def start_loop(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="autonomy")

    async def stop_loop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None
        if self.session:
            self.stop("gateway_stopping", detail="the gateway service stopped")

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.a.check_interval_s)
            self.check()

    def check(self) -> str | None:
        """One pass over the end conditions. Returns the reason a session ended, if one did."""
        if self.session is None:
            return None
        try:
            why = self._end_condition()
        except Exception as e:  # noqa: BLE001 - any doubt ends in "not transmitting"
            why = ("internal_error", f"{type(e).__name__}: {e}")
        if why:
            self.stop(why[0], detail=why[1])
            return why[0]
        try:
            self._heartbeat()
        except Exception:  # noqa: BLE001
            log.exception("heartbeat")
        return None

    def _end_condition(self) -> tuple[str, str] | None:
        s, a, gw = self.session, self.a, self.gw
        now_m, now_w = self.mono(), self.wall()
        if now_m >= s["mono_end"]:
            return "expired", f"the {s['hours']:g} h session ended"
        if gw.backend.physical and not PHYSICAL_AUTONOMY_AUTHORIZED:
            return "physical_autonomy_not_authorized", "a physical backend"
        if self.gate.inhibited:
            return "inhibited", "the TX inhibit is on"
        if gw.scheduler.stuck:
            return "tx_stuck", f"transmission {gw.scheduler.stuck.get('ref')} has not returned"
        if not self.gate.autonomous:
            return "disarmed", "TX was disarmed"
        if self._consecutive_failures >= a.max_consecutive_tx_failures:
            return "tx_failures", f"{self._consecutive_failures} transmissions failed in a row"
        st = gw.backend.state
        if st in UP_STATES:
            self._down_since = None
        else:
            if self._down_since is None:
                self._down_since = now_m
            if now_m - self._down_since >= a.radio_down_s:
                return "radio_down", f"the radio has been {st} for {now_m - self._down_since:.0f} s"
        ident = self._identity()
        if s["identity"] and ident and ident != s["identity"]:
            return "radio_changed", "the radio's identity changed since the session started"
        if getattr(gw, "_claim_reported", False):
            return "device_lock_lost", "another program holds the radio"
        m = gw.last_metrics or {}
        t = m.get("temp_c")
        if t is not None and t > a.max_temp_c:
            return "temperature", f"CPU {t:.0f} °C above {a.max_temp_c:g} °C"
        free = (m.get("disk") or {}).get("free_mb")
        if free is not None and free < a.min_free_disk_mb:
            return "disk", f"{free} MB free, below {a.min_free_disk_mb:g} MB"
        skew = now_w - now_m
        if self._skew is not None and abs(skew - self._skew) > a.max_clock_jump_s:
            return "clock_jump", f"the wall clock moved {skew - self._skew:+.0f} s"
        self._skew = skew
        return None

    def _identity(self) -> dict:
        try:
            i = self.gw.backend.identity()
            return {"backend": i.backend, "model": i.model, "serial": i.serial}
        except Exception:  # noqa: BLE001
            return {}

    def _heartbeat(self) -> None:
        now = self.mono()
        if self._next_report is None or now < self._next_report:
            return
        self._next_report = now + self.a.report_every_min * 60.0
        s = self.session
        left = max(0.0, s["mono_end"] - now)
        m = self.gw.last_metrics or {}
        txt = (f"Autonomous session: {left / 3600:.1f} h left; {s['tx']} TX, {s['airtime_s']:.0f} s on air, "
               f"{s['tx_failed']} failed; queue {self.gw.messages.queue_depth()} text, "
               f"{self.gw.voice.queue_depth()} voice; radio {self.gw.backend.state}"
               + (f"; CPU {m['temp_c']:.0f} °C" if m.get("temp_c") is not None else "")
               + (" [SIMULATION]" if not self.gw.backend.physical else ""))
        self.counters["heartbeats"] += 1
        self._notify(f"{HEARTBEAT_PREFIX} {left / 3600:.1f} שעות; {s['tx']} שידורים, {s['airtime_s']:.0f} שניות באוויר, "
                     f"{s['tx_failed']} כשלים; בתור {self.gw.messages.queue_depth()} טקסט, {self.gw.voice.queue_depth()} קול; "
                     f"רדיו {tg_he.radio_state(self.gw.backend.state)}" + (" [סימולציה]" if not self.gw.backend.physical else ""))
        self._publish("heartbeat", text=txt)

    # ---- traffic limits and the TX hooks -------------------------------------------------------------------------
    def frame_check(self, f) -> GateDecision:
        s = self.session
        if s is None or self.gate.armed and self.gate._armed_at is not None:
            return GateDecision(True)                 # not in a session, or an administrator armed TX in person
        if s["airtime_s"] + f.airtime_s > self.a.max_airtime_s_per_session:
            self.counters["held_frames"] += 1
            return GateDecision(False, "session_airtime",
                                f"the session's {self.a.max_airtime_s_per_session:g} s on air would be exceeded")
        if f.kind == "voice":
            if self.a.voice_admin_only and not self._voice_by_admin(f.ref):
                self.counters["held_frames"] += 1
                return GateDecision(False, "session_voice_admin_only",
                                    "during an autonomous session only administrators' voice is sent")
            cut = self.mono() - 3600
            self._voice_times = [t for t in self._voice_times if t > cut]
            if len(self._voice_times) >= self.a.max_voice_per_hour:
                self.counters["held_frames"] += 1
                return GateDecision(False, "session_voice_limit",
                                    f"{self.a.max_voice_per_hour} voice messages in the last hour of the session")
        return GateDecision(True)

    def _voice_by_admin(self, ref: str) -> bool:
        v = self.gw.voice.get(ref) if ref else None
        if not v:
            return False
        if v.get("origin") == "web":
            return True                                # the web voice endpoint is administrators only
        if v.get("origin") == "telegram":
            return v.get("tg_chat_id") in set(self.cfg.telegram.admin_users)
        return False

    def _on_tx(self, f, res, airtime_s: float) -> None:
        s = self.session
        if s is None:
            return
        s["airtime_s"] += airtime_s
        if f.kind == "voice":
            s["voice"] += 1
            self._voice_times.append(self.mono())
        if res.ok:
            s["tx"] += 1
            self._consecutive_failures = 0
        else:
            s["tx_failed"] += 1
            self._consecutive_failures += 1
            if self._consecutive_failures >= self.a.max_consecutive_tx_failures:
                self.check()                           # end it now, not at the next tick

    # ---- emergency stop from the radio ---------------------------------------------------------------------------
    def _on_inbound(self, m: dict) -> None:
        """An M17 SMS STOP to the gateway from a callsign on ``stop_callsigns`` sets the TX inhibit. M17 has no
        authentication, so a radio message may only stop: never start, resume or clear an inhibit."""
        a = self.a
        if not a.enabled or not a.stop_callsigns or m.get("origin") != "radio":
            return
        if (m.get("station_id") or "").upper() not in a.stop_callsigns:
            return
        words = {w.strip().upper() for w in a.stop_words if w.strip()}
        if (m.get("text") or "").strip().upper() not in words:
            return
        self.counters["radio_stops"] += 1
        self.emergency_stop(f"radio:{m['station_id']}", source="radio")

    def emergency_stop(self, by: str, source: str = "") -> None:
        """Inhibit TX (persisted) and end any session. Allowed to every allowed user; resuming is admin only."""
        self.gw.set_inhibit(True, by)
        self.stop("inhibited", by=by, detail=f"emergency stop ({source})" if source else "emergency stop")

    # ---- status -------------------------------------------------------------------------------------------------------
    def status(self) -> dict:
        s = self.session
        av = self.available()
        out = {"enabled": self.a.enabled, "available": av.allowed, "unavailable_reason": av.reason,
               "unavailable_detail": av.detail, "physical_authorized": PHYSICAL_AUTONOMY_AUTHORIZED,
               "simulated": not self.gw.backend.physical, "active": s is not None, "counters": dict(self.counters)}
        if s:
            left = max(0.0, s["mono_end"] - self.mono())
            out["session"] = {"id": s["id"], "by": s["by"], "source": s["source"], "started_at": s["started_at"],
                              "ends_at": s["ends_at"], "remaining_s": round(left), "hours": s["hours"],
                              "tx": s["tx"], "tx_failed": s["tx_failed"], "airtime_s": round(s["airtime_s"], 1),
                              "voice": s["voice"], "max_airtime_s": self.a.max_airtime_s_per_session}
        last = self.db.one("SELECT id, started_at, ended_at, end_reason, ended_by, detail, tx, airtime_s, held "
                           "FROM autonomy_sessions WHERE ended_at IS NOT NULL ORDER BY ended_at DESC LIMIT 1")
        out["last"] = last
        return out

    def history(self, limit: int = 20) -> list[dict]:
        return self.db.all("SELECT id, started_at, planned_end_at, ended_at, end_reason, by, ended_by, source, tx, "
                           "tx_failed, airtime_s, voice, held, simulated, detail FROM autonomy_sessions "
                           "ORDER BY started_at DESC LIMIT ?", (int(limit),))

    def _notify(self, text: str) -> None:
        tg = self.gw.telegram
        if tg is None:
            return
        try:
            tg.notify_admins(text)
        except Exception:  # noqa: BLE001
            log.exception("notify")

    def _publish(self, phase: str, **kw) -> None:
        self.bus.publish("autonomy", {"phase": phase, **kw, "status": self.status()})
