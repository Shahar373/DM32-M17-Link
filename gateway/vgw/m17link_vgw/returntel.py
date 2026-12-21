# SPDX-License-Identifier: MIT
"""RC2.3 C4B: return telemetry, Gateway -> the ONE configured field handheld, through the production TX path.

    measurements -> ReturnTelemetry -> RadioScheduler.submit(TxFrame "telemetry", prio 9) -> TX gate -> backend.transmit

OFF unless ``[telemetry.return_tx] enabled = true``. Enabling it authorizes nothing: every report passes the same gate as
every transmission (``radio.tx_enabled``, arming, inhibit, the device's own arming, listen before talk, the SHARED hourly
budgets and their urgent reserve), and an automatic report never keeps an arming alive (``TxGate.note_tx``).

* GWS1 (status), D1 (own position, only when there is one) and DT1 (uptime, RSSI of the handheld). Directed, VD flags 0:
  no broadcast, no ACK request, no retransmission. A failed handoff is not repeated; the next periodic report follows.
* At most ONE pending report per kind and one in the scheduler. Pending means "this kind is due", not a stored packet:
  the bytes are built in :meth:`_prepare`, right before the backend, so congestion never sends old measurements or a
  backlog.
* Lowest priority: a report waits while anything else is queued, on air, owed (a receipt we must send) or expected (a
  receipt we wait for), while the channel is busy and while the radio's operator talks.
* ``handed_off`` means the backend accepted the report. It is NOT a confirmation that it was heard.
"""
from __future__ import annotations

import asyncio
import json
import random
import time
from dataclasses import dataclass, field
from typing import Optional

from m17link import vdata
from m17link.telemetry import devtel, gws1

from .aio import stop_task
from .gwstatus import d1_body, dt1_body, envelope
from .radio.base import TxFrame
from .radio.scheduler import TxRefused, TxRejected
from .radio.txgate import GateDecision

PRIO = 9                      # after operator tests (0), receipts (3), voice (4) and messages (5)
KINDS = ("gws1", "d1", "dt1")
RETRY_BUSY_S, RETRY_WAIT_S = 5.0, 30.0        # when a report that could not go is looked at again (nothing was sent)
KV_ID = "return_tel.vd_id"
COUNTERS = ("generated", "queued", "handed_off", "deferred_busy", "deferred_budget", "deferred_gate", "dropped_stale",
            "dropped_reconfigured", "backend_failure", "unsupported", "coalesced", "build_error")
BUDGET = ("budget", "airtime_budget", "budget_reserved", "telemetry_limit", "session_airtime")
BUSY = ("yield", "channel_busy", "channel_unknown", "channel_stale", "channel_inconsistent")


@dataclass
class _Pending:
    reason: str               # start | periodic | change
    since: float
    seen: set = field(default_factory=set)     # deferral classes already counted for this report


