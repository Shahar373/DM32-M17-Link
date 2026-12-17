# SPDX-License-Identifier: MIT
"""Text messages: store-and-forward with explicit, evidence-based states.

Outbound states::

    CREATED -> QUEUED -> TRANSMITTING -> TRANSMITTED [-> ACKNOWLEDGED]
    QUEUED / TRANSMITTING -> FAILED (attempts exhausted) | EXPIRED (TTL) | CANCELLED (operator)
    TRANSMITTING at a restart -> DELIVERY_UNKNOWN (it may have gone out; never re-sent automatically)

Inbound messages are ``RECEIVED``.

What each state rests on (``evidence`` JSON):
* TRANSMITTED: the backend completed the transmission (``iq_sent`` for an SDR, ``radio_reported`` for the DM32,
  ``simulated`` for the simulator). It is *not* delivery: RC1 SMS carries no receipt.
* ACKNOWLEDGED: an acknowledgement frame from the addressed station for this message's wire id. Never inferred.
* DELIVERY_UNKNOWN: a transmission was in progress when the gateway stopped.

Retries are bounded (``messaging.max_attempts``, back-off ``retry_backoff_s``) and only for failures the radio
reported; a TX gate refusal (not armed, inhibited) keeps the message QUEUED without using an attempt, with the reason
shown. After an unexpected restart QUEUED messages are *held* until an operator releases them
(``messaging.hold_queued_after_restart``), so a reboot never starts transmitting on its own.

Queue policy (the radio is half duplex and its budgets are small, so the queue must stay bounded):

* order: urgent (``priority`` 0) before normal (5), then oldest first;
* ``messaging.urgent_reserve`` (default 10 %) of both hourly TX budgets is kept for urgent messages: normal messages
  wait with ``waiting: budget_reserved`` once the rest is used;
* every message expires ``messaging.ttl_s`` after it was queued (EXPIRED; the Telegram sender is told), also when
  it was held after a restart;
* at most ``messaging.queue_limit`` messages wait; a new one beyond that is refused (429 ``queue_full``), never
  silently dropped, and nothing already queued is pushed out;
* a wait (radio down, budget, not armed) never uses an attempt.

Duplicates: an inbound frame with the same source and text within ``dedup_window_s`` (or the same VD id) is counted,
not stored twice. An outbound request with the same idempotency key (Telegram update id, client request id) is
returned, not queued twice.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time

from ..config import Config, norm_callsign
from ..events import EventBus
from ..radio.base import RxFrame, TxFrame
from ..radio.scheduler import RadioScheduler, TxRefused, TxRejected
from ..storage import Database, new_id
from .stations import StationService

CREATED, QUEUED, TRANSMITTING, TRANSMITTED, ACKNOWLEDGED = "CREATED", "QUEUED", "TRANSMITTING", "TRANSMITTED", \
    "ACKNOWLEDGED"
FAILED, EXPIRED, CANCELLED, DELIVERY_UNKNOWN, RECEIVED = "FAILED", "EXPIRED", "CANCELLED", "DELIVERY_UNKNOWN", \
    "RECEIVED"
STATES = [CREATED, QUEUED, TRANSMITTING, TRANSMITTED, ACKNOWLEDGED, FAILED, EXPIRED, CANCELLED, DELIVERY_UNKNOWN,
          RECEIVED]
TRANSITIONS = {
    CREATED: {QUEUED, FAILED, CANCELLED},
    QUEUED: {TRANSMITTING, FAILED, EXPIRED, CANCELLED, QUEUED},
    TRANSMITTING: {TRANSMITTED, QUEUED, FAILED, DELIVERY_UNKNOWN, ACKNOWLEDGED},
    TRANSMITTED: {ACKNOWLEDGED, QUEUED},
    FAILED: {QUEUED},
    EXPIRED: {QUEUED},
    CANCELLED: {QUEUED},
    DELIVERY_UNKNOWN: {QUEUED, TRANSMITTED, CANCELLED},
    ACKNOWLEDGED: set(),
    RECEIVED: set(),
}
RETRYABLE = {FAILED, EXPIRED, CANCELLED, DELIVERY_UNKNOWN}
PRIORITIES = {"urgent": 0, "normal": 5}


class MessageError(Exception):
    def __init__(self, code: str, detail: str, status: int = 400):
        super().__init__(detail)
        self.code, self.detail, self.status = code, detail, status


def _now() -> float:
    return time.time()


class MessageService:
    def __init__(self, cfg: Config, db: Database, bus: EventBus, stations: StationService,
                 scheduler: RadioScheduler):
        self.cfg, self.db, self.bus, self.stations, self.sched = cfg, db, bus, stations, scheduler
        self.inbound_hooks: list = []          # fn(msg dict) for new RECEIVED messages (Telegram forwarding)
        self.outcome_hooks: list = []          # fn(msg dict) when an outbound message reaches a final state
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self.counters = {"received": 0, "duplicates": 0, "queued": 0, "transmitted": 0, "failed": 0,
                         "expired": 0, "refused_waits": 0}
        self.wait_reason = ""

    # ---- startup recovery ---------------------------------------------------------------------------------------
    def recover(self) -> dict:
        """After a start (clean or not): in-flight -> DELIVERY_UNKNOWN; queued -> held (if configured)."""
        n_unknown = 0
        for r in self.db.all("SELECT id FROM messages WHERE state=?", (TRANSMITTING,)):
            self._set(r["id"], DELIVERY_UNKNOWN, "the gateway stopped during the transmission; it may have gone out",
                      evidence={"delivery_unknown": "restart"})
            n_unknown += 1
        n_held = 0
        if self.cfg.messaging.hold_queued_after_restart:
            n_held = self.db.execute("UPDATE messages SET held=1 WHERE state=? AND held=0", (QUEUED,)).rowcount
        return {"delivery_unknown": n_unknown, "held": n_held}

    # ---- outbound ---------------------------------------------------------------------------------------------
    def create(self, station: str, text: str, *, origin: str, author: str = "", idempotency_key: str | None = None,
               tg_chat_id: int | None = None, tg_message_id: int | None = None, priority: str = "normal") -> dict:
        if priority not in PRIORITIES:
            raise MessageError("bad_priority", f"priority must be one of {', '.join(PRIORITIES)}", 422)
        try:
            dst = norm_callsign(station) if station.upper() != "@ALL" else "@ALL"
        except ValueError:
            raise MessageError("bad_callsign", f"not a valid callsign: {station!r}", 422) from None
        text = (text or "").strip()
        if not text:
            raise MessageError("empty", "empty message", 422)
        if "\x00" in text or any(ord(c) < 0x20 and c not in "\n\t" for c in text):
            raise MessageError("invalid_text", "control characters are not allowed", 422)
        nb = len(text.encode("utf-8"))
        if nb > self.cfg.messaging.max_text_bytes:
            raise MessageError("too_long", f"{nb} bytes, at most {self.cfg.messaging.max_text_bytes}", 422)
        if idempotency_key:
            key = f"out:{idempotency_key}"
            ex = self.db.one("SELECT * FROM messages WHERE dedup_key=?", (key,))
            if ex:
                return _row(ex)
        else:
            key = None
        if dst != "@ALL":
            st = self.stations.get(dst)
            if st and not st["allow_tx"]:
                raise MessageError("station_blocked", f"transmission to {dst} is disabled for this station", 403)
        depth = self.db.scalar("SELECT COUNT(*) FROM messages WHERE direction='out' AND state=?", (QUEUED,))
        if depth >= self.cfg.messaging.queue_limit:
            raise MessageError("queue_full", f"{depth} messages are already queued", 429)
        now = _now()
        mid = new_id()
        row = {"id": mid, "direction": "out", "station_id": dst, "origin": origin, "text": text, "state": CREATED,
               "created_at": now, "updated_at": now, "expires_at": now + self.cfg.messaging.ttl_s,
               "max_attempts": self.cfg.messaging.max_attempts, "dedup_key": key, "author": author[:80],
               "tg_chat_id": tg_chat_id, "tg_message_id": tg_message_id, "simulated": int(self.cfg.simulated),
               "priority": PRIORITIES[priority]}
        self.db.insert("messages", row)
        self._log(mid, CREATED, origin)
        if dst != "@ALL":
            self.stations.ensure(dst, simulated=self.cfg.simulated)
        self._set(mid, QUEUED, "")
        self.counters["queued"] += 1
        m = self.get(mid)
        self.bus.publish("message.new", m)
        self._wake.set()
        return m

    def retry(self, mid: str, by: str = "") -> dict:
        m = self._need(mid)
        if m["direction"] != "out" or m["state"] not in RETRYABLE:
            raise MessageError("conflict", f"cannot retry a message in state {m['state']}", 409)
        now = _now()
        self.db.update("messages", "id", mid, {"attempts": 0, "expires_at": now + self.cfg.messaging.ttl_s,
                                               "next_attempt_at": None, "held": 0, "error": ""})
        self._set(mid, QUEUED, f"retry by {by}".strip())
        self._wake.set()
        return self.get(mid)

    def cancel(self, mid: str, by: str = "") -> dict:
        m = self._need(mid)
        if m["state"] not in (QUEUED, DELIVERY_UNKNOWN):
            raise MessageError("conflict", f"cannot cancel a message in state {m['state']}", 409)
        self.sched.cancel(mid)
        self._set(mid, CANCELLED, f"cancelled by {by}".strip())
        return self.get(mid)

    def confirm_sent(self, mid: str, by: str = "") -> dict:
        """An operator confirms that a DELIVERY_UNKNOWN message did go out (e.g. heard it on another radio)."""
        m = self._need(mid)
        if m["state"] != DELIVERY_UNKNOWN:
            raise MessageError("conflict", "only a DELIVERY_UNKNOWN message can be confirmed", 409)
        self._set(mid, TRANSMITTED, f"confirmed by {by}", evidence={"transmitted": "operator_confirmed"})
        return self.get(mid)

    def release(self, mid: str | None = None, by: str = "") -> int:
        """Release messages held after a restart (one, or all)."""
        if mid:
            n = self.db.execute("UPDATE messages SET held=0 WHERE id=? AND held=1", (mid,)).rowcount
        else:
            n = self.db.execute("UPDATE messages SET held=0 WHERE held=1 AND state=?", (QUEUED,)).rowcount
        if n:
            self._wake.set()
            self.bus.publish("message.state", {"released": n, "by": by})
        return n

    # ---- inbound ----------------------------------------------------------------------------------------------
    def inbound(self, f: RxFrame) -> dict | None:
        text = f.text or ""
        src = f.src.upper()
        if f.vd_id is not None:
            key = f"in:vd:{src}:{f.vd_id}"
        else:
            bucket = int(f.rx_time // self.cfg.messaging.dedup_window_s)
            h = hashlib.sha256(f"{src}|{f.dst}|{text}".encode()).hexdigest()[:20]
            key = f"in:{src}:{h}:{bucket}"
        if self.db.one("SELECT id FROM messages WHERE dedup_key=?", (key,)):
            self.counters["duplicates"] += 1
            return None
        # also the previous bucket (a duplicate across a bucket boundary)
        if f.vd_id is None:
            prev = f"in:{src}:{h}:{bucket - 1}"
            r = self.db.one("SELECT created_at FROM messages WHERE dedup_key=?", (prev,))
            if r and f.rx_time - r["created_at"] < self.cfg.messaging.dedup_window_s:
                self.counters["duplicates"] += 1
                return None
        mid = new_id()
        now = _now()
        self.db.insert("messages", {"id": mid, "direction": "in", "station_id": src, "origin": "radio",
                                    "text": text, "state": RECEIVED, "created_at": f.rx_time, "updated_at": now,
                                    "dedup_key": key, "rssi_dbm": f.signal.rssi_dbm, "snr_db": f.signal.snr_db,
                                    "evidence": json.dumps({"rx": f.signal.to_dict(), "raw_id": f.raw_id,
                                                            "dst": f.dst}),
                                    "simulated": int(f.simulated)})
        self._log(mid, RECEIVED, f.dst)
        self.counters["received"] += 1
        self.stations.touch(src, kind="text", rssi_dbm=f.signal.rssi_dbm, snr_db=f.signal.snr_db,
                            battery_pct=f.battery_pct, simulated=f.simulated, message=True)
        m = self.get(mid)
        self.bus.publish("message.new", m)
        for fn in self.inbound_hooks:
            try:
                fn(m)
            except Exception:  # noqa: BLE001
                pass
        return m

    def acknowledged(self, src: str, ref_id: str, detail: str = "") -> bool:
        m = self.get(ref_id)
        if not m or m["direction"] != "out" or m["state"] not in (TRANSMITTING, TRANSMITTED):
            return False
        if m["station_id"] not in (src.upper(),):
            return False
        self._set(ref_id, ACKNOWLEDGED, detail or f"acknowledged by {src}", evidence={"ack_from": src.upper()})
        return True

    # ---- the pump ---------------------------------------------------------------------------------------------
    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="messages")

    async def stop(self) -> None:
        t, self._task = self._task, None
        if t:
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    def kick(self) -> None:
        self._wake.set()

    async def _run(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self._wake.wait(), 1.0)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()
            try:
                await self.process()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                self.bus.publish("log", {"level": "error", "kind": "messages", "message": repr(e)})

    async def process(self) -> None:
        now = _now()
        for r in self.db.all("SELECT id FROM messages WHERE state=? AND expires_at < ?", (QUEUED, now)):
            self._set(r["id"], EXPIRED, "time to live passed")
            self.counters["expired"] += 1
        rows = self.db.all("SELECT * FROM messages WHERE direction='out' AND state=? AND held=0 "
                           "AND (next_attempt_at IS NULL OR next_attempt_at <= ?) ORDER BY priority, created_at "
                           "LIMIT 5", (QUEUED, now))
        for m in rows:
            d = self.sched.check()
            if d.allowed and m.get("priority", 5) > 0:
                ok, why = self.sched.gate.headroom(self.cfg.messaging.urgent_reserve)
                if not ok:
                    d = type(d)(False, "budget_reserved", why)
            if not d.allowed:
                if self.wait_reason != d.reason:
                    self.counters["refused_waits"] += 1
                self.wait_reason = d.reason
                self.db.update("messages", "id", m["id"], {"error": f"waiting: {d.reason}"})
                return
            self.wait_reason = ""
            await self._send(m)

    async def _send(self, m: dict) -> None:
        mid = m["id"]
        attempts = m["attempts"] + 1
        self.db.update("messages", "id", mid, {"attempts": attempts, "error": ""})
        self._set(mid, TRANSMITTING, f"attempt {attempts}")
        frame = TxFrame("text", self.cfg.gateway.callsign, m["station_id"], text=m["text"], ref=mid)
        try:
            res = await self.sched.submit(frame, prio=5)
        except TxRefused as e:
            # the gate closed between the check and key-up: not an attempt
            self.db.update("messages", "id", mid, {"attempts": attempts - 1, "error": f"waiting: {e.decision.reason}"})
            self._set(mid, QUEUED, e.decision.detail)
            return
        except TxRejected as e:
            if e.code in ("too_long",):
                self._fail(mid, f"{e.code}: {e.detail}")
            elif e.code == "cancelled":
                pass
            else:
                self._retry_or_fail(mid, attempts, m["max_attempts"], f"{e.code}: {e.detail}")
            return
        if res.ok:
            self.counters["transmitted"] += 1
            self._set(mid, TRANSMITTED, res.detail, evidence={"transmitted": res.evidence,
                                                              "airtime_s": round(res.airtime_s, 3),
                                                              "tx_started": res.started_at, "tx_ended": res.ended_at,
                                                              "simulated": res.simulated})
        else:
            self._retry_or_fail(mid, attempts, m["max_attempts"], res.detail)

    def _retry_or_fail(self, mid: str, attempts: int, max_attempts: int, why: str) -> None:
        if attempts >= max_attempts:
            self._fail(mid, why)
            return
        back = self.cfg.messaging.retry_backoff_s * (2 ** (attempts - 1))
        self.db.update("messages", "id", mid, {"next_attempt_at": _now() + back, "error": why})
        self._set(mid, QUEUED, f"retry in {back:.0f} s: {why}")

    def _fail(self, mid: str, why: str) -> None:
        self.counters["failed"] += 1
        self.db.update("messages", "id", mid, {"error": why})
        self._set(mid, FAILED, why)

    # ---- state ------------------------------------------------------------------------------------------------
    def _set(self, mid: str, state: str, detail: str = "", evidence: dict | None = None) -> None:
        m = self.db.one("SELECT state, evidence FROM messages WHERE id=?", (mid,))
        if m is None:
            return
        if state != m["state"] and state not in TRANSITIONS.get(m["state"], set()):
            raise MessageError("bad_transition", f"{m['state']} -> {state}", 500)
        f = {"state": state, "updated_at": _now()}
        if evidence:
            ev = json.loads(m["evidence"] or "{}")
            ev.update(evidence)
            f["evidence"] = json.dumps(ev)
        self.db.update("messages", "id", mid, f)
        self._log(mid, state, detail)
        full = self.get(mid)
        self.bus.publish("message.state", {"id": mid, "state": state, "detail": detail, "message": full})
        if state in (TRANSMITTED, ACKNOWLEDGED, FAILED, EXPIRED, DELIVERY_UNKNOWN):
            for fn in self.outcome_hooks:
                try:
                    fn(full)
                except Exception:  # noqa: BLE001
                    pass

    def _log(self, mid: str, state: str, detail: str) -> None:
        self.db.insert("message_log", {"message_id": mid, "at": _now(), "state": state, "detail": detail[:300]})

    def _need(self, mid: str) -> dict:
        m = self.get(mid)
        if not m:
            raise MessageError("not_found", "no such message", 404)
        return m

    def get(self, mid: str) -> dict | None:
        r = self.db.one("SELECT * FROM messages WHERE id=?", (mid,))
        return _row(r) if r else None

    def history(self, mid: str) -> list[dict]:
        return self.db.all("SELECT at, state, detail FROM message_log WHERE message_id=? ORDER BY id", (mid,))

    def list(self, *, station: str | None = None, q: str | None = None, direction: str | None = None,
             state: str | None = None, origin: str | None = None, before: float | None = None,
             limit: int = 100) -> list[dict]:
        sql, args = ["SELECT * FROM messages WHERE 1=1"], []
        if station:
            sql.append("AND station_id=?")
            args.append(station.upper())
        if q:
            sql.append("AND text LIKE ? ESCAPE '\\'")
            args.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        if direction in ("in", "out"):
            sql.append("AND direction=?")
            args.append(direction)
        if state:
            sql.append("AND state=?")
            args.append(state)
        if origin:
            sql.append("AND origin=?")
            args.append(origin)
        if before:
            sql.append("AND created_at < ?")
            args.append(before)
        sql.append("ORDER BY created_at DESC LIMIT ?")
        args.append(max(1, min(limit, 500)))
        return [_row(r) for r in self.db.all(" ".join(sql), tuple(args))]

    def conversations(self) -> list[dict]:
        rows = self.db.all("""SELECT station_id, COUNT(*) n, MAX(created_at) last_at,
                              SUM(CASE WHEN direction='out' AND state IN ('FAILED','DELIVERY_UNKNOWN') THEN 1 ELSE 0
                              END) problems FROM messages GROUP BY station_id ORDER BY last_at DESC""")
        for r in rows:
            last = self.db.one("SELECT text, direction, state FROM messages WHERE station_id=? "
                               "ORDER BY created_at DESC LIMIT 1", (r["station_id"],))
            r["last"] = last
        return rows

    def queue_depth(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM messages WHERE direction='out' AND state IN (?,?)",
                                  (QUEUED, TRANSMITTING)))

    def queue_stats(self) -> dict:
        """What the queue looks like now: depth, how long the oldest has waited, why the head waits."""
        now = _now()
        r = self.db.one("SELECT COUNT(*) n, MIN(created_at) oldest, SUM(CASE WHEN priority=0 THEN 1 ELSE 0 END) urgent,"
                        " SUM(held) held FROM messages WHERE direction='out' AND state=?", (QUEUED,)) or {}
        n = int(r.get("n") or 0)
        return {"depth": n, "limit": self.cfg.messaging.queue_limit, "urgent": int(r.get("urgent") or 0),
                "held": int(r.get("held") or 0),
                "oldest_wait_s": round(now - r["oldest"], 1) if n and r.get("oldest") else 0.0,
                "ttl_s": self.cfg.messaging.ttl_s, "waiting": self.wait_reason,
                "expired_total": self.counters["expired"]}

    def held_count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM messages WHERE held=1 AND state=?", (QUEUED,)))


def _row(r: dict) -> dict:
    d = dict(r)
    try:
        d["evidence"] = json.loads(d.get("evidence") or "{}")
    except ValueError:
        d["evidence"] = {}
    d["held"] = bool(d.get("held"))
    d["simulated"] = bool(d.get("simulated"))
    return d
