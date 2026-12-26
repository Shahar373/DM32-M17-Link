# SPDX-License-Identifier: MIT
"""GatewayCore: the message model, the router, store-and-forward and the pump thread (docs/phase10/GATEWAY.md).

Message states (outbound):
    CREATED -> QUEUED -> [WAITING_FOR_RADIO] -> WAITING_FOR_AUTHORIZATION -> SUBMITTED -> TRANSMITTING -> SENT
    -> [AWAITING_ACK -> DELIVERED];  any non-final state -> FAILED | EXPIRED | CANCELLED
Inbound messages are recorded as RECEIVED.

Evidence, never inference (the timestamps are set only by what the named component reported):
    accepted by the gateway   created_at / queued_at        the row exists, validated
    submitted to the SDK      submitted_at                  Messenger.submit() returned
    accepted by the radio     radio_accepted_at             the SDK handed the packet to the radio (Messenger SENDING)
    completed by the radio    sent_at                       the radio's tx_bursts advanced (Messenger SENT)
    confirmed by the receiver delivered_at + a receipt row  a VD ACK from that station for that wire id
Telegram: SENT means the Bot API accepted the message; Telegram gives no delivery receipt, so it never becomes DELIVERED.
UNCERTAIN (Phase 16, IR-1): a Telegram send that was under way when the gateway stopped, or whose request may have
reached Telegram before the connection failed. It may or may not have arrived. It is never sent again automatically:
an operator re-sends it (retry), confirms it arrived (confirm-sent) or dismisses it (cancel). No exactly-once claim
is made: Telegram's Bot API has no idempotency key, so a re-send can duplicate a message that did arrive.

Authorization (TX_AUTHORIZATION.md, RASPBERRY_PI_GATEWAY.md): content in the queue is not permission to transmit.
A message to the radio needs (1) an authorization recorded here, by a person (dashboard or Telegram admin) unless the
configuration is `simulated-auto` with the simulated radio, and (2) the radio's own Host TX arming, which only its
operator can give on the keypad. Authorizations do not survive a restart.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import traceback
from typing import Callable

from m17link import location_policy
from m17link.location_policy import LocationPolicy, withhold
from . import db as D
from .config import Config
from .events import EventBus
from .radio import RadioAdapter, make_transport_factory

CREATED, QUEUED, WAITING_FOR_RADIO, WAITING_FOR_AUTHORIZATION = ("CREATED", "QUEUED", "WAITING_FOR_RADIO",
                                                                 "WAITING_FOR_AUTHORIZATION")
SUBMITTED, TRANSMITTING, SENT, AWAITING_ACK, DELIVERED = "SUBMITTED", "TRANSMITTING", "SENT", "AWAITING_ACK", \
    "DELIVERED"
FAILED, EXPIRED, CANCELLED, RECEIVED = "FAILED", "EXPIRED", "CANCELLED", "RECEIVED"
UNCERTAIN = "UNCERTAIN"
STATES = [CREATED, QUEUED, WAITING_FOR_RADIO, WAITING_FOR_AUTHORIZATION, SUBMITTED, TRANSMITTING, SENT, AWAITING_ACK,
          DELIVERED, FAILED, EXPIRED, CANCELLED, RECEIVED, UNCERTAIN]
FINAL = {SENT, DELIVERED, FAILED, EXPIRED, CANCELLED, RECEIVED}
PENDING_RADIO = (QUEUED, WAITING_FOR_RADIO, WAITING_FOR_AUTHORIZATION)
IN_FLIGHT = (SUBMITTED, TRANSMITTING)
CHANNELS = ("radio", "telegram", "web", "studio", "system")

# allowed transitions: anything else is a bug and is refused
TRANSITIONS = {
    CREATED: {QUEUED, FAILED, CANCELLED},
    QUEUED: {WAITING_FOR_RADIO, WAITING_FOR_AUTHORIZATION, SUBMITTED, FAILED, EXPIRED, CANCELLED, QUEUED},
    WAITING_FOR_RADIO: {WAITING_FOR_AUTHORIZATION, SUBMITTED, QUEUED, EXPIRED, CANCELLED, FAILED},
    WAITING_FOR_AUTHORIZATION: {SUBMITTED, WAITING_FOR_RADIO, QUEUED, EXPIRED, CANCELLED, FAILED},
    SUBMITTED: {TRANSMITTING, SENT, FAILED, CANCELLED, WAITING_FOR_AUTHORIZATION, QUEUED, UNCERTAIN},
    TRANSMITTING: {SENT, AWAITING_ACK, FAILED, WAITING_FOR_AUTHORIZATION, UNCERTAIN},
    # only an operator moves it on: re-send (QUEUED), confirmed (SENT) or dismissed (CANCELLED)
    UNCERTAIN: {QUEUED, SENT, CANCELLED},
    SENT: {AWAITING_ACK, DELIVERED, QUEUED},
    AWAITING_ACK: {DELIVERED, SENT, QUEUED},
    FAILED: {QUEUED},
    EXPIRED: {QUEUED},
    CANCELLED: {QUEUED},
    DELIVERED: set(),
    RECEIVED: set(),
}


VALIDATION_CODES = {"too_long", "bad_callsign", "empty", "invalid_text"}



def _iso_utc(t: float) -> str:
    """A wall-clock time (time.time()) in the database's UTC format."""
    import datetime as _dt
    return _dt.datetime.fromtimestamp(t, _dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

class GatewayError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message: str, code: str | None = None, status: int | None = None):
        super().__init__(message)
        if code:
            self.code = code
        if status:
            self.status = status
        elif code in VALIDATION_CODES:
            self.status = 422


class QueueFull(GatewayError):
    status = 429
    code = "queue_full"


class NotFound(GatewayError):
    status = 404
    code = "not_found"


class Conflict(GatewayError):
    status = 409
    code = "conflict"


def text_bytes(s: str) -> int:
    return len(s.encode("utf-8"))