class ReturnTelemetry:
    def __init__(self, gw, *, mono=time.monotonic, wall=time.time):
        self.gw, self.cfg = gw, gw.cfg.telemetry.return_tx
        self.mono, self.wall = mono, wall
        self.counters = dict.fromkeys(COUNTERS, 0)
        self.pending: dict[str, _Pending] = {}
        self.due: dict[str, float] = {}
        self.last: dict[str, dict] = {}
        self.last_deferral: dict | None = None
        self._sent_at: list[float] = []         # this service's handoffs of the last hour (mono)
        self._changes: list[float] = []         # those of them made because the status changed
        self._last_tx = float("-inf")
        self._retry_at = float("-inf")
        self._sig: Optional[tuple] = None       # the status the handheld was last sent
        self._key: Optional[tuple] = None
        self._n = 0
        self._job: Optional[str] = None
        self._task: asyncio.Task | None = None

    # ---- configuration -----------------------------------------------------------------------------------------------
    def destination(self) -> tuple[Optional[str], str]:
        """(the one station reports go to, why there is none)."""
        g, dst = self.gw, (self.gw.cfg.field.station or "").strip().upper()
        if not dst:
            return None, "no field station configured"
        if dst.startswith("@") or dst in ("ALL", "BROADCAST") or dst == g.cfg.gateway.callsign.upper():
            return None, f"{dst} is not a field handheld"
        st = g.stations.get(dst)
        if st and not st["allow_tx"]:
            return None, f"transmission to {dst} is not allowed (station setting)"
        return dst, ""

    def _config_key(self) -> tuple:
        c = self.gw.cfg
        return (bool(self.cfg.enabled), self.destination()[0], c.gateway.callsign.upper(), c.radio.can)

    def interval(self, kind: str) -> float:
        return {"gws1": self.cfg.status_interval_s, "d1": self.cfg.position_interval_s,
                "dt1": self.cfg.device_interval_s}[kind]

    # ---- life cycle ----------------------------------------------------------------------------------------------------
    def begin(self) -> None:
        """Forget what was pending and plan the first reports. What went out before a restart is read from ``tx_log``,
        so a restart loop never sends more often than the normal intervals (GWS1: the change interval, because a restart
        is a change the handheld should see)."""
        now, wall = self.mono(), self.wall()
        self.pending.clear()
        self._sig, self._retry_at = None, float("-inf")
        self._key = self._config_key()
        rows = self.gw.db.all("SELECT at, ref FROM tx_log WHERE kind='telemetry' AND at > ? ORDER BY at", (wall - 3600,))
        ago: dict[str, float] = {}
        self._sent_at = []
        for r in rows:
            a = max(0.0, wall - r["at"])
            ago[(str(r["ref"]).split(":") + ["", ""])[1]] = a
            self._sent_at.append(now - a)
        for k in KINDS:
            gap = self.cfg.change_min_interval_s if k == "gws1" else self.interval(k)
            self.due[k] = max(now + self.cfg.startup_delay_s, now - ago[k] + gap if k in ago else float("-inf"))

    def start(self) -> None:
        if self._task is None:
            self.begin()
            self._task = asyncio.create_task(self._run(), name="return-telemetry")

    async def stop(self) -> None:
        t, self._task = self._task, None
        await stop_task(t)
        if self._job:
            self.gw.scheduler.cancel(self._job)
            self._job = None
        self.pending.clear()

    async def _run(self) -> None:
        while True:
            try:
                await self.step()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - telemetry must never take the Gateway down
                self.counters["build_error"] += 1
                self.gw.log("error", "return_telemetry", repr(e))
                self._retry_at = self.mono() + RETRY_WAIT_S
            await asyncio.sleep(2.0)

    # ---- what is due -----------------------------------------------------------------------------------------------------
    def _reconfigured(self) -> bool:
        key = self._config_key()
        if key == self._key:
            return False
        self.counters["dropped_reconfigured"] += len(self.pending)
        self.begin()                              # nothing of the old destination survives, its counters do
        return True

    @staticmethod
    def signature(g: gws1.GWS1) -> tuple:
        return (g.host, g.radio, g.service, g.internet, g.bridge, g.pos_src, g.caps, g.boot_epoch)

    def _has_position(self) -> bool:
        return self.gw.gwpos.current(self.wall()).source != "none"

    def _add(self, kind: str, reason: str, now: float) -> None:
        if kind in self.pending:
            self.counters["coalesced"] += 1
            return
        self.pending[kind] = _Pending(reason, now)
        self.counters["generated"] += 1

    def _changes_allowed(self) -> bool:
        """State-change reports use only what the periodic ones leave of ``max_per_hour``: a status that flaps for an hour
        must not use up the reports that keep the handheld's status from going stale."""
        now = self.mono()
        self._changes = [t for t in self._changes if now - t < 3600]
        return len(self._changes) < self.cfg.max_per_hour - sum(3600 / self.interval(k) for k in KINDS)

    def plan(self) -> None:
        """Mark the kinds that are due now. A status that changed and changed back before it was sent is dropped."""
        now = self.mono()
        for k in KINDS:
            if k in self.pending or now < self.due[k]:
                continue
            if k == "d1" and not self._has_position():
                self.due[k] = now + self.interval(k)           # no source: nothing is made up
                continue
            self._add(k, "start" if k not in self.last else "periodic", now)
        if self._sig is None or "gws1" not in self.last:
            return
        same = self.signature(self.gw.gwstatus.snapshot(self.wall())[0]) == self._sig
        p = self.pending.get("gws1")
        if p is not None and p.reason == "change" and same:
            del self.pending["gws1"]
            self.counters["coalesced"] += 1
        elif p is None and not same and now - self.last["gws1"]["mono"] >= self.cfg.change_min_interval_s \
                and self._changes_allowed():
            self._add("gws1", "change", now)

    # ---- who goes first ----------------------------------------------------------------------------------------------------
    def _traffic(self) -> str:
        """Why something else goes first ("" = nothing does)."""
        g, now = self.gw, self.wall()
        s = g.scheduler
        if s.tx_active is not None or s.waiting_before(PRIO):
            return "other traffic is queued or on air"
        if g.backend.local_tx_active():
            return "the radio's operator is transmitting"
        if g.reliable.responder._pending:
            return "a receipt is owed"
        for t in ("messages", "voice"):
            extra = " AND (next_attempt_at IS NULL OR next_attempt_at <= ?)" if t == "messages" else ""
            if g.db.scalar(f"SELECT 1 FROM {t} WHERE direction='out' AND (state='TRANSMITTING' OR (state='QUEUED' AND held=0"
                           f"{extra})) LIMIT 1", (now,) if extra else ()):
                return f"{t} wait to be sent"
        for r in g.db.all("SELECT evidence FROM messages WHERE direction='out' AND state='TRANSMITTED' AND "
                          "evidence LIKE '%\"awaiting\": true%'"):
            rel = json.loads(r["evidence"] or "{}").get("reliable") or {}
            if rel.get("awaiting") and (rel.get("due_at") or 0) > now:
                return "a receipt is expected"
        return ""

    def _limits(self) -> GateDecision:
        now = self.mono()
        self._sent_at = [t for t in self._sent_at if now - t < 3600]
        if len(self._sent_at) >= self.cfg.max_per_hour:
            return GateDecision(False, "telemetry_limit", f"{self.cfg.max_per_hour} return reports in the last hour")
        ok, why = self.gw.scheduler.gate.headroom(self.gw.cfg.messaging.urgent_reserve)
        return GateDecision(ok, "" if ok else "budget_reserved", why)

    def _defer(self, kind: str, reason: str, detail: str) -> None:
        cls = "deferred_budget" if reason in BUDGET else "deferred_busy" if reason in BUSY else "deferred_gate"
        p = self.pending.get(kind)
        if p is not None and cls not in p.seen:
            p.seen.add(cls)
            self.counters[cls] += 1
        self._retry_at = self.mono() + (RETRY_BUSY_S if cls == "deferred_busy" else RETRY_WAIT_S)
        self.last_deferral = {"kind": kind, "reason": reason, "detail": detail, "at": self.wall()}

    # ---- the handoff -------------------------------------------------------------------------------------------------------
    def _next_id(self) -> int:
        """One id sequence for every return report, kept across restarts, so a delayed report is always recognizable."""
        n = self.gw.db.kv_get(KV_ID)
        n = random.randrange(1, 0x10000) if not isinstance(n, int) else n % 0xFFFF + 1
        self.gw.db.kv_set(KV_ID, n)
        return n

    def build(self, kind: str, dst: str, vd_id: int) -> tuple[Optional[bytes], Optional[tuple]]:
        """(the VD message from the measurements of this moment, the status signature); None: nothing current to report."""
        now = self.wall()
        if kind == "gws1":
            st, _ = self.gw.gwstatus.snapshot(now)
            return envelope(gws1.VD_TYPE_PROPOSED, gws1.encode(st), vd_id), self.signature(st)
        if kind == "dt1":
            return envelope(devtel.VD_TYPE_PROPOSED, dt1_body(self.gw, dst, now), vd_id), None
        p = self.gw.gwpos.current(now)
        body = None if p.stale else d1_body(p)
        return (None if body is None else envelope(vdata.LOCATION, body, vd_id)), None

    def _prepare(self, kind: str, key: tuple, made: dict):
        def fn(f: TxFrame) -> GateDecision:
            if self._config_key() != key:
                return GateDecision(False, "reconfigured", "the destination or the configuration changed")
            why = self._traffic()
            if why:
                return GateDecision(False, "yield", why)
            d = self._limits()
            if not d.allowed:
                return d
            raw, sig = self.build(kind, f.dst, 0)
            if raw is None:
                return GateDecision(False, "stale", "the measurement is no longer current")
            vid = self._next_id()
            f.payload, made["sig"], made["id"] = envelope(raw[1], raw[6:-2], vid), sig, vid
            return GateDecision(True)
        return fn

    async def step(self) -> None:
        """One look: plan, then hand off at most one report."""
        self._reconfigured()
        if not self.cfg.enabled or self.destination()[0] is None:
            return
        self.plan()
        now = self.mono()
        if not self.pending or now < self._retry_at or now - self._last_tx < self.cfg.spacing_s:
            return
        kind = next(k for k in KINDS if k in self.pending)
        if self.gw.backend.state in self.gw.scheduler.READY_STATES and not self.gw.backend.capabilities().tx_telemetry:
            self.counters["unsupported"] += 1
            self._finish(kind)
            return
        why = self._traffic()
        d = GateDecision(False, "yield", why) if why else self._limits()
        if d.allowed:
            d = self.gw.gate.check()       # the Gateway's own rules first: a report never makes a radio ask "Host TX?" in vain
        if d.allowed:
            d = self.gw.scheduler.check(channel=True)
        if not d.allowed:
            self._defer(kind, d.reason, d.detail)
            return
        dst, key, made = self.destination()[0], self._key, {}
        raw, _ = self.build(kind, dst, 0)
        if raw is None:
            self.counters["dropped_stale"] += 1
            self._finish(kind)
            return
        self._n += 1
        ref = f"return:{kind}:{self._n}"
        f = TxFrame("telemetry", self.gw.cfg.gateway.callsign, dst, payload=raw, ref=ref,
                    prepare=self._prepare(kind, key, made))
        self._job = ref
        self.counters["queued"] += 1
        try:
            res = await self.gw.scheduler.submit(f, prio=PRIO)
        except TxRefused as e:
            r = e.decision.reason
            if r == "reconfigured":
                self._reconfigured()
            elif r == "stale":
                self.counters["dropped_stale"] += 1
                self._finish(kind)
            elif r in ("prepare_error", "too_long"):
                self.counters["build_error"] += 1
                self._finish(kind)
            else:
                self._defer(kind, r, e.decision.detail)
            return
        except TxRejected as e:
            if e.code == "channel_busy":
                self._defer(kind, e.code, e.detail)
            elif e.code not in ("cancelled", "stopped"):
                self.counters["build_error"] += 1
                self._finish(kind)
            return
        finally:
            self._job = None
        t = self.mono()
        self._last_tx = t
        self._sent_at.append(t)                       # a failed one may have been on air: it counts
        self.counters["handed_off" if res.ok else "backend_failure"] += 1
        self.last[kind] = {"mono": t, "at": res.ended_at, "ok": res.ok, "vd_id": made.get("id"), "evidence": res.evidence,
                           "detail": res.detail, "simulated": res.simulated}
        if kind == "gws1":
            self._sig = made.get("sig")
            if self.pending[kind].reason == "change":
                self._changes.append(t)
        self._finish(kind)

    def _finish(self, kind: str) -> None:
        self.pending.pop(kind, None)
        self.due[kind] = self.mono() + self.interval(kind)

    # ---- diagnostics ----------------------------------------------------------------------------------------------------------
    def info(self) -> dict:
        dst, why = self.destination()
        now = self.mono()
        return {"enabled": self.cfg.enabled, "destination": dst, "why_not": "" if self.cfg.enabled and dst else
                (why if self.cfg.enabled else "telemetry.return_tx.enabled is false"),
                "supported": self.gw.backend.capabilities().tx_telemetry, "counters": dict(self.counters),
                "pending": {k: {"reason": p.reason, "for_s": round(now - p.since, 1)} for k, p in self.pending.items()},
                "last": {k: {a: b for a, b in v.items() if a != "mono"} for k, v in self.last.items()},
                "last_deferral": self.last_deferral, "sent_last_hour": sum(now - t < 3600 for t in self._sent_at),
                "note": "handed_off = accepted by the radio backend; never a confirmation of reception. "
                        "Not encrypted, not authenticated."}
