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
import binascii
import hashlib
import json
import time

from ..aio import stop_task, wait_event
from ..config import Config, norm_callsign
from ..events import EventBus
from ..radio.base import RxFrame, TxFrame
from ..radio.scheduler import RadioScheduler, TxRefused, TxRejected
from ..storage import Database, new_id
from .delivery import REASON_BACKEND, VD_ACK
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
    TRANSMITTING: {TRANSMITTED, QUEUED, FAILED, DELIVERY_UNKNOWN, ACKNOWLEDGED, CANCELLED},   # CANCELLED: the radio never got it
    TRANSMITTED: {ACKNOWLEDGED, QUEUED, FAILED, DELIVERY_UNKNOWN},  # QUEUED: one repeat; FAILED: rejected; DELIVERY_UNKNOWN: no receipt and no owner to repeat (G-5c)
    FAILED: {QUEUED},
    EXPIRED: {QUEUED},
    CANCELLED: {QUEUED},
    DELIVERY_UNKNOWN: {QUEUED, TRANSMITTED, CANCELLED, ACKNOWLEDGED, FAILED},  # FAILED: a late receipt says that the station refused it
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


REPEAT_HOLD_S = 90.0    # G-5c: how long a repeat waits for its owner to return before the outcome is declared unknown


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
        self.reliable = None                   # core.reliable.Reliable, set by the gateway (None: plain SMS only)

    # ---- startup recovery ---------------------------------------------------------------------------------------
    def recover(self) -> dict:
        """After a start (clean or not): in-flight -> DELIVERY_UNKNOWN; queued -> held (if configured)."""
        n_unknown = 0
        for r in self.db.all("SELECT id FROM messages WHERE state=?", (TRANSMITTING,)):
            self._set(r["id"], DELIVERY_UNKNOWN, "the gateway stopped during the transmission; it may have gone out",
                      evidence={"delivery_unknown": "restart"})
            n_unknown += 1
        for r in self.db.all("SELECT id, evidence FROM messages WHERE direction='out' AND state=?", (TRANSMITTED,)):
            ev = _ev(r)
            rel = ev.get("reliable")
            if isinstance(rel, dict) and rel.get("awaiting"):
                rel["awaiting"] = False        # a restart never repeats anything by itself (contract section 3)
                self._note(r["id"], "the gateway restarted while waiting for a receipt; nothing is repeated",
                           {"reliable": rel, "delivery": "receipt_unknown"})
        n_held = 0
        if self.cfg.messaging.hold_queued_after_restart:
            n_held = self.db.execute("UPDATE messages SET held=1 WHERE state=? AND held=0", (QUEUED,)).rowcount
        return {"delivery_unknown": n_unknown, "held": n_held}

    def hold_for_handover(self) -> int:
        """The radio is lent to another program (C3): as after a restart, nothing is repeated by itself and what is queued
        waits for an operator. Always, whatever ``hold_queued_after_restart`` says. -> messages held"""
        for r in self.db.all("SELECT id, evidence FROM messages WHERE direction='out' AND state IN (?, ?)", (TRANSMITTED, QUEUED)):
            rel = _ev(r).get("reliable")
            if isinstance(rel, dict) and rel.get("awaiting"):
                rel["awaiting"] = False
                self._note(r["id"], "the radio was handed to another program while waiting for a receipt; nothing is repeated",
                           {"reliable": rel, "delivery": "receipt_unknown"})
        return self.db.execute("UPDATE messages SET held=1 WHERE state=? AND direction='out' AND held=0", (QUEUED,)).rowcount

    # ---- outbound ---------------------------------------------------------------------------------------------
    def create(self, station: str, text: str, *, origin: str, author: str = "", idempotency_key: str | None = None,
               tg_chat_id: int | None = None, tg_message_id: int | None = None, priority: str = "normal",
               asked_at: float | None = None) -> dict:
        """``asked_at``: when the user wrote it, if that was earlier: the time to live counts from there."""
        if self.cfg.rx_only:
            raise MessageError("rx_only", "this gateway is receive-only: nothing can be transmitted", 409)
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
        self._fits(text)
        if idempotency_key:
            key = f"out:{idempotency_key}"
            ex = self.db.one("SELECT * FROM messages WHERE dedup_key=?", (key,))
            if ex:
                return _row(ex)
        else:
            key = None
        if not self.stations.tx_allowed(dst):
            raise MessageError("station_blocked", f"transmission to {dst} is disabled for this station", 403)
        depth = self.db.scalar("SELECT COUNT(*) FROM messages WHERE direction='out' AND state=?", (QUEUED,))
        if depth >= self.cfg.messaging.queue_limit:
            raise MessageError("queue_full", f"{depth} messages are already queued", 429)
        now = _now()
        mid = new_id()
        row = {"id": mid, "direction": "out", "station_id": dst, "origin": origin, "text": text, "state": CREATED,
               "created_at": now, "updated_at": now, "expires_at": min(now, asked_at or now) + self.cfg.messaging.ttl_s,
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

    def text_max(self) -> int:
        """Bytes of UTF-8 that one text may have on this radio: the smaller of the setting and what the radio's own format carries."""
        try:
            n = self.sched.backend.capabilities().text_max
        except Exception:  # noqa: BLE001 - a radio that cannot be asked now has no limit of its own to tell
            n = None
        return min(n or self.cfg.messaging.max_text_bytes, self.cfg.messaging.max_text_bytes)

    def _fits(self, text: str) -> None:
        nb, most = len(text.encode("utf-8")), self.text_max()
        if nb > most:
            raise MessageError("too_long", f"{nb} bytes, at most {most} (a Hebrew letter is 2 bytes)", 422)

    def retry(self, mid: str, by: str = "") -> dict:
        m = self._need(mid)
        if m["direction"] != "out" or m["state"] not in RETRYABLE:
            raise MessageError("conflict", f"cannot retry a message in state {m['state']}", 409)
        self._fits(m["text"])
        now = _now()
        self.db.update("messages", "id", mid, {"attempts": 0, "expires_at": now + self.cfg.messaging.ttl_s,
                                               "next_attempt_at": None, "held": 0, "error": ""})
        # an operator's resend is a new message on the air: a new wire id (the earlier one stays in the history)
        self._set(mid, QUEUED, f"retry by {by}".strip(), evidence={"reliable": None, "delivery": None})
        self._wake.set()
        return self.get(mid)

    def cancel(self, mid: str, by: str = "") -> dict:
        m = self._need(mid)
        if m["state"] == TRANSMITTING and (self.sched.cancel(mid) or self.sched.stop_active(mid, by)):
            # _send ends it by what the radio says: CANCELLED when it certainly did not go out, else DELIVERY_UNKNOWN
            self._note(mid, f"cancellation asked for by {by}".strip(), {"cancel_asked_by": by})
            return self.get(mid)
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
            # contract section 4: sender + id + the message's own CRC-16. A retry is byte-identical and matches; a restarted
            # sender that reuses an id for a different text does not.
            crc = f.text_crc if f.text_crc is not None else binascii.crc_hqx(f.payload or text.encode("utf-8"), 0xFFFF)
            key = f"in:vd:{src}:{f.vd_id}:{crc:04x}"
        else:
            bucket = int(f.rx_time // self.cfg.messaging.dedup_window_s)
            h = hashlib.sha256(f"{src}|{f.dst}|{text}".encode()).hexdigest()[:20]
            key = f"in:{src}:{h}:{bucket}"
        dup = self.db.one("SELECT id FROM messages WHERE dedup_key=?", (key,))
        if f.vd_id is not None:
            # ids are 16 bits and start at random: the same id and text much later is a new message. Its key gets the time of its reception
            r = self.db.one("SELECT created_at FROM messages WHERE dedup_key=? OR (dedup_key > ? AND dedup_key < ?) ORDER BY rowid DESC LIMIT 1",
                            (key, key + "@", key + "A"))
            dup = r is not None and abs(f.rx_time - r["created_at"]) < max(self.cfg.messaging.dedup_window_s, 86400.0)  # a restarted radio repeats the same for hours
            if r is not None and not dup:
                key = f"{key}@{f.rx_time:.3f}"
        if dup:
            self.counters["duplicates"] += 1
            self._answer(f, duplicate=True)      # shown once, but acknowledged again: the first receipt may have been lost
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
                                                            "dst": f.dst, "can": f.can} | ({"path": f.path} if f.path else {})),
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
            except Exception as e:  # noqa: BLE001 - never breaks reception; only the type is logged
                self.bus.publish("log", {"level": "error", "kind": "forwarding", "message": type(e).__name__})
        self._answer(f, duplicate=False)
        return m

    def _answer(self, f: RxFrame, duplicate: bool) -> None:
        """Receiver role: schedule the receipt for a VD text addressed to the gateway (core/reliable.py)."""
        if self.reliable is not None and f.ackreq and not self.cfg.rx_only:
            try:
                self.reliable.responder.respond(f, duplicate)
            except Exception as e:  # noqa: BLE001
                self.bus.publish("log", {"level": "error", "kind": "reliable", "message": repr(e)})

    def acknowledged_wire(self, src: str, wire_id: int, result: int = 0, dst: str = "") -> str:
        """A VD ack (type 6) heard from ``src`` for ``wire_id``. Matches only a message *we* sent to *that* station with
        *that* id; anything else is counted and ignored (contract section 8). Returns what happened."""
        rel_svc = self.reliable
        cs = src.upper()
        if dst and dst.upper() not in ("", "@ALL", self.cfg.gateway.callsign.upper()):
            return self._ignored("not_for_us")
        rows = self.db.all("SELECT * FROM messages WHERE direction='out' AND station_id=? AND state IN (?,?,?,?) "
                           "ORDER BY created_at DESC LIMIT 50", (cs, QUEUED, TRANSMITTING, TRANSMITTED, DELIVERY_UNKNOWN))
        for r in rows:
            rel = _ev(r).get("reliable")
            if not isinstance(rel, dict) or rel.get("wire_id") != wire_id:
                continue
            if not int(rel.get("tx", 0)) and r["state"] == QUEUED:
                return self._ignored("not_sent_yet")          # nothing of it was on air: this answers something else with the same number
            mid = r["id"]
            rel["awaiting"] = False
            if rel_svc is not None:
                rel_svc.caps.learned(cs)
            if result == 2:
                if rel_svc is not None:
                    rel_svc.counters["rejected"] += 1
                self.counters["failed"] += 1
                self.db.update("messages", "id", mid, {"error": "rejected by the station"})
                self._set(mid, FAILED, f"{cs} rejected the message (receipt result 2); it is never repeated",
                          evidence={"reliable": rel, "delivery": "rejected", "ack_from": cs, "ack_result": 2})
                return "rejected"
            if rel_svc is not None:
                rel_svc.counters["receipts_duplicate" if result == 1 else "receipts"] += 1
            late = r["state"] == DELIVERY_UNKNOWN
            self.sched.cancel(mid)             # a repeat that is queued but not on the air is withdrawn
            self._set(mid, ACKNOWLEDGED, f"acknowledged by {cs}" + (" (duplicate: already shown there)" if result == 1 else "")
                      + (" (late)" if late else ""),
                      evidence={"reliable": rel, "delivery": "receipt_received", "ack_from": cs, "ack_result": result,
                                "ack_after_transmissions": rel.get("tx", 0)}, via_receipt=True)
            return "acknowledged"
        # no such message, or it is already final: a repeated receipt is harmless
        return self._ignored("no_match")

    def _ignored(self, why: str) -> str:
        if self.reliable is not None:
            self.reliable.counters["ack_ignored"] += 1
        return f"ignored:{why}"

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
        await stop_task(t)

    def kick(self) -> None:
        self._wake.set()

    async def _run(self) -> None:
        while True:
            await wait_event(self._wake, 1.0)
            self._wake.clear()
            try:
                await self.process()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                self.bus.publish("log", {"level": "error", "kind": "messages", "message": repr(e)})

    def _reliable_pump(self, now: float) -> None:
        """The ONLY place that repeats a text for lack of a receipt. A message is repeated at most ``max`` transmissions, with
        the same wire id, only by the owner recorded at its first transmission, and only while that is still the backend's
        owner; the "awaiting" flag is cleared before the repeat is queued, so one expired window yields one repeat."""
        svc = self.reliable
        if svc is None:
            return
        for r in self.db.all("SELECT * FROM messages WHERE direction='out' AND state=?", (TRANSMITTED,)):
            ev = _ev(r)
            rel = ev.get("reliable")
            if not isinstance(rel, dict) or not rel.get("awaiting") or (rel.get("due_at") or 0) > now:
                continue
            mid, tx = r["id"], int(rel.get("tx", 0))
            rel["awaiting"] = False
            owner_ok = rel.get("owner") == "gateway" and svc.owner() == "gateway"
            # G-5c: the Gateway owned the retries and lost the ability for a moment (cable out, authorization, role). The
            # window is not used up: the repeat is held for at most REPEAT_HOLD_S and goes out, with the same wire id, only if the
            # same owner is back and the message is still alive. Receipt evidence may arrive meanwhile (the radio's own record).
            if (not owner_ok and rel.get("retries") and rel.get("owner") == "gateway" and tx < int(rel.get("max", 1))
                    and (r["expires_at"] is None or now < r["expires_at"])):
                hold_from = rel.setdefault("hold_since", now)
                if now - hold_from < REPEAT_HOLD_S:
                    rel["awaiting"], rel["due_at"] = True, now + 1.0
                    self.db.update("messages", "id", mid, {"evidence": json.dumps({**_ev(r), "reliable": rel})})
                    svc.counters["repeat_held"] = svc.counters.get("repeat_held", 0) + 1
                    continue
                svc.counters["retry_blocked_owner"] += 1
                svc.counters["missed"] += 1
                svc.caps.missed(r["station_id"])
                self._set(mid, DELIVERY_UNKNOWN, f"no receipt; the Gateway could not repeat for {REPEAT_HOLD_S:g} s (link, authorization or "
                          "role); it may have been delivered, nothing is repeated now",
                          evidence={"reliable": rel, "delivery": "receipt_unknown", "repeat_held_s": round(now - hold_from, 1)})
                continue
            if rel.get("retries") and not owner_ok:
                svc.counters["retry_blocked_owner"] += 1
            if rel.get("retries") and owner_ok and tx < int(rel.get("max", 1)) and (r["expires_at"] is None
                                                                                   or now < r["expires_at"]):
                rel.pop("hold_since", None)
                self.db.update("messages", "id", mid, {"attempts": 0, "next_attempt_at": None, "error": ""})
                svc.counters["retries"] += 1
                self._set(mid, QUEUED, f"no receipt after transmission {tx}: repeat {tx + 1} of {rel['max']} "
                                       f"(same wire id {rel['wire_id']})", evidence={"reliable": rel, "delivery": "retry_due"})
                self._wake.set()
                continue
            if rel.get("probe"):
                why = "no receipt to the probe: the station is not known to acknowledge; the text is not repeated"
            elif not rel.get("retries"):
                why = f"no receipt; the {rel.get('owner')} owns the retries, the gateway does not repeat"
            elif not owner_ok:
                why = "no receipt; the retry owner changed, the gateway does not repeat"
            else:
                why = f"no receipt after {tx} transmissions (limit {rel.get('max')}) or the message expired"
            svc.counters["missed"] += 1
            svc.caps.missed(r["station_id"])
            self._note(mid, why, {"reliable": rel, "delivery": "receipt_missing"})

    def _note(self, mid: str, detail: str, evidence: dict) -> None:
        """Record evidence and a log line without a state change (so no outcome hook fires again)."""
        m = self.db.one("SELECT evidence, state FROM messages WHERE id=?", (mid,))
        if m is None:
            return
        ev = json.loads(m["evidence"] or "{}")
        ev.update(evidence)
        self.db.update("messages", "id", mid, {"evidence": json.dumps(ev), "updated_at": _now()})
        self._log(mid, m["state"], detail)
        self.bus.publish("message.state", {"id": mid, "state": m["state"], "detail": detail, "message": self.get(mid)})

    def _expiry_note(self, mid: str) -> str:
        m = self.db.one("SELECT evidence, attempts FROM messages WHERE id=?", (mid,))
        ev = json.loads(m["evidence"] or "{}") if m else {}
        n = int(ev.get("deferrals", 0))
        return (f" (never transmitted: {n} deferral(s), last: {ev.get('last_deferral')})" if n and not m["attempts"] else "")

    async def process(self) -> None:
        now = _now()
        self._reliable_pump(now)
        for r in self.db.all("SELECT id FROM messages WHERE state=? AND expires_at < ?", (QUEUED, now)):
            self._set(r["id"], EXPIRED, "time to live passed" + self._expiry_note(r["id"]))
            self.counters["expired"] += 1
        rows = self.db.all("SELECT * FROM messages WHERE direction='out' AND state=? AND held=0 "
                           "AND (next_attempt_at IS NULL OR next_attempt_at <= ?) ORDER BY priority, created_at "
                           "LIMIT 5", (QUEUED, now))
        for m in rows:
            if not self.stations.tx_allowed(m["station_id"]):
                self._fail(m["id"], f"station_blocked: transmission to {m['station_id']} was disabled while this waited")
                continue
            d = self.sched.check(channel=True)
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

    def _plan_reliable(self, m: dict) -> dict | None:
        """The reliable record of this message (decided once, at its first transmission), or None for a plain SMS."""
        svc = self.reliable
        if svc is None or not svc.enabled or m["station_id"] == "@ALL":
            return None
        rel = _ev(m).get("reliable")
        if isinstance(rel, dict):
            return rel
        p = svc.plan(m["station_id"], m["text"])
        if p.mode != VD_ACK:
            # "unsupported": reliable messaging is on but this radio path cannot carry it (plain SMS, honestly labelled)
            self._note(m["id"], p.reason, {"delivery": "unsupported" if p.reason == REASON_BACKEND else "not_applicable",
                                           "delivery_reason": p.reason + (f" ({svc.owner_reason()})" if p.reason == REASON_BACKEND
                                                                           and svc.owner_reason() else "")})
            return None
        rel = svc.start(m["station_id"], p)
        self._note(m["id"], f"reliable: {p.reason} (wire id {rel['wire_id']}, owner {p.owner})",
                   {"reliable": rel, "delivery": "awaiting_receipt"})
        return rel

    async def _send(self, m: dict) -> None:
        mid = m["id"]
        rel = self._plan_reliable(m)
        if rel is not None and int(rel.get("tx", 0)) > 0 and not (
                rel.get("retries") and rel.get("owner") == "gateway" and self.reliable.owner() == "gateway"):
            self._fail(mid, "not repeated: the gateway is not the retry owner")          # single-owner guard
            return
        attempts = m["attempts"] + 1
        self.db.update("messages", "id", mid, {"attempts": attempts, "error": ""})
        self._set(mid, TRANSMITTING, f"attempt {attempts}" + (f", transmission {rel['tx'] + 1} of {rel['max']}, wire id "
                                                                f"{rel['wire_id']}" if rel else ""))
        frame = TxFrame("text", self.cfg.gateway.callsign, m["station_id"], text=m["text"], ref=mid,
                        accepted_at=m.get("created_at") or 0.0)
        if rel is not None:
            frame.vd_id, frame.ackreq, frame.attempt = rel["wire_id"], True, int(rel["tx"]) + 1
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
                cur = self.db.one("SELECT state FROM messages WHERE id=?", (mid,))
                if cur and cur["state"] == TRANSMITTING:
                    self.db.update("messages", "id", mid, {"attempts": attempts - 1})
                    self._set(mid, CANCELLED, "cancelled before the radio transmitted anything of it")
            elif e.code == "channel_busy":
                self._defer_busy(mid, attempts, f"{e.code}: {e.detail}")
            else:
                self._retry_or_fail(mid, attempts, m["max_attempts"], f"{e.code}: {e.detail}")
            return
        if res.ok:
            self.counters["transmitted"] += 1
            ev = {"transmitted": res.evidence, "airtime_s": round(res.airtime_s, 3), "tx_started": res.started_at,
                  "tx_ended": res.ended_at, "simulated": res.simulated}
            if rel is not None:
                rel["tx"] = int(rel["tx"]) + 1
                rel["awaiting"] = True
                rel["due_at"] = (res.ended_at or _now()) + self.reliable.window_s(rel["tx"])
                ev.update({"reliable": rel, "delivery": "awaiting_receipt"})
            cur = self.db.one("SELECT state FROM messages WHERE id=?", (mid,))
            if cur and cur["state"] == ACKNOWLEDGED:
                # the repeat WAS on the air: the count of real transmissions must include it (the receipt answered the earlier copy)
                extra = {"transmitted": res.evidence}
                if rel is not None:
                    cur_ev = json.loads(self.db.one("SELECT evidence FROM messages WHERE id=?", (mid,))["evidence"] or "{}")
                    r2 = dict(cur_ev.get("reliable") or rel)
                    r2["tx"], r2["awaiting"] = max(int(r2.get("tx", 0)), int(rel["tx"])), False
                    extra["reliable"] = r2
                    extra["transmissions_after_receipt"] = int(cur_ev.get("transmissions_after_receipt", 0)) + 1
                self._note(mid, "transmission finished after the receipt had arrived", extra)
            else:
                self._set(mid, TRANSMITTED, res.detail, evidence=ev)
        elif res.ambiguous:
            self._unknown(mid, rel, res.detail)
        else:
            self._retry_or_fail(mid, attempts, m["max_attempts"], res.detail)

    def _unknown(self, mid: str, rel: dict | None, why: str) -> None:
        """The radio had the frame and nobody knows whether it went out: DELIVERY_UNKNOWN, never repeated here. A late
        receipt still acknowledges it; an operator may retry or confirm it."""
        cur = self.db.one("SELECT state FROM messages WHERE id=?", (mid,))
        if not cur or cur["state"] != TRANSMITTING:
            return
        evidence: dict = {"delivery_unknown": "transmission"}
        if rel is not None:
            rel["tx"], rel["awaiting"] = int(rel["tx"]) + 1, False
            evidence.update({"reliable": rel, "delivery": "receipt_unknown"})
        self.db.update("messages", "id", mid, {"error": why})
        self._set(mid, DELIVERY_UNKNOWN, f"outcome unknown, it may have gone out; not repeated: {why}", evidence=evidence)

    def taken_back(self, mid: str, why: str) -> None:
        """A stop took a message back from the radio that counted as handed over (firmware that does not report a packet's end)."""
        cur = self.db.one("SELECT state FROM messages WHERE id=?", (mid,))
        if cur and cur["state"] == TRANSMITTED:
            self.db.update("messages", "id", mid, {"error": why})
            self._set(mid, DELIVERY_UNKNOWN, f"stopped: {why}", evidence={"delivery_unknown": "transmission", "taken_back": True})

    def _defer_busy(self, mid: str, attempts: int, why: str) -> None:
        """The channel stayed busy, so NOTHING was transmitted: this is a scheduler deferral, not an on-air attempt. ``attempts``
        (and a reliable message's transmission count) stay as they were; the message waits (bounded backoff) and ends EXPIRED when
        its time to live passes. Four things are kept apart: ``attempts`` = real on-air attempts, ``deferrals`` = scheduler
        retries that never keyed, ``expires_at`` = the message TTL, and the failure reason."""
        m = self.db.one("SELECT evidence FROM messages WHERE id=?", (mid,))
        ev = json.loads(m["evidence"] or "{}") if m else {}
        n = int(ev.get("deferrals", 0)) + 1
        back = min(30.0, self.cfg.messaging.retry_backoff_s * (2 ** min(n - 1, 5)))
        self.counters["busy_deferrals"] = self.counters.get("busy_deferrals", 0) + 1
        self.db.update("messages", "id", mid, {"attempts": attempts - 1, "next_attempt_at": _now() + back, "error": why})
        self._set(mid, QUEUED, f"deferred {n}x, not transmitted (no attempt used), next try in {back:.0f} s: {why}",
                  evidence={"deferrals": n, "last_deferral": why})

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
    def _set(self, mid: str, state: str, detail: str = "", evidence: dict | None = None, *,
             via_receipt: bool = False) -> None:
        m = self.db.one("SELECT state, evidence FROM messages WHERE id=?", (mid,))
        if m is None:
            return
        # via_receipt: a receipt for a text whose repeat is queued (QUEUED -> ACKNOWLEDGED) is the one extra edge, and only
        # for acknowledged_wire(); every other caller still gets the strict machine
        ok_edge = via_receipt and m["state"] == QUEUED and state == ACKNOWLEDGED
        if state != m["state"] and not ok_edge and state not in TRANSITIONS.get(m["state"], set()):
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
                except Exception as e:  # noqa: BLE001 - never breaks reception; only the type is logged
                    self.bus.publish("log", {"level": "error", "kind": "forwarding", "message": type(e).__name__})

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
             limit: int = 100, since: float | None = None, most: int = 500) -> list[dict]:
        sql, args = ["SELECT * FROM messages WHERE 1=1"], []
        if since:
            sql.append("AND created_at >= ?")
            args.append(since)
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
        args.append(max(1, min(limit, most)))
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


def _ev(r: dict) -> dict:
    try:
        v = json.loads(r.get("evidence") or "{}")
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def _row(r: dict) -> dict:
    d = dict(r)
    try:
        d["evidence"] = json.loads(d.get("evidence") or "{}")
    except ValueError:
        d["evidence"] = {}
    d["held"] = bool(d.get("held"))
    d["simulated"] = bool(d.get("simulated"))
    return d