class GatewayCore:
    def __init__(self, cfg: Config, sim_world=None, db_path: str | None = None, start_radio: bool = True):
        self.cfg = cfg
        self.started = time.time()
        os.makedirs(cfg.gateway.data_dir, exist_ok=True)
        self.db = D.Database(db_path or os.path.join(cfg.gateway.data_dir, "gateway.sqlite3"))
        self.bus = EventBus()
        self.lock = threading.RLock()
        self.sim = sim_world
        self._owns_sim = sim_world is None      # a world passed in belongs to the caller (it outlives restarts)
        self.simulated = cfg.simulated
        if self.simulated and self.sim is None:
            from .simworld import SimWorld
            self.sim = SimWorld(cfg.gateway.callsign, cfg.simulation.stations, seed=cfg.simulation.seed,
                                gateway_operator_auto=cfg.authorization.mode == "simulated-auto")
        factory, desc = make_transport_factory(cfg, cfg.gateway.data_dir, self.sim)
        self.radio = RadioAdapter(cfg.gateway.callsign, factory, simulated=self.simulated,
                                  status_interval=cfg.radio.status_interval_s,
                                  reconnect_backoff=cfg.radio.reconnect_backoff_s, info_timeout=cfg.radio.info_timeout_s,
                                  describe=desc)
        self.channels: dict[str, object] = {}       # name -> service with deliver(msg) (telegram)
        self.services: list[object] = []            # objects with process() called by the pump
        self._sdk_map: dict[int, str] = {}          # SDK local id -> message id
        self._arm_asked: set[str] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._next_expire = 0.0
        self._next_telemetry = 0.0
        self.location_policy = location_policy.load(cfg.gateway.data_dir, default=LocationPolicy(
            cfg.location.local_display is True, cfg.location.store_history is True, False, cfg.location.export_coordinates is True))
        self._positions: dict[str, dict] = {}        # storing off: the newest position of each station, gone after a restart
        self._next_retention = 0.0
        self._last_radio: dict = {}
        self.loop_errors = 0
        self.last_loop_error = ""
        self.pump_ms_max = 0.0
        self.counters = {"accepted": 0, "duplicates": 0, "rejected": 0, "loops_blocked": 0, "expired": 0}
        self.monitor = None
        self._wire_saved = 0
        self._recover()
        self.radio.next_wire = int(self.db.get_setting("radio.next_wire", 1))
        self.radio.on("message_in", self._on_radio_message)
        self.radio.on("message_state", self._on_sdk_state)
        self.radio.on("station", self._on_station)
        self.radio.on("connection", self._on_radio_connection)
        self.radio.on("info", self._on_radio_info)
        self.radio.on("restart", lambda: self._radio_event("restart", {"detail": "radio counters reset"}))
        if start_radio:
            with self.lock:
                self.radio.start()

    # ---- start-up ---------------------------------------------------------------------------------------------
    def _recover(self) -> None:
        """After a stop or a crash: nothing that waited for the radio keeps its authorization, and what was handed to
        the SDK but not reported back is not known to have gone out: it waits for a new authorization."""
        now = D.utcnow()
        with self.db.tx() as c:
            rows = c.execute("SELECT id, state, correlation_id FROM messages WHERE dst_channel = 'radio' AND state IN "
                             "(?,?,?,?,?)", (*PENDING_RADIO, *IN_FLIGHT)).fetchall()
            for r in rows:
                detail = ("interrupted by a gateway restart before the radio reported it: check the radio, then "
                          "authorize again" if r["state"] in IN_FLIGHT else "gateway restarted: authorize again")
                c.execute("UPDATE messages SET state = ?, detail = ?, authorized_by = NULL, authorized_at = NULL, "
                          "sdk_local = NULL, updated_at = ? WHERE id = ?",
                          (WAITING_FOR_AUTHORIZATION if r["state"] in IN_FLIGHT else r["state"], detail, now, r["id"]))
            # IR-1: Telegram sends that were in flight may have been accepted before the stop. They are not sent again
            # automatically (that could duplicate them in Telegram): UNCERTAIN until an operator decides
            tg = c.execute("SELECT id, correlation_id FROM messages WHERE dst_channel = 'telegram' AND state IN (?,?)",
                           (SUBMITTED, TRANSMITTING)).fetchall()
            for r in tg:
                c.execute("UPDATE messages SET state = ?, detail = ?, updated_at = ? WHERE id = ?",
                          (UNCERTAIN, "the gateway stopped during the send: it may or may not have reached Telegram. "
                           "Not sent again automatically: re-send, confirm or dismiss it", now, r["id"]))
                c.execute("DELETE FROM message_queue WHERE message_id = ?", (r["id"],))
                self._audit(c, "system", "message.uncertain", r["id"], {"reason": "restart"}, r["correlation_id"])
            # whatever waits again must be in the queue table (an in-flight message had left it)
            c.execute("INSERT OR IGNORE INTO message_queue (message_id, channel, priority, enqueued_at) SELECT id, "
                      "dst_channel, priority, ? FROM messages WHERE direction = 'out' AND state IN (?,?,?)",
                      (now, *PENDING_RADIO))
        if rows:
            self.db.system_event("warning", "recovery", f"{len(rows)} radio message(s) need a new authorization",
                                 {"ids": [r["id"] for r in rows]})
        if tg:
            self.db.system_event("warning", "recovery", f"{len(tg)} Telegram message(s) may or may not have been "
                                 "delivered: they need an operator's decision", {"ids": [r["id"] for r in tg]})
        self.db.system_event("info", "start", "gateway started", {"simulated": self.simulated,
                                                                   "schema": self.db.version()})

    # ---- the pump ---------------------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is None:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="gateway-pump", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None
        with self.lock:
            self._save_wire()
            self.radio.stop()
            for s in self.services:
                close = getattr(s, "close", None)
                if close:
                    try:
                        close()
                    except Exception:  # noqa: BLE001
                        pass
            if self.sim is not None and self._owns_sim:
                self.sim.close()
            self.db.system_event("info", "stop", "gateway stopped")
            self.db.close()

    def _run(self) -> None:
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                self.step()
            except Exception as e:  # noqa: BLE001  the pump must survive any one failure, but say so
                self.loop_errors += 1
                self.last_loop_error = f"{type(e).__name__}: {e}"
                if self.loop_errors < 20 or self.loop_errors % 100 == 0:
                    self.db.system_event("error", "pump", self.last_loop_error,
                                         {"trace": traceback.format_exc()[-2000:]})
            dt_ms = (time.monotonic() - t0) * 1000
            self.pump_ms_max = max(self.pump_ms_max, dt_ms)
            self._stop.wait(0.02)

    def step(self) -> None:
        """One pass: the simulation (if any), the radio, every service, the radio queue, timers."""
        with self.lock:
            if self.sim is not None:
                self.sim.tick()
            self.radio.process()
            self._watch_radio()
            for s in self.services:
                s.process()
            self._dispatch_radio()
            now = time.monotonic()
            if now >= self._next_expire:
                self._next_expire = now + 1.0
                self._expire()
                self._ack_timeouts()
                self._save_wire()
                self._trim_maps()
            if self.monitor is not None and now >= self._next_telemetry:
                self._next_telemetry = now + self.cfg.retention.telemetry_interval_s
                self._telemetry()
            if now >= self._next_retention:
                self._next_retention = now + 3600
                self.retention()

    # ---- creating messages ------------------------------------------------------------------------------------
    def submit_message(self, src_channel: str, src_ref: str, dst_channel: str, dst_ref: str, text: str, *,
                       actor: str, idempotency_key: str | None = None, receipt: bool | None = None,
                       priority: int = 0, ttl_s: int | None = None, kind: str = "text",
                       parent_id: str | None = None, correlation_id: str | None = None, hops: int = 0,
                       payload_ref: str | None = None, prefix_tag: bool = True) -> tuple[dict, bool]:
        """Accept a message for delivery. Returns (message, created). An idempotency key seen before for the same
        source returns the earlier message and creates nothing."""
        if src_channel not in CHANNELS or dst_channel not in CHANNELS:
            raise GatewayError("unknown channel")
        if hops > 1:
            self.counters["loops_blocked"] += 1
            raise GatewayError("routing loop: the message was already relayed once", "loop")
        if dst_channel == src_channel and src_channel != "web":
            self.counters["loops_blocked"] += 1
            raise GatewayError(f"no route from {src_channel} back to {src_channel}", "loop")
        text = (text or "").strip()
        if not text and kind == "text":
            raise GatewayError("empty text", "empty")
        if "\x00" in text:
            raise GatewayError("text contains a NUL character", "invalid_text")
        if dst_channel == "radio":
            from m17link.bearer import encode_callsign
            try:
                encode_callsign(dst_ref)
            except Exception:  # noqa: BLE001
                raise GatewayError(f"not a valid M17 callsign: {dst_ref!r}", "bad_callsign") from None
            dst_ref = dst_ref.strip().upper()
            if prefix_tag and src_channel in ("telegram", "studio") and kind == "text":
                text = f"{self.cfg.gateway.tag}/{src_ref[:12]}: {text}"
            n = text_bytes(text)
            if n > self.cfg.messages.max_text_bytes:
                raise GatewayError(f"too long for the radio: {n} bytes after the sender tag, "
                                   f"{self.cfg.messages.max_text_bytes} at most (nothing was cut)", "too_long")
        with self.lock:
            if idempotency_key:
                prev = self.db.one("SELECT * FROM messages WHERE src_channel = ? AND idempotency_key = ?",
                                   (src_channel, idempotency_key))
                if prev is not None:
                    self.counters["duplicates"] += 1
                    return prev, False
            if dst_channel == "radio":
                waiting = self.db.scalar("SELECT COUNT(*) FROM messages WHERE dst_channel = 'radio' AND state IN "
                                         "(?,?,?,?,?,?)", (CREATED, *PENDING_RADIO, *IN_FLIGHT))
                if waiting >= self.cfg.messages.queue_limit:
                    self.counters["rejected"] += 1
                    raise QueueFull(f"the radio queue is full ({waiting} waiting): try later")
                per = self.db.scalar("SELECT COUNT(*) FROM messages WHERE dst_channel = 'radio' AND dst_ref = ? AND "
                                     "state IN (?,?,?,?,?,?)", (dst_ref, CREATED, *PENDING_RADIO, *IN_FLIGHT))
                if per >= self.cfg.messages.per_destination_limit:
                    self.counters["rejected"] += 1
                    raise QueueFull(f"too many messages waiting for {dst_ref} ({per})")
            now = D.utcnow()
            mid = D.new_id()
            ttl = self.cfg.messages.default_ttl_s if ttl_s is None else max(1, int(ttl_s))
            if receipt is None:
                receipt = self.cfg.messages.receipt and dst_channel == "radio"
            row = {"id": mid, "correlation_id": correlation_id or mid, "parent_id": parent_id,
                   "idempotency_key": idempotency_key, "direction": "out", "kind": kind,
                   "src_channel": src_channel, "src_ref": str(src_ref), "dst_channel": dst_channel,
                   "dst_ref": str(dst_ref), "text": text, "payload_ref": payload_ref, "state": CREATED,
                   "priority": int(priority), "receipt": int(bool(receipt)), "hops": hops, "created_at": now,
                   "updated_at": now, "expires_at": D.utc_after(ttl), "simulated": int(self.simulated)}
            with self.db.tx() as c:
                c.execute(f"INSERT INTO messages ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                          tuple(row.values()))
                self._transition(c, row, QUEUED, "accepted by the gateway", stamp="queued_at")
                c.execute("INSERT INTO message_queue (message_id, channel, priority, enqueued_at) VALUES (?,?,?,?)",
                          (mid, dst_channel, int(priority), now))
                self._audit(c, actor, "message.create", mid, {"dst": f"{dst_channel}:{dst_ref}",
                                                              "bytes": text_bytes(text)}, row["correlation_id"])
            self.counters["accepted"] += 1
            msg = self.get_message(mid)
        self.bus.publish("message.queued", self._public(msg))
        self._queue_changed()
        return msg, True

    # ---- state ------------------------------------------------------------------------------------------------
    def _transition(self, c, msg: dict, new: str, detail: str = "", stamp: str | None = None, **extra) -> None:
        old = msg["state"]
        if new != old and new not in TRANSITIONS.get(old, set()):
            raise Conflict(f"a message that is {old} cannot become {new}")
        now = D.utcnow()
        sets = {"state": new, "detail": detail, "updated_at": now, **extra}
        if stamp:
            sets[stamp] = now
        if new in FINAL:
            sets["finished_at"] = now
        elif "finished_at" in msg and msg.get("finished_at"):
            sets["finished_at"] = None
        c.execute(f"UPDATE messages SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?",
                  (*sets.values(), msg["id"]))
        if new in FINAL or new in IN_FLIGHT or new in (AWAITING_ACK, UNCERTAIN):
            c.execute("DELETE FROM message_queue WHERE message_id = ?", (msg["id"],))
        elif new in PENDING_RADIO and old not in PENDING_RADIO and old != CREATED:
            # back to waiting (a failed send, a recovery): it belongs in the queue again
            c.execute("INSERT OR IGNORE INTO message_queue (message_id, channel, priority, enqueued_at) VALUES "
                      "(?,?,?,?)", (msg["id"], msg["dst_channel"], msg.get("priority") or 0, now))
        msg.update(sets)

    def _set_state(self, mid: str, new: str, detail: str = "", stamp: str | None = None, actor: str = "gateway",
                   event: str | None = None, **extra) -> dict | None:
        with self.lock:
            msg = self.get_message(mid)
            if msg is None:
                return None
            if msg["state"] == new and msg["detail"] == detail and not extra:
                return msg
            with self.db.tx() as c:
                self._transition(c, msg, new, detail, stamp, **extra)
                self._audit(c, actor, "message.state", mid, {"state": new, "detail": detail}, msg["correlation_id"])
        pub = self._public(msg)
        self.bus.publish("message.state", pub)
        if event:
            self.bus.publish(event, pub)
        if new in FINAL:
            self._finished(msg)
        return msg

    def _finished(self, msg: dict) -> None:
        if msg["kind"] == "receipt" and msg["state"] in (FAILED, EXPIRED, CANCELLED) and msg.get("sdk_local"):
            # the SDK keeps the receipt in its outbox until told otherwise: take it out (its outbox is bounded)
            try:
                self.radio.cancel(int(msg["sdk_local"]))
            except Exception:  # noqa: BLE001
                pass
            self._sdk_map.pop(int(msg["sdk_local"]), None)
        if msg["dst_channel"] == "radio" and msg["direction"] == "out" and msg["kind"] in ("text", "status"):
            col = "delivered" if msg["state"] == DELIVERED else "failed" if msg["state"] in (FAILED, EXPIRED) else None
            if col:
                self._contact_bump(msg["dst_ref"], col)
        if msg.get("parent_id") is None and msg["src_channel"] in ("telegram", "web", "studio"):
            for svc in self.channels.values():
                note = getattr(svc, "on_outcome", None)
                if note:
                    try:
                        note(msg)
                    except Exception:  # noqa: BLE001
                        pass
        self._queue_changed()

    def _audit(self, c, actor: str, action: str, target: str, data: dict, corr: str | None) -> None:
        c.execute("INSERT INTO audit_events (at, actor, action, target, data, correlation_id) VALUES (?,?,?,?,?,?)",
                  (D.utcnow(), actor, action, target, json.dumps(data, ensure_ascii=False), corr))

    # ---- operator actions -------------------------------------------------------------------------------------
    def authorize(self, mid: str, actor: str) -> dict:
        with self.lock:
            msg = self._need(mid)
            if msg["dst_channel"] != "radio":
                raise GatewayError("only messages to the radio need an authorization")
            if msg["state"] not in PENDING_RADIO:
                raise Conflict(f"the message is {msg['state']}: nothing to authorize")
            with self.db.tx() as c:
                c.execute("UPDATE messages SET authorized_by = ?, authorized_at = ?, updated_at = ? WHERE id = ?",
                          (actor, D.utcnow(), D.utcnow(), mid))
                self._audit(c, actor, "message.authorize", mid, {}, msg["correlation_id"])
            msg = self.get_message(mid)
        self.bus.publish("message.state", self._public(msg))
        return msg

    def cancel(self, mid: str, actor: str) -> dict:
        with self.lock:
            msg = self._need(mid)
            st = msg["state"]
            if st in FINAL or st == AWAITING_ACK:
                raise Conflict(f"the message is already {st}")
            if st == TRANSMITTING:
                raise Conflict("the radio is transmitting it: it cannot be called back")
            if st == SUBMITTED and msg.get("sdk_local"):
                if not self.radio.cancel(int(msg["sdk_local"])):
                    raise Conflict("the radio already took it: it cannot be called back")
            out = self._set_state(mid, CANCELLED, f"cancelled by {actor}", actor=actor)
        return out

    def confirm_sent(self, mid: str, actor: str) -> dict:
        """IR-1: an operator checked Telegram and the UNCERTAIN message did arrive."""
        with self.lock:
            msg = self._need(mid)
            if msg["state"] != UNCERTAIN:
                raise Conflict(f"only an uncertain message can be confirmed (this one is {msg['state']})")
            with self.db.tx() as c:
                self._transition(c, msg, SENT, f"confirmed as delivered by {actor} (not by Telegram)",
                                 stamp="sent_at")
                self._audit(c, actor, "message.confirm_sent", mid, {}, msg["correlation_id"])
            msg = self.get_message(mid)
        self.bus.publish("message.state", self._public(msg))
        return msg

    def retry(self, mid: str, actor: str) -> dict:
        """Manual retry: back to the queue with a fresh lifetime. A radio message needs a new authorization."""
        with self.lock:
            msg = self._need(mid)
            if msg["state"] not in (FAILED, EXPIRED, CANCELLED, UNCERTAIN) and not (msg["state"] == SENT and
                                                                                   msg["receipt"]):
                raise Conflict(f"only failed, expired, cancelled, uncertain or unconfirmed messages can be retried "
                               f"(this one is {msg['state']})")
            if msg["direction"] != "out":
                raise GatewayError("received messages are not retried")
            ttl = self.cfg.messages.default_ttl_s
            with self.db.tx() as c:
                self._transition(c, msg, QUEUED, f"retry requested by {actor}", stamp="queued_at",
                                 expires_at=D.utc_after(ttl), authorized_by=None, authorized_at=None, sdk_local=None)
                c.execute("INSERT OR REPLACE INTO message_queue (message_id, channel, priority, enqueued_at) "
                          "VALUES (?,?,?,?)", (mid, msg["dst_channel"], msg["priority"], D.utcnow()))
                self._audit(c, actor, "message.retry", mid, {}, msg["correlation_id"])
            msg = self.get_message(mid)
        self.bus.publish("message.queued", self._public(msg))
        self._queue_changed()
        return msg

    def request_arm(self, actor: str) -> bool:
        """Asks the radio to show its Host TX question. Never arms it; the operator answers on the radio."""
        with self.lock:
            ok = self.radio.request_arm()
            self.db.audit(actor, "radio.request_arm", "radio", {"already_armed": ok})
        return ok

    # ---- the radio queue (store and forward) -------------------------------------------------------------------
    def _dispatch_radio(self) -> None:
        if self.db.scalar("SELECT COUNT(*) FROM messages WHERE dst_channel = 'radio' AND state IN (?,?)",
                          IN_FLIGHT):
            return                               # one transmission at a time; the SDK reports the outcome
        rows = self.db.query(
            "SELECT m.* FROM message_queue q JOIN messages m ON m.id = q.message_id WHERE q.channel = 'radio' "
            "AND m.state IN (?,?,?) ORDER BY q.priority DESC, q.enqueued_at LIMIT 20", PENDING_RADIO)
        if not rows:
            return
        connected = self.radio.connected and not self.radio.stale
        auto = self.cfg.authorization.mode == "simulated-auto" and self.simulated
        for msg in rows:
            if not connected:
                if msg["state"] != WAITING_FOR_RADIO:
                    self._set_state(msg["id"], WAITING_FOR_RADIO, "the radio is not connected: the message waits")
                continue
            if not msg["authorized_by"]:
                if auto:
                    self.authorize(msg["id"], "simulation:auto")
                    msg = self.get_message(msg["id"])
                else:
                    want = "waiting for a person to authorize the transmission"
                    if msg["state"] != WAITING_FOR_AUTHORIZATION or msg["detail"] != want:
                        self._set_state(msg["id"], WAITING_FOR_AUTHORIZATION, want)
                    continue
            if self.radio.info.capabilities and not self.radio.info.capabilities & 8:   # CAP_TX_PACKET
                self._set_state(msg["id"], FAILED, "this radio image cannot transmit packets (receive-only)")
                continue
            if self.radio.tx_inhibit:
                want = "authorized; TX inhibit is on in the radio: only its operator can turn it off"
                if msg["detail"] != want:
                    self._set_state(msg["id"], WAITING_FOR_AUTHORIZATION, want)
                return
            if not self.radio.armed:
                want = "authorized; the radio's operator must confirm Host TX on the radio"
                if msg["state"] != WAITING_FOR_AUTHORIZATION or msg["detail"] != want:
                    self._set_state(msg["id"], WAITING_FOR_AUTHORIZATION, want)
                if (self.cfg.radio.request_arm or auto) and msg["id"] not in self._arm_asked:
                    self._arm_asked.add(msg["id"])
                    try:
                        self.radio.request_arm()
                    except Exception as e:  # noqa: BLE001
                        self.db.system_event("warning", "radio", f"arm request failed: {e}")
                return                            # the head of the queue waits; order is kept
            self._submit_to_sdk(msg)
            return

    def _submit_to_sdk(self, msg: dict) -> None:
        mid = msg["id"]
        # the state machine is asked first: a message that may not become SUBMITTED is never handed to the radio
        # (a refusal after the hand-over would leave it pending, and the next pass would transmit it again)
        if SUBMITTED not in TRANSITIONS.get(msg["state"], ()):
            self.db.system_event("error", "dispatch", f"not transmitted: a {msg['state']} message cannot be "
                                 "submitted", {"message_id": mid})
            if FAILED in TRANSITIONS.get(msg["state"], ()):
                self._set_state(mid, FAILED, f"internal: a {msg['state']} message cannot be submitted; "
                                "not transmitted", event="message.failed")
            return
        try:
            if msg["kind"] == "receipt" and msg.get("sdk_local"):
                self.radio.submit_existing(int(msg["sdk_local"]))
                local = int(msg["sdk_local"])
            else:
                local = self.radio.compose_and_submit(msg["dst_ref"], msg["text"], bool(msg["receipt"]))
        except Exception as e:  # noqa: BLE001  the SDK refused it (not connected, outbox full, invalid)
            self._set_state(mid, FAILED, f"the SDK refused it: {e}", event="message.failed")
            return
        hm = self.radio.find(local)
        self._sdk_map[local] = mid
        with self.lock:
            with self.db.tx() as c:
                n = (msg["attempts"] or 0) + 1
                c.execute("INSERT INTO message_attempts (message_id, n, started_at) VALUES (?,?,?)",
                          (mid, n, D.utcnow()))
                c.execute("UPDATE messages SET attempts = ? WHERE id = ?", (n, mid))
        self._set_state(mid, SUBMITTED, "handed to the SDK; the radio sends one transmission at a time",
                        stamp="submitted_at", event="message.submitted", sdk_local=local,
                        wire_id=hm.wire_id if hm else None)

    def _on_sdk_state(self, hm) -> None:
        if hm.direction != "out":
            return
        mid = self._sdk_map.get(hm.local)
        if mid is None:
            if hm.kind == "receipt" and hm.state.value == "queued":
                self._owe_receipt(hm)
            return
        st = hm.state.value
        msg = self.get_message(mid)
        if msg is None:
            return
        if st == "sending" and msg["state"] == SUBMITTED:
            self._set_state(mid, TRANSMITTING, "handed to the radio", stamp="radio_accepted_at")
        elif st == "sent" and msg["state"] in (SUBMITTED, TRANSMITTING):
            if msg["state"] == SUBMITTED:
                self._set_state(mid, TRANSMITTING, "handed to the radio", stamp="radio_accepted_at")
            self._end_attempt(mid, "sent", "the radio reported the transmission (tx_bursts advanced)")
            if msg["receipt"]:
                self._set_state(mid, SENT, "the radio reported the transmission", stamp="sent_at")
                self._set_state(mid, AWAITING_ACK, "sent; waiting for the station's receipt")
            else:
                self._set_state(mid, SENT, "the radio reported the transmission; no receipt was requested",
                                stamp="sent_at")
                self._sdk_map.pop(hm.local, None)      # final: nothing more will come for it
        elif st == "delivered" and msg["state"] in (SENT, AWAITING_ACK, TRANSMITTING, SUBMITTED):
            with self.db.tx() as c:
                c.execute("INSERT INTO delivery_receipts (message_id, kind, evidence, at) VALUES (?,?,?,?)",
                          (mid, "vd-ack", json.dumps({"from": hm.peer, "wire_id": hm.wire_id}), D.utcnow()))
            if msg["state"] in (SUBMITTED, TRANSMITTING):
                self._set_state(mid, SENT, "the radio reported the transmission", stamp="sent_at")
            if self.get_message(mid)["state"] == SENT:
                self._set_state(mid, AWAITING_ACK, "sent; waiting for the station's receipt")
            self._set_state(mid, DELIVERED, f"receipt from {hm.peer} for wire id {hm.wire_id}", stamp="delivered_at",
                            event="message.delivered")
            self._sdk_map.pop(hm.local, None)
        elif st == "failed" and msg["state"] in (SUBMITTED, TRANSMITTING):
            self._end_attempt(mid, "failed", hm.error)
            self._set_state(mid, FAILED, hm.error or "the radio refused it", event="message.failed")
            self._sdk_map.pop(hm.local, None)
        elif st == "cancelled" and msg["state"] in (SUBMITTED,):
            self._set_state(mid, CANCELLED, "cancelled before the radio took it")
            self._sdk_map.pop(hm.local, None)

    def _trim_maps(self) -> None:
        """Bounded memory for a gateway that runs for months: the SDK id map keeps only what the SDK still
        remembers (a late receipt can then still find its message), and finished messages leave the arm set."""
        if len(self._sdk_map) > 1200:
            known = self.radio.known_locals()
            for local in [x for x in self._sdk_map if x not in known]:
                del self._sdk_map[local]
        if len(self._arm_asked) > 200:
            keep = {r["id"] for r in self.db.query("SELECT id FROM messages WHERE dst_channel = 'radio' AND state IN "
                                                   "(?,?,?)", PENDING_RADIO)}
            self._arm_asked &= keep

    def _end_attempt(self, mid: str, result: str, detail: str) -> None:
        self.db.execute("UPDATE message_attempts SET ended_at = ?, result = ?, detail = ? WHERE id = (SELECT MAX(id) "
                        "FROM message_attempts WHERE message_id = ?)", (D.utcnow(), result, detail, mid))

    def _owe_receipt(self, hm) -> None:
        """The SDK queued a receipt another station asked for. It is a transmission too: it waits for authorization
        like any other; unauthorized, it expires after 10 minutes and the SDK drops it."""
        msg, _ = self.submit_message("system", "receipts", "radio", hm.peer, hm.text, actor="gateway",
                                     kind="receipt", receipt=False, priority=1, prefix_tag=False, ttl_s=600)
        with self.db.tx() as c:
            c.execute("UPDATE messages SET sdk_local = ? WHERE id = ?", (hm.local, msg["id"]))
        self._sdk_map[hm.local] = msg["id"]

    def _ack_timeouts(self) -> None:
        limit = 300
        rows = self.db.query("SELECT id FROM messages WHERE state = ? AND sent_at < ?",
                             (AWAITING_ACK, D.utc_before(limit)))
        for r in rows:
            self._set_state(r["id"], SENT, f"no receipt within {limit} s: sent, delivery not confirmed")

    def _expire(self) -> None:
        now = D.utcnow()
        rows = self.db.query("SELECT id, state FROM messages WHERE state IN (?,?,?,?) AND expires_at < ?",
                             (CREATED, *PENDING_RADIO, now))
        for r in rows:
            self.counters["expired"] += 1
            self._set_state(r["id"], EXPIRED, "its lifetime ended before it could be sent", event="message.failed")

    # ---- radio events -----------------------------------------------------------------------------------------
    def _on_radio_message(self, hm) -> None:
        sim = int(self.simulated)
        src = hm.peer
        text = hm.text
        # duplicate suppression above the SDK's own (which keys on the wire id within its window): the same text from
        # the same station with the same wire id inside dedup_window_s is one message
        # SMS carry no id (wire_id 0): two equal SMS are two messages, so they are not deduplicated here
        key = hashlib.sha256(f"radio|{src}|{hm.wire_id}|{text}".encode()).hexdigest()[:32] if hm.wire_id else None
        dup = self.db.one("SELECT id FROM messages WHERE dedup_key = ? AND created_at > ?",
                          (key, D.utc_before(self.cfg.messages.dedup_window_s))) if key else None
        if dup is not None:
            self.counters["duplicates"] += 1
            self.db.insert("radio_events", {"at": D.utcnow(), "kind": "duplicate",
                                            "data": json.dumps({"from": src, "wire_id": hm.wire_id})})
            return
        now = D.utcnow()
        mid = D.new_id()
        row = {"id": mid, "correlation_id": mid, "direction": "in", "kind": hm.kind if hm.kind != "sms" else "text",
               "src_channel": "radio", "src_ref": src, "dst_channel": "radio", "dst_ref": self.cfg.gateway.callsign,
               "text": text, "state": RECEIVED, "detail": f"received by the radio ({hm.via})", "receipt":
               int(bool(hm.receipt)), "created_at": now, "updated_at": now, "finished_at": now, "wire_id": hm.wire_id,
               "via": hm.via, "simulated": sim, "dedup_key": key}
        with self.db.tx() as c:
            c.execute(f"INSERT INTO messages ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                      tuple(row.values()))
            c.execute("INSERT INTO link_metrics (at, callsign, source, rx_packets, simulated) VALUES (?,?,?,?,?)",
                      (now, src, "kiss", 1, sim))
        self._contact_heard(src, rx=True)
        msg = self.get_message(mid)
        pub = self._public(msg)
        self.bus.publish("message.received", pub)
        self.bus.publish("device.heard", {"callsign": src, "at": now, "simulated": bool(sim)})
        # route: every channel that wants radio traffic gets a copy (one hop; the copy is never routed again)
        for name, svc in self.channels.items():
            route = getattr(svc, "route_from_radio", None)
            if route is None:
                continue
            for ref in route(msg):
                try:
                    self.submit_message("radio", src, name, str(ref), text, actor="router", parent_id=mid,
                                        correlation_id=mid, hops=1, receipt=False,
                                        idempotency_key=f"{mid}:{name}:{ref}")
                except GatewayError as e:
                    self.db.system_event("warning", "route", f"radio message not routed to {name}: {e}")

    def _on_station(self, c) -> None:
        loc_heard = getattr(c, "loc_heard", None)
        if not self.location_policy.store_history:
            if c.lat is not None and c.lon is not None and loc_heard:
                self._positions[c.callsign] = {"lat": c.lat, "lon": c.lon, "loc_at": _iso_utc(loc_heard)}
            self._contact_heard(c.callsign, battery_mv=c.battery_mv or None,
                                battery_pct=None if c.battery_pct == 255 else c.battery_pct)
        else:
            self._contact_heard(c.callsign, battery_mv=c.battery_mv or None,
                                battery_pct=None if c.battery_pct == 255 else c.battery_pct, lat=c.lat, lon=c.lon,
                                loc_at=_iso_utc(loc_heard) if loc_heard else None)
        self.bus.publish("device.heard", {"callsign": c.callsign, "at": D.utcnow(), "simulated": self.simulated})

    def _on_radio_connection(self, state: str, detail: str) -> None:
        self.db.insert("connection_events", {"at": D.utcnow(), "channel": "radio", "state": state, "detail": detail})
        name = "radio.connected" if state == "connected" else "radio.disconnected" if state in (
            "disconnected", "reconnecting", "unsupported") else "radio.status"
        self.bus.publish(name, {"state": state, "detail": detail, "simulated": self.simulated})
        if state != "connected":
            # whatever was in flight is not known to have gone out
            for local, mid in list(self._sdk_map.items()):
                msg = self.get_message(mid)
                if msg and msg["state"] in IN_FLIGHT:
                    self._set_state(mid, FAILED, "the radio link was lost during the transmission: check the radio, "
                                    "then retry by hand", event="message.failed")
                    self._sdk_map.pop(local, None)

    def _on_radio_info(self, info) -> None:
        d = info.to_dict()
        now = D.utcnow()
        with self.db.tx() as c:
            c.execute("INSERT INTO devices (id, kind, transport, callsign, firmware, profile, capabilities, status_ext, "
                      "simulated, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                      "firmware = excluded.firmware, profile = excluded.profile, capabilities = excluded.capabilities, "
                      "status_ext = excluded.status_ext, last_seen = excluded.last_seen",
                      ("gateway-radio", "radio", self.radio.describe, self.cfg.gateway.callsign, d["firmware"],
                       d["profile"], d["capabilities"], d["status_ext"], int(self.simulated), now, now))
        self._radio_event("info", d)

    def _radio_event(self, kind: str, data: dict) -> None:
        self.db.insert("radio_events", {"at": D.utcnow(), "kind": kind, "data": json.dumps(data, ensure_ascii=False,
                                                                                           default=str)})

    def _watch_radio(self) -> None:
        """Record changes of the radio's state that matter (not every poll: SD card writes)."""
        snap = self.radio.snapshot()
        keys = ("connection", "armed", "arm_pending", "tx_inhibit", "stale", "channel_can", "status_ext")
        cur = {k: snap.get(k) for k in keys}
        if cur != self._last_radio:
            changed = {k: v for k, v in cur.items() if self._last_radio.get(k) != v}
            self._last_radio = cur
            self._radio_event("status", changed)
            self.bus.publish("radio.status", self.radio_view())

    # ---- contacts ---------------------------------------------------------------------------------------------
    def _contact_heard(self, callsign: str, rx: bool = False, **vals) -> None:
        now = D.utcnow()
        vals = {k: v for k, v in vals.items() if v is not None}
        with self.db.tx() as c:
            c.execute("INSERT INTO contacts (callsign, first_heard, last_heard, simulated) VALUES (?,?,?,?) "
                      "ON CONFLICT(callsign) DO UPDATE SET last_heard = excluded.last_heard",
                      (callsign, now, now, int(self.simulated)))
            if rx:
                c.execute("UPDATE contacts SET rx_messages = rx_messages + 1 WHERE callsign = ?", (callsign,))
            if vals:
                c.execute(f"UPDATE contacts SET {', '.join(f'{k} = ?' for k in vals)} WHERE callsign = ?",
                          (*vals.values(), callsign))

    def _contact_bump(self, callsign: str, col: str) -> None:
        self.db.execute("INSERT INTO contacts (callsign, simulated) VALUES (?, ?) ON CONFLICT(callsign) DO NOTHING",
                        (callsign, int(self.simulated)))
        self.db.execute(f"UPDATE contacts SET {col} = {col} + 1, tx_messages = tx_messages + 1 WHERE callsign = ?",
                        (callsign,))

    # ---- reading ----------------------------------------------------------------------------------------------
    def get_message(self, mid: str) -> dict | None:
        return self.db.one("SELECT * FROM messages WHERE id = ?", (mid,))

    def _need(self, mid: str) -> dict:
        m = self.get_message(mid)
        if m is None:
            raise NotFound("no such message")
        return m

    @staticmethod
    def _public(m: dict) -> dict:
        d = dict(m)
        d.pop("dedup_key", None)
        d["simulated"] = bool(d.get("simulated"))
        d["receipt"] = bool(d.get("receipt"))
        d["final"] = d["state"] in FINAL
        return d

    def list_messages(self, *, state: str | None = None, peer: str | None = None, channel: str | None = None,
                      q: str | None = None, direction: str | None = None, before: str | None = None,
                      limit: int = 50, before_key: tuple[str, str] | None = None) -> list[dict]:
        """Newest first, ordered by (created_at, id): a total order, so pages never skip or repeat rows that share a
        timestamp when paged with before_key = (created_at, id) of the last row (Phase 16 IR-4). `before` (a bare
        created_at) is the older, compatible form."""
        sql, args = ["SELECT * FROM messages WHERE 1=1"], []
        if state:
            sql.append("AND state IN (%s)" % ",".join("?" * len(state.split(","))))
            args += state.split(",")
        if peer:
            sql.append("AND (src_ref = ? OR dst_ref = ?)")
            args += [peer.upper(), peer.upper()]
        if channel:
            sql.append("AND (src_channel = ? OR dst_channel = ?)")
            args += [channel, channel]
        if direction:
            sql.append("AND direction = ?")
            args.append(direction)
        if q:
            sql.append("AND text LIKE ? ESCAPE '\\'")
            args.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        if before:
            sql.append("AND created_at < ?")
            args.append(before)
        if before_key:
            sql.append("AND (created_at < ? OR (created_at = ? AND id < ?))")
            args += [before_key[0], before_key[0], before_key[1]]
        sql.append("ORDER BY created_at DESC, id DESC LIMIT ?")
        args.append(max(1, min(500, int(limit))))
        return [self._public(m) for m in self.db.query(" ".join(sql), args)]

    def conversations(self) -> list[dict]:
        rows = self.db.query(
            "SELECT CASE WHEN direction = 'in' THEN src_ref ELSE dst_ref END AS peer, "
            "CASE WHEN direction = 'in' THEN src_channel ELSE dst_channel END AS channel, "
            "COUNT(*) AS messages, MAX(created_at) AS last_at, "
            "SUM(CASE WHEN state IN ('FAILED','EXPIRED') THEN 1 ELSE 0 END) AS failed, "
            "MAX(simulated) AS simulated FROM messages WHERE kind != 'receipt' GROUP BY peer, channel "
            "ORDER BY last_at DESC LIMIT 200")
        for r in rows:
            last = self.db.one("SELECT text, direction, state FROM messages WHERE (src_ref = ? OR dst_ref = ?) AND kind "
                               "!= 'receipt' ORDER BY created_at DESC LIMIT 1", (r["peer"], r["peer"]))
            r["last"] = last
            r["simulated"] = bool(r["simulated"])
        return rows

    def queue(self) -> list[dict]:
        rows = self.db.query("SELECT m.* FROM messages m WHERE m.direction = 'out' AND m.state IN (?,?,?,?,?,?,?) "
                             "ORDER BY m.priority DESC, m.created_at", (CREATED, *PENDING_RADIO, *IN_FLIGHT,
                                                                       AWAITING_ACK))
        return [self._public(m) for m in rows]

    def queue_depth(self) -> dict:
        rows = self.db.query("SELECT dst_channel, state, COUNT(*) AS n FROM messages WHERE direction = 'out' AND "
                             "state NOT IN ('SENT','DELIVERED','FAILED','EXPIRED','CANCELLED') GROUP BY 1, 2")
        total = sum(r["n"] for r in rows)
        return {"total": total, "by": rows, "limit": self.cfg.messages.queue_limit}

    def _queue_changed(self) -> None:
        self.bus.publish("queue.updated", self.queue_depth())

    def contacts(self) -> list[dict]:
        rows = self.db.query("SELECT * FROM contacts ORDER BY last_heard DESC NULLS LAST, callsign")
        for r in rows:
            r["simulated"] = bool(r["simulated"])
            r.update(self._positions.get(r["callsign"], {}))      # newer than anything stored
            r["location_v1"] = self._location_v1(r)
            if not self.location_policy.local_display:
                r.update(withhold(r))
        return rows

    def _location_v1(self, r: dict) -> dict | None:
        """Phase 16D: the contact's last position as an m17link.location.v1 event (docs/protocol/M17LINK_VD.md §1.1).
        A VD location v1 report carries no fix time and no position source: fix_time_utc is null and the time is the
        time of reception, so a consumer never shows it as a fresh GPS fix."""
        if r.get("lat") is None or r.get("lon") is None or not r.get("loc_at"):
            return None
        return {"schema_version": "m17link.location.v1", "source": "gateway", "callsign": r["callsign"],
                "latitude": r["lat"], "longitude": r["lon"], "altitude_m": None, "fix_valid": True,
                "fix_time_utc": None, "received_time_utc": r["loc_at"], "receiver_id": None, "channel": None,
                "frequency_hz": None, "protocol": "m17-vd-location-v1", "link_quality": None,
                "simulation": bool(r["simulated"]), "consent_state": "shared"}

    def radio_view(self) -> dict:
        snap = self.radio.snapshot()
        snap["authorization_mode"] = self.cfg.authorization.mode
        snap["waiting_authorization"] = self.db.scalar(
            "SELECT COUNT(*) FROM messages WHERE dst_channel = 'radio' AND state IN (?,?,?) AND authorized_by IS NULL",
            PENDING_RADIO)
        if self.sim is not None:
            snap["simulation"] = self.sim.snapshot()
        return snap

    def stats_today(self) -> dict:
        day = D.utcnow()[:10]
        r = self.db.one(
            "SELECT SUM(CASE WHEN direction='in' THEN 1 ELSE 0 END) AS received, "
            "SUM(CASE WHEN direction='out' AND kind != 'receipt' THEN 1 ELSE 0 END) AS sent_requests, "
            "SUM(CASE WHEN state='DELIVERED' THEN 1 ELSE 0 END) AS delivered, "
            "SUM(CASE WHEN state IN ('FAILED','EXPIRED') THEN 1 ELSE 0 END) AS failed "
            "FROM messages WHERE created_at >= ?", (day,))
        return {k: (v or 0) for k, v in r.items()}

    # ---- telemetry and housekeeping -----------------------------------------------------------------------------
    def _telemetry(self) -> None:
        s = self.monitor.sample()
        self.db.insert("telemetry", {"at": D.utcnow(), "cpu_pct": s.get("cpu_pct"), "mem_pct": s.get("mem_pct"),
                                     "mem_rss_kb": s.get("rss_kb"), "disk_pct": s.get("disk_pct"),
                                     "temp_c": s.get("temp_c"), "queue_depth": self.queue_depth()["total"],
                                     "radio_state": self.radio.state.connection})
        self.bus.publish("metrics.updated", s)
        self.bus.publish("gateway.health", self.health())

    def retention(self) -> dict:
        r = self.cfg.retention
        out = self.db.retention({"telemetry": r.telemetry_days, "radio_events": r.events_days,
                                 "connection_events": r.events_days, "system_events": r.events_days,
                                 "link_metrics": r.events_days}, r.link_metrics_max_rows, r.messages_days)
        return out

    def _save_wire(self) -> None:
        w = self.radio.next_wire
        if w != self._wire_saved:
            self.db.set_setting("radio.next_wire", w)
            self._wire_saved = w

    def health(self) -> dict:
        radio = self.radio.state.connection
        problems = []
        if radio != "connected":
            problems.append(f"radio {radio}")
        if self.radio.stale:
            problems.append("radio status is stale")
        if self.loop_errors:
            problems.append(f"{self.loop_errors} pump error(s), last: {self.last_loop_error}")
        alive = self._thread is not None and self._thread.is_alive()
        if not alive:
            problems.append("pump not running")
        for name, svc in self.channels.items():
            h = getattr(svc, "health", None)
            if h:
                hs = h()
                if hs.get("problem"):
                    problems.append(f"{name}: {hs['problem']}")
        return {"status": "ok" if not problems else "degraded", "problems": problems, "uptime_s":
                round(time.time() - self.started, 1), "simulated": self.simulated, "pump_alive": alive,
                "pump_ms_max": round(self.pump_ms_max, 2), "db": self.db.size(), "db_writes": self.db.writes,
                "events_published": self.bus.published, "ws_clients": self.bus.clients, "counters": self.counters}

    def register_channel(self, name: str, svc) -> None:
        self.channels[name] = svc
        self.services.append(svc)

    def deliver_now(self, mid: str) -> None:  # pragma: no cover - hook kept for channel services
        pass


def wait_until(fn: Callable[[], bool], timeout: float, step: Callable[[], None] | None = None,
               interval: float = 0.01) -> bool:
    """Tests and the demo: poll until fn() is true or the timeout passes (a bound, never a retry until success)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if step:
            step()
        if fn():
            return True
        time.sleep(interval)
    return fn()
