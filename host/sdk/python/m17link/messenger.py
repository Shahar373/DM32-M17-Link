# SPDX-License-Identifier: MIT
"""Host-side M17Link Messenger: a desktop communication client over the radio's KISS host link.

It speaks the radio Messenger's own formats (docs/protocol/M17LINK_VD.md), so the PC and the radio's Messages screen
exchange messages with each other and with other M17Link stations:

* receives M17 SMS (packet type 0x05), VD messages in packets (type 0x00) and VD messages carried in the data half of
  Codec 2 1600 voice+data streams the radio hears (slot by slot, through the radio's KISS port 2);
* sends by M17 packet through the radio: SMS when no receipt is wanted, a VD text with a receipt request otherwise.

Transmission rules (unchanged from the radio's): the radio keys only after its operator has confirmed host TX on the
radio itself (Tools > M17 host link > "Host TX?" / Remote TX). This client never arms the radio and never sends by
itself. A message is composed into the outbox ("queued") and goes on air only when the operator submits it
(`submit`). Receipts the PC owes to others are queued the same way and need the same submission. One transmission at
a time; nothing is retried automatically.

    m = Messenger("N0CALL", history="~/m17link/messages.json")
    m.connect(SerialTransport("COM5"))            # or m.connect_simulation() for offline work
    local = m.compose("AB1CD", "Meet at 6", receipt=True)
    m.submit(local)                               # the operator's explicit action
    while True: m.process()                       # e.g. from a GUI timer; events go to listeners

SIMULATION: `connect_simulation()` runs against SimRadio, an offline stand-in for the radio and a peer station. It
is labelled as a simulation in `status()`; it proves nothing about RF.
"""
from __future__ import annotations

import enum
import hashlib
import json
import os
import tempfile
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

from . import kiss as K
from . import vdata as V
from .bearer import decode_callsign, encode_callsign, make_lsf, packet_air_time
from .client import KissClient, RxLoss, RxLsf, RxPacket, RxStream
from .transport import SimTransport, Transport, TransportError

OUTBOX_MAX = 32
RECEIPT_OWED_MAX = 32         # receipts we owe, waiting for the operator: a separate bound (R-SDK-4)
HISTORY_MAX = 1000
HISTORY_SCHEMA = 2      # the history file's layout (Messenger.save)


def _history_hash(d: dict) -> str:
    body = json.dumps({k: v for k, v in d.items() if k != "sha256"}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _migrate_1_to_2(d: dict) -> dict:
    """Schema 1 (Phase 7 first cut) had the same fields and no checksum: only the number changes."""
    d["version"] = 2
    return d


_HISTORY_STEPS = {1: _migrate_1_to_2}


def _migrate_history(d: dict) -> dict:
    """Upgrade a history object step by step to HISTORY_SCHEMA (a missing step raises ValueError)."""
    ver = int(d.get("version", 1))
    while ver < HISTORY_SCHEMA:
        step = _HISTORY_STEPS.get(ver)
        if step is None:
            raise ValueError(f"no upgrade from history schema {ver}")
        d = step(d)
        ver = int(d["version"])
    return d


def _fsync_dir(folder: str) -> None:
    """Make the rename durable where the OS allows it (POSIX); a no-op elsewhere."""
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
SMS, VD_RAW = 0x05, 0x00
DT_VOICE_DATA = 3


class Conn(str, enum.Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"


class State(str, enum.Enum):
    QUEUED = "queued"           # in the outbox: waits for the operator to submit it
    SUBMITTED = "submitted"     # the operator submitted it: waits for the radio (one transmission at a time)
    SENDING = "sending"         # handed to the radio; on air for about its air time
    SENT = "sent"               # the radio reported the transmission
    DELIVERED = "delivered"     # the peer's receipt arrived
    FAILED = "failed"           # refused (radio not armed, TX inhibit, link lost...): resend is manual
    CANCELLED = "cancelled"
    RECEIVED = "received"       # incoming


class MessengerError(RuntimeError):
    pass


@dataclass(frozen=True)
class AckEvent:
    """A receipt addressed to this station (hook on_ack). result: 0 stored, 1 duplicate, 2 rejected, as on the wire.
    local: the outgoing message it delivered, None when it matched nothing (a duplicate, a refusal, an unknown id)."""
    peer: str
    acked: int
    result: int
    dup: bool
    local: int | None
    via: str


@dataclass(frozen=True)
class VdEvent:
    """Any M17Link VD message heard (hook on_vd), before the Messenger's own filtering. dst: the addressed station
    ("" for a broadcast or none). dup: a repeat of a slot already seen in the same transmission."""
    peer: str
    dst: str
    msg: V.Message
    dup: bool
    via: str


# states in which a receipt for a frame that did go to the radio still completes the message
_RECEIPT_CAN_COMPLETE = (State.FAILED, State.CANCELLED, State.QUEUED, State.SUBMITTED)


@dataclass
class HostMessage:
    local: int
    direction: str              # "out" or "in"
    peer: str                   # out: destination; in: source
    text: str
    state: str
    kind: str = "text"          # "text", "status", "receipt" (an ACK we owe), "sms"
    receipt: bool = False       # out: a receipt was requested; in: the sender asked for one
    via: str = "packet"         # out: packet; in: packet / sms / voice
    wire_id: int = 0
    created: float = 0.0
    updated: float = 0.0
    progress: float = 0.0       # 0..1 while sending
    error: str = ""
    unread: bool = False
    acked: int = -1             # kind "receipt": the wire id it acknowledges
    sent_count: int = 0         # out: times the frame was handed to the radio (a receipt can only answer one that was)
    ack_result: int = 0         # kind "receipt": the result on the wire (V.ACK_OK, ACK_DUP, ACK_REJECT)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Contact:
    callsign: str
    name: str = ""
    note: str = ""
    saved: bool = False         # added by the operator (else only heard)
    last_heard: float = 0.0
    battery_mv: int = 0
    battery_pct: int = 255
    lat: float | None = None
    lon: float | None = None
    status: int = 0
    loc_heard: float | None = None  # when the last VD location report arrived (Phase 16D: freshness is per report)


@dataclass
class MessengerStats:
    rx_sms: int = 0
    rx_vd: int = 0
    rx_dup: int = 0
    rx_acks: int = 0
    rx_reports: int = 0
    rx_not_for_us: int = 0
    rx_bad: int = 0
    tx_submitted: int = 0
    tx_sent: int = 0
    tx_failed: int = 0
    reconnects: int = 0
    link_losses: int = 0
    saves: int = 0


class Messenger:
    WAITS_S = 5.0                                   # how long a radio may hold a packet back for a free channel

    def __init__(self, own: str, history: str | None = None, send_receipts: bool = False,
                 clock: Callable[[], float] = time.time, mono: Callable[[], float] = time.monotonic,
                 status_interval: float = 0.25, reconnect_backoff: float = 1.0):
        self.own = own.strip().upper()
        self.own_addr = encode_callsign(self.own)
        self.history_path = os.path.expanduser(history) if history else None
        self.send_receipts = send_receipts
        self.clock, self.mono = clock, mono
        self.status_interval = status_interval
        self.reconnect_backoff = reconnect_backoff
        self.messages: list[HostMessage] = []
        self.contacts: dict[str, Contact] = {}
        self.stats = MessengerStats()
        self.conn = Conn.DISCONNECTED
        self.simulated = False
        self.radio: dict = {}
        self.last_error = ""
        self._readonly = ""
        self._listeners: dict[str, list[Callable]] = {}
        self._client: KissClient | None = None
        self._factory: Callable[[], Transport] | None = None
        self._rx = V.SlotReceiver()
        self._stream_src = 0
        self._stream_dst = 0
        self._next_local = 1
        self._next_wire = 1
        self._inflight: HostMessage | None = None
        self._inflight_t0 = 0.0
        self._inflight_air = 0.0
        self._inflight_base: dict = {}
        self._next_status = 0.0
        self._next_retry = 0.0
        self._retries = 0
        self._dirty = False
        self.sim: SimRadio | None = None
        self._load()

    # ---- events ----------------------------------------------------------------------------------------------------
    def on(self, kind: str, fn: Callable) -> None:
        """kinds: message_in, message_state, progress, connection, station, error, ack, vd.
        ack: fn(AckEvent), every receipt heard for this station, duplicates and refusals included (R-SDK-3).
        vd:  fn(VdEvent), every M17Link message heard, before any filtering (R-SDK-3). Observation only."""
        self._listeners.setdefault(kind, []).append(fn)

    def on_ack(self, fn: Callable) -> None:
        """fn(AckEvent): a receipt addressed to us arrived. result is the wire value (0 stored, 1 duplicate, 2 rejected)."""
        self.on("ack", fn)

    def on_vd(self, fn: Callable) -> None:
        """fn(VdEvent): any M17Link VD message heard, with the sender, the LSF destination and the duplicate flag."""
        self.on("vd", fn)

    def _emit(self, kind: str, *args) -> None:
        for fn in self._listeners.get(kind, []):
            try:
                fn(*args)
            except Exception:  # noqa: BLE001  a listener's fault must not stop the client
                pass

    # ---- connection ------------------------------------------------------------------------------------------------
    def connect(self, transport: Transport | Callable[[], Transport], simulated: bool = False,
                client_factory: Callable[[], KissClient] | None = None) -> None:
        """Open the radio's KISS link. A callable makes a fresh transport for each reconnection.

        client_factory (CR-007): makes the client instead, e.g. lambda: HUB.acquire(port, "Conversations", ...), so
        the link is shared with other applications; transmissions then take the connection's TX lease."""
        self.disconnect()
        self._factory = transport if callable(transport) and not isinstance(transport, Transport) else \
            (lambda t=transport: t)
        self._client_factory = client_factory
        self.simulated = simulated
        self._set_conn(Conn.CONNECTING)
        self._open()

    def connect_simulation(self, peer: str = "N0PEER", **kw) -> "SimRadio":
        """Offline: a simulated radio with a peer station (SIMULATION, labelled as such)."""
        self.sim = SimRadio(self.own, peer, clock=self.mono, **kw)
        self.connect(lambda: SimTransport(self.sim), simulated=True)
        return self.sim

    def disconnect(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:  # noqa: BLE001
                pass
        self._client = None
        if self._inflight is not None:
            self._fail(self._inflight, "the link was closed during the transmission")
        if self.conn != Conn.DISCONNECTED:
            self._set_conn(Conn.DISCONNECTED)
        self._factory = None

    def _open(self) -> bool:
        try:
            cf = getattr(self, "_client_factory", None)
            c = cf() if cf else KissClient(self._factory(), reconnect_attempts=2, reconnect_backoff=0.05)
            c.start()
            self._client = c
            self._retries = 0
            self._next_status = 0.0
            self._set_conn(Conn.CONNECTED)
            return True
        except (TransportError, OSError) as e:
            self._client = None
            self.last_error = str(e)
            self._emit("error", f"cannot open the link: {e}")
            self._set_conn(Conn.RECONNECTING)
            self._next_retry = self.mono() + self._backoff()
            return False

    def _backoff(self) -> float:
        return min(30.0, self.reconnect_backoff * (2 ** min(self._retries, 5)))

    def _set_conn(self, c: Conn) -> None:
        if c != self.conn:
            self.conn = c
            self._emit("connection", c)

    def _link_lost(self, why: str) -> None:
        self.stats.link_losses += 1
        self.last_error = why
        if self._client is not None:
            try:
                self._client.close()
            except Exception:  # noqa: BLE001
                pass
        self._client = None
        if self._inflight is not None:
            self._fail(self._inflight, "link lost during the transmission: check on the radio, resend by hand")
        self._rx.end()
        self._set_conn(Conn.RECONNECTING)
        self._next_retry = self.mono() + self._backoff()

    def status(self) -> dict:
        return {"connection": self.conn.value, "simulated": self.simulated, "radio": dict(self.radio),
                "outbox": sum(m.state in (State.QUEUED, State.SUBMITTED) for m in self.messages),
                "unread": self.unread(), "last_error": self.last_error, "stats": asdict(self.stats),
                "label": "SIMULATION" if self.simulated else "radio"}

    # ---- the outbox: compose, then the operator submits ----------------------------------------------------------------
    def compose(self, dst: str, text: str, receipt: bool = True, status_code: int = 0, wire_id: int | None = None) -> int:
        """Put a message in the outbox (state queued). Nothing is transmitted until submit().

        wire_id: the host chooses the message id on the wire (1..65535; R-SDK-1). Reusing an id is how a host repeats a
        message (the peer's duplicate filter keeps one copy); the caller then owns the retries. None: the next free id."""
        dst = dst.strip().upper()
        addr = encode_callsign(dst)
        raw = text.encode("utf-8")
        if not raw and not status_code:
            raise MessengerError("write the text first")
        if len(raw) > V.TEXT_MAX:
            raise MessengerError(f"too long: {V.TEXT_MAX} bytes at most ({len(raw)})")
        self._check_wire(wire_id)
        if self._outbox_count() >= OUTBOX_MAX:
            raise MessengerError(f"the outbox is full ({OUTBOX_MAX})")
        receipt = receipt and addr != V.BROADCAST
        m = self._new("out", dst if addr != V.BROADCAST else "@ALL", text, State.QUEUED,
                      kind="status" if status_code else "text", receipt=receipt)
        m.via = "packet"
        m.wire_id = wire_id if wire_id is not None else self._wire()
        m.acked = status_code if status_code else -1
        self._changed(m)
        return m.local

    @staticmethod
    def _check_wire(wire_id: int | None) -> None:
        if wire_id is not None and not (isinstance(wire_id, int) and 1 <= wire_id <= 0xFFFF):
            raise MessengerError("the wire id is 1..65535")

    def _outbox_count(self) -> int:
        """Messages the operator composed and has not sent; receipts we owe are counted separately (R-SDK-4)."""
        return sum(m.state in (State.QUEUED, State.SUBMITTED) and m.kind != "receipt" for m in self.messages)

    def compose_ack(self, dst: str, acked: int, result: int = V.ACK_OK, wire_id: int | None = None) -> int:
        """Queue a receipt for message `acked` from `dst` with an explicit result on the wire: 0 stored, 1 duplicate,
        2 rejected (R-SDK-2). Like every transmission it waits for submit()."""
        dst = dst.strip().upper()
        encode_callsign(dst)
        if not (isinstance(acked, int) and 0 <= acked <= 0xFFFF):
            raise MessengerError("the acknowledged id is 0..65535")
        if result not in (V.ACK_OK, V.ACK_DUP, V.ACK_REJECT):
            raise MessengerError("the receipt result is 0 (stored), 1 (duplicate) or 2 (rejected)")
        self._check_wire(wire_id)
        r = self._queue_receipt(dst, acked, result, wire_id)
        return r.local

    def submit(self, local: int) -> None:
        """The operator's explicit decision to transmit this message (or receipt) through the radio."""
        m = self.find(local)
        if m is None or m.direction != "out":
            raise MessengerError("no such outgoing message")
        if m.state != State.QUEUED:
            raise MessengerError(f"cannot submit a message that is {m.state}")
        if self.conn != Conn.CONNECTED:
            raise MessengerError("not connected to the radio")
        m.state = State.SUBMITTED
        m.error = ""
        self.stats.tx_submitted += 1
        self._changed(m)

    def cancel(self, local: int) -> None:
        m = self.find(local)
        if m is None or m.state not in (State.QUEUED, State.SUBMITTED):
            raise MessengerError("only queued or submitted messages can be cancelled")
        m.state = State.CANCELLED
        self._changed(m)

    def resend(self, local: int) -> None:
        """Back into the outbox (queued) with the same wire id: the peer's duplicate filter keeps one copy."""
        m = self.find(local)
        if m is None or m.direction != "out" or m.state not in (State.FAILED, State.SENT, State.CANCELLED):
            raise MessengerError("only failed, sent or cancelled messages can be resent")
        m.state = State.QUEUED
        m.progress = 0.0
        self._changed(m)

    def request_arm(self) -> bool:
        """Ask the radio to show its "Host TX?" question. Only the operator's answer on the radio arms it."""
        if self._client is None:
            raise MessengerError("not connected to the radio")
        return self._client.request_tx_arm()

    def disarm(self) -> None:
        if self._client is not None:
            self._client.disarm_tx()

    # ---- the main loop ---------------------------------------------------------------------------------------------
    def process_rx(self, budget: float = 0.05) -> int:
        """Handle received frames only: **no write, no status poll, no reconnect**. For a host that must stay silent while the radio
        forwards a call (the cable's data line is the PTT line) but still has to read it. ``_on_event`` only queues what it owes."""
        c, n = self._client, 0
        if c is None:
            return 0
        end = self.mono() + budget
        while True:
            ev = c.get_event(timeout=0)
            if ev is None:
                return n
            self._on_event(ev)
            n += 1
            if self.mono() > end:
                return n

    def process(self, budget: float = 0.05) -> int:
        """Handle received frames, the transmission in progress and the link. Call it often (GUI timer or loop).
        Returns the number of events handled."""
        n = 0
        now = self.mono()
        if self.conn == Conn.RECONNECTING and self._factory is not None and now >= self._next_retry:
            self._retries += 1
            if self._open():
                self.stats.reconnects += 1
        c = self._client
        if c is None:
            self._save_if_dirty()
            return 0
        end = now + budget
        while True:
            ev = c.get_event(timeout=0)
            if ev is None:
                break
            self._on_event(ev)
            n += 1
            if self.mono() > end:
                break
        if c._thread is not None and not c._thread.is_alive():
            self._link_lost("the KISS link stopped (cable unplugged or port closed)")
            self._save_if_dirty()
            return n
        try:
            if now >= self._next_status or self._inflight is not None:
                self._poll_status(now)
            self._pump(now)
        except (TransportError, TimeoutError, OSError) as e:
            self._link_lost(f"no answer from the radio: {e}")
        self._save_if_dirty()
        return n

    def _poll_status(self, now: float) -> None:
        if now < self._next_status:
            return
        self._next_status = now + self.status_interval
        self.radio = self._client.get_status()

    def _pump(self, now: float) -> None:
        m = self._inflight
        if m is not None:
            st = self.radio
            base = self._inflight_base
            m.progress = min(0.99, (now - self._inflight_t0) / max(self._inflight_air, 0.05))
            self._emit("progress", m)
            verdict = self._packet_verdict(st, base)
            if verdict == "sent":
                self._inflight = None
                self._release_tx()
                m.progress = 1.0
                self.stats.tx_sent += 1
                if m.state == State.SENDING:       # a receipt can arrive before this status poll: DELIVERED stays DELIVERED
                    m.state = State.SENT
                return self._changed(m)
            if verdict == "refused":
                return self._fail(m, "refused by the radio (host TX not armed on the radio, TX inhibit, busy or not an M17 channel)")
            if verdict:
                return self._fail(m, verdict)
            # a firmware that does not report the end has said all it will once it counted the hand-over: waiting longer only holds the queue
            done = (st.get("packet_result_code") == 8 and not int(st.get("valid") or 0) & 0x40 and self._packet_own(st, base)
                    and st.get("tx_bursts", 0) != base.get("tx_bursts", 0))
            if now - self._inflight_t0 > self._inflight_air + (0.0 if done else self.WAITS_S + 3.0):
                return self._fail(m, "not confirmed by the radio: unknown whether it went out")
            return
        nxt = next((x for x in self.messages if x.state == State.SUBMITTED), None)
        if nxt is None:
            return
        if not self.radio.get("armed"):
            self.radio = self._client.get_status()      # the cached reading may predate the operator's answer
            self._next_status = now + self.status_interval
        if not self.radio.get("armed"):
            return self._fail(nxt, "host TX is not armed: confirm Host TX on the radio, then resend")
        self._transmit(nxt, now)

    @staticmethod
    def _packet_own(st: dict, base: dict) -> bool:
        """Whether the packet result in ``st`` is the one of the packet sent after ``base``: the radio's packet number moved by exactly one."""
        pid, before = st.get("packet_id"), base.get("packet_id")
        return pid is not None and before is not None and K.seq_advanced(before, pid) == 1

    def _packet_verdict(self, st: dict, base: dict) -> str:
        """What the radio says about the packet in flight: "sent", "refused", another reason it failed, or "" (nothing yet). Counters alone
        are never believed: the operator's call, the radio's own receipt or another program's packet move them too. So a firmware whose
        status has no packet_id has no safe "sent": the packet stays unknown. SENT is not DELIVERED; only the other station's receipt is."""
        if not self._packet_own(st, base):
            return ""
        code = st.get("packet_result_code")
        if code in (K.RESULT_SENT, K.RESULT_SENT_ZERO_FILL):
            return "sent"
        if code == K.RESULT_REFUSED:
            return "refused"
        if code in (K.RESULT_PACKET_QUEUED, K.RESULT_NONE):
            # taken over is not sent. A firmware that never says more (no valid 0x40) leaves the packet unknown: its burst counter counts at
            # the hand-over, so it cannot tell this packet's burst from the operator's call or the radio's receipt
            return ""
        return f"the radio ended it: {st.get('packet_result')}; a part of it may have been on air"

    def _transmit(self, m: HostMessage, now: float) -> None:
        dst = m.peer
        if m.kind == "receipt":
            payload = V.Message.ack(m.acked, m.ack_result, id=m.wire_id, dst=encode_callsign(dst)).encode()
            ptype = VD_RAW
        elif m.receipt or m.kind == "status":
            msg = V.Message.status(m.acked, m.text, id=m.wire_id) if m.kind == "status" else \
                V.Message.text(m.text, id=m.wire_id)
            msg = V.Message._addr(msg, encode_callsign(dst), m.receipt)
            payload, ptype = msg.encode(), VD_RAW
        else:
            payload, ptype = m.text.encode("utf-8") + b"\x00", SMS
            m.kind = "sms" if m.kind == "text" else m.kind
        lsf = make_lsf(dst, self.own, stream=False, data_type=1)
        lease = getattr(self._client, "tx", None)
        owner = self._tx_owner()
        if lease is not None and not lease.acquire(owner, hold_s=packet_air_time(len(payload)) + 6.0):
            # a shared connection's other user is transmitting (CR-007): stay queued, try again on the next tick
            if self.last_error != f"waiting: the radio is transmitting for {lease.holder()}":
                self.last_error = f"waiting: the radio is transmitting for {lease.holder()}"
                self._emit("error", self.last_error)
            return
        # a fresh reading taken while we hold the transmitter: the packet number is compared with the one right before it
        self.radio = self._client.get_status()
        self._inflight_base = dict(self.radio)
        self._client.send_full_packet(lsf, bytes([ptype]) + payload)
        m.sent_count += 1
        self._inflight = m
        self._inflight_t0 = now
        self._inflight_air = packet_air_time(len(payload))
        self._next_status = now     # watch the result closely
        m.state = State.SENDING
        m.progress = 0.0
        self._changed(m)

    def _tx_owner(self) -> str:
        return getattr(self._client, "owner", None) or "Messenger"

    def _release_tx(self) -> None:
        lease = getattr(self._client, "tx", None) if self._client is not None else None
        if lease is not None:
            lease.release(self._tx_owner())

    def _fail(self, m: HostMessage, why: str) -> None:
        if self._inflight is m:
            self._inflight = None
            self._release_tx()
        if m.state == State.DELIVERED:
            return      # the peer's receipt is proof; a later timeout, refusal or link loss does not undo it
        m.state = State.FAILED
        m.error = why
        m.progress = 0.0
        self.stats.tx_failed += 1
        self.last_error = why
        self._changed(m)

    # ---- receive ---------------------------------------------------------------------------------------------------
    def _on_event(self, ev) -> None:
        now_ms = int(self.mono() * 1000) & 0xFFFFFFFF
        if isinstance(ev, (RxLsf, RxStream, RxLoss)) and self._listeners.get("stream_event"):
            self._emit("stream_event", ev)       # raw port-2 events for a host voice receiver (no listener: no cost)
        if isinstance(ev, RxPacket) and ev.port == 1 and ev.crc_ok and ev.data:
            src, dst = self._lsf_addrs(ev.lsf)
            t, body = ev.data[0], ev.data[1:]
            if t == SMS:
                text = body.split(b"\x00", 1)[0].decode("utf-8", "replace")
                if dst not in (self.own_addr, V.BROADCAST):
                    self.stats.rx_not_for_us += 1
                    return
                self.stats.rx_sms += 1
                self._incoming(src, text, "sms", "sms", False, 0)
            elif t == VD_RAW:
                msg, dup = self._rx.message(src, body, now_ms)
                if msg is None:
                    self.stats.rx_bad += 1
                    return
                self._handle_vd(src, dst, msg, dup, "packet")
        elif isinstance(ev, RxLsf):
            lsf = ev.lsf
            t = int.from_bytes(lsf[12:14], "big")
            self._rx.end()
            self._stream_src, self._stream_dst = self._lsf_addrs(lsf)
            if (t >> 1) & 3 != DT_VOICE_DATA:
                self._stream_src = 0       # not a voice+data stream: no data half
        elif isinstance(ev, RxStream) and self._stream_src:
            msg, dup = self._rx.push(self._stream_src, ev.frame.payload[8:16], now_ms)
            if msg is not None:
                self._handle_vd(self._stream_src, self._stream_dst, msg, dup, "voice")
            if ev.frame.eos:
                self._rx.end()
                self._stream_src = 0
        elif isinstance(ev, RxLoss):
            if self._stream_src:
                self._rx.push(self._stream_src, bytes(8), now_ms, lost=True)
            self._stream_src = 0

    @staticmethod
    def _lsf_addrs(lsf: bytes | None) -> tuple[int, int]:
        if not lsf or len(lsf) < 12:
            return 0, 0
        return int.from_bytes(lsf[6:12], "big"), int.from_bytes(lsf[0:6], "big")

    def _handle_vd(self, src: int, lsf_dst: int, msg: V.Message, dup: bool, via: str) -> None:
        target = msg.dst if msg.flags & V.F_DST else lsf_dst
        peer = decode_callsign(src)
        self._emit("vd", VdEvent(peer, decode_callsign(target) if target not in (0, V.BROADCAST) else "", msg, dup, via))
        if msg.type == V.ACK:
            if target != self.own_addr:
                return
            acked, result = msg.as_ack()
            hit = None
            if not dup:
                for m in self.messages:
                    if m.direction == "out" and m.wire_id == acked and m.peer in (peer, "@ALL") and \
                            result != V.ACK_REJECT and (m.state in (State.SENT, State.SENDING) or
                                                        (m.sent_count > 0 and m.state in _RECEIPT_CAN_COMPLETE)):
                        # a receipt is proof of delivery even if this host had already given up (timeout, link loss, a
                        # restart, a resend queued meanwhile): it completes the message, and nothing later undoes it
                        m.state, m.error, m.progress = State.DELIVERED, "", 1.0
                        self.stats.rx_acks += 1
                        hit = m
                        self._changed(m)
                        break
            self._emit("ack", AckEvent(peer, acked, result, dup, hit.local if hit is not None else None, via))
            return
        if msg.type in (V.BATTERY, V.LOCATION, V.TELEMETRY, V.STATUS):
            self._heard(peer, msg)
            if msg.type != V.STATUS:
                return
        if msg.type in (V.LINKTEST, V.ECHO):
            return
        if target not in (self.own_addr, V.BROADCAST, 0):
            self.stats.rx_not_for_us += 1
            return
        if dup:
            self.stats.rx_dup += 1
            return
        self.stats.rx_vd += 1
        text = msg.as_text() or ""
        ack = bool(msg.flags & V.F_ACKREQ)
        self._incoming(src, text, "status" if msg.type == V.STATUS else "text", via, ack, msg.id)
        if ack and self.send_receipts and target == self.own_addr:
            # the receipt waits in the outbox like any transmission: the operator submits it
            self._queue_receipt(peer, msg.id, V.ACK_OK, None)

    def _queue_receipt(self, peer: str, acked: int, result: int, wire_id: int | None) -> HostMessage:
        """A receipt we owe. Bounded (RECEIPT_OWED_MAX): when the operator ignores them the oldest ones expire as
        CANCELLED, so they can neither grow without limit nor take the operator's outbox slots (R-SDK-4)."""
        owed = [x for x in self.messages if x.kind == "receipt" and x.state == State.QUEUED]
        while len(owed) >= RECEIPT_OWED_MAX:
            old = owed.pop(0)
            old.state = State.CANCELLED
            old.error = "expired: the receipt was not sent before newer ones arrived"
            self._changed(old)
        r = self._new("out", peer, f"receipt for #{acked}", State.QUEUED, kind="receipt")
        r.acked = acked
        r.ack_result = result
        r.wire_id = wire_id if wire_id is not None else self._wire()
        self._changed(r)
        return r

    def _incoming(self, src: int, text: str, kind: str, via: str, ack: bool, wire: int) -> None:
        peer = decode_callsign(src)
        m = self._new("in", peer, text, State.RECEIVED, kind=kind, receipt=ack)
        m.via, m.wire_id, m.unread = via, wire, True
        self._contact(peer).last_heard = self.clock()
        self._changed(m)
        self._emit("message_in", m)

    def _heard(self, peer: str, msg: V.Message) -> None:
        c = self._contact(peer)
        c.last_heard = self.clock()
        if msg.type == V.BATTERY:
            c.battery_mv, c.battery_pct, _ = msg.as_battery()
        elif msg.type == V.LOCATION:
            c.lat, c.lon, _ = msg.as_location()
            c.loc_heard = self.clock()
        elif msg.type == V.STATUS:
            c.status = msg.body[0]
        self.stats.rx_reports += 1
        self._dirty = True
        self._emit("station", c)

    # ---- history and contacts ---------------------------------------------------------------------------------------
    def find(self, local: int) -> Optional[HostMessage]:
        return next((m for m in self.messages if m.local == local), None)

    def conversation(self, peer: str) -> list[HostMessage]:
        p = peer.strip().upper()
        return [m for m in self.messages if m.peer == p]

    def outbox(self) -> list[HostMessage]:
        return [m for m in self.messages if m.direction == "out" and m.state in (State.QUEUED, State.SUBMITTED,
                                                                                    State.SENDING)]

    def unread(self) -> int:
        return sum(m.unread for m in self.messages)

    def mark_read(self, local: int) -> None:
        m = self.find(local)
        if m is not None and m.unread:
            m.unread = False
            self._changed(m)

    def delete(self, local: int) -> None:
        m = self.find(local)
        if m is None or m.state in (State.SUBMITTED, State.SENDING):
            raise MessengerError("cannot delete a message that is being sent")
        self.messages.remove(m)
        self._dirty = True

    def add_contact(self, callsign: str, name: str = "", note: str = "") -> Contact:
        cs = callsign.strip().upper()
        encode_callsign(cs)
        c = self._contact(cs)
        c.name, c.note, c.saved = name, note, True
        self._dirty = True
        return c

    def remove_contact(self, callsign: str) -> None:
        self.contacts.pop(callsign.strip().upper(), None)
        self._dirty = True

    def _contact(self, cs: str) -> Contact:
        c = self.contacts.get(cs)
        if c is None:
            c = self.contacts[cs] = Contact(cs)
        return c

    def _new(self, direction: str, peer: str, text: str, state: State, **kw) -> HostMessage:
        now = self.clock()
        m = HostMessage(self._next_local, direction, peer, text, state, created=now, updated=now, **kw)
        self._next_local += 1
        self.messages.append(m)
        if len(self.messages) > HISTORY_MAX:
            old = next((x for x in self.messages if x.state not in (State.QUEUED, State.SUBMITTED, State.SENDING)),
                       None)
            if old is not None:
                self.messages.remove(old)
        return m

    def _wire(self) -> int:
        w = self._next_wire
        self._next_wire = (self._next_wire % 0xFFFF) + 1
        return w

    def _changed(self, m: HostMessage) -> None:
        m.updated = self.clock()
        self._dirty = True
        self._emit("message_state", m)

    # ---- persistence: one JSON file, written atomically ----------------------------------------------------------------
    # Schema 2 (HISTORY_SCHEMA): {"version": 2, ..., "sha256": hash of the rest}. Schema 1 (no hash) is upgraded on
    # load. Each save writes a temporary file, fsyncs it, keeps the previous file as <name>.bak and renames the new one
    # in: a power cut leaves the old file, the new one, or (between the two renames) the .bak, which is read next.
    # A damaged file is moved aside to <name>.damaged-<time> (never overwritten) and the .bak is tried. A file of a
    # newer schema (written by a newer Studio) is read but never written over: saving is refused until it is moved.
    def _read_history(self, path: str) -> Optional[dict]:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError("not a history object")
        ver = int(d.get("version", 1))
        if ver > HISTORY_SCHEMA:
            return d
        if ver >= 2:
            want = d.pop("sha256", None)
            if want != _history_hash(d):
                raise ValueError("checksum mismatch")
        return _migrate_history(d)

    def _load(self) -> None:
        if not self.history_path:
            return
        d = None
        problems = []
        for path in (self.history_path, self.history_path + ".bak"):
            if not os.path.exists(path):
                continue
            try:
                d = self._read_history(path)
                if path != self.history_path:
                    problems.append("restored from the backup copy")
                break
            except (OSError, ValueError, TypeError) as e:
                aside = f"{path}.damaged-{time.strftime('%Y%m%d%H%M%S')}"
                try:
                    os.replace(path, aside)
                    problems.append(f"{os.path.basename(path)} not loaded ({e}); kept as {os.path.basename(aside)}")
                except OSError:
                    problems.append(f"{os.path.basename(path)} not loaded ({e})")
                    self._readonly = f"{path} is damaged and could not be moved aside"
        if problems:
            self.last_error = "history: " + "; ".join(problems)
        if d is None:
            return
        if int(d.get("version", 1)) > HISTORY_SCHEMA:
            self._readonly = (f"history file is schema {d.get('version')}, newer than this program's "
                              f"{HISTORY_SCHEMA}: not changed")
            self.last_error = self._readonly
        self._next_local = int(d.get("next_local", 1))
        self._next_wire = int(d.get("next_wire", 1))
        for x in d.get("messages", []):
            m = HostMessage(**{k: x[k] for k in HostMessage.__dataclass_fields__ if k in x})
            if m.state in (State.SUBMITTED, State.SENDING):
                # never transmit after a restart on our own: back to the outbox, the operator decides
                m.state, m.error = State.QUEUED, "interrupted: submit again"
            self.messages.append(m)
        for x in d.get("contacts", []):
            c = Contact(**{k: x[k] for k in Contact.__dataclass_fields__ if k in x})
            self.contacts[c.callsign] = c

    def save(self) -> None:
        if not self.history_path:
            return
        if self._readonly:
            self.last_error = self._readonly
            return
        d = {"version": HISTORY_SCHEMA, "own": self.own, "next_local": self._next_local, "next_wire": self._next_wire,
             "messages": [m.to_dict() for m in self.messages],
             "contacts": [asdict(c) for c in self.contacts.values()]}
        d["sha256"] = _history_hash(d)
        folder = os.path.dirname(self.history_path) or "."
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".messages-", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            if os.path.exists(self.history_path):
                os.replace(self.history_path, self.history_path + ".bak")
            os.replace(tmp, self.history_path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
        _fsync_dir(folder)
        self.stats.saves += 1
        self._dirty = False

    def _save_if_dirty(self) -> None:
        if self._dirty:
            try:
                self.save()
            except OSError as e:
                self.last_error = f"history not saved: {e}"
                self._dirty = False


# ---- offline simulation -------------------------------------------------------------------------------------------------
from .tnc_sim import SimConfig, SimulatedTNC  # noqa: E402


class SimRadio(SimulatedTNC):
    """SIMULATION: the radio's KISS interface plus one peer station, without RF or the C library.

    Packets the host sends (after operator_confirm(), the stand-in for the radio's own "Host TX?" answer) reach the
    peer, which answers receipt requests in its next voice+data transmission (VD slots in 1600 stream frames on KISS
    port 2), as a radio running M17Link would. say() makes the peer send a text; lose_link() drops the KISS link.
    """

    def __init__(self, own: str, peer: str = "N0PEER", clock=time.monotonic, reply_delay: float = 0.3,
                 auto_confirm: bool = False):
        super().__init__(SimConfig(profile="simulation", loopback=False, tnc_id=own), clock=clock)
        self.own, self.peer = own.upper(), peer.upper()
        self.reply_delay = reply_delay
        self.auto_confirm = auto_confirm
        self.heard: list[tuple[str, int, bytes]] = []     # (dst, type, data) the peer received
        self._due: deque = deque()                         # (time, kind, args)
        self._wire = 100
        self._packet_id, self._packet_result = 0, K.RESULT_NONE
        self.link_down = False
        self.reply_result = V.ACK_OK                      # what the peer answers to a receipt request (tests: DUP, REJECT)

    # what the operator does on the radio
    def confirm(self) -> bool:
        return self.operator_confirm()

    def lose_link(self, down: bool = True) -> None:
        self.link_down = down

    def say(self, text: str, receipt: bool = False, voice: bool = True) -> None:
        """The peer sends a text to us: in a voice+data transmission, or as a packet (SMS when no receipt)."""
        self._wire += 1
        msg = V.Message.text(text, id=self._wire, dst=encode_callsign(self.own), ack=receipt)
        self._due.append((self.clock(), "voice" if voice else "packet", msg))

    def hear_location(self, lat: float, lon: float, alt_m: int | None = None, voice: bool = False, v2: dict | None = None,
                      dst: str | None = None) -> int:
        """The peer sends a location VD (RAW packet, or in a voice+data stream). v2: {fix_time, source, fix_dimension} makes
        a format-B body (host and simulation only). Returns the VD id. SIMULATION."""
        from . import location as L
        mid = self._next()
        if v2 is not None:
            msg = V.Message(V.LOCATION, L.encode_vd_location_v2(lat, lon, alt_m=alt_m, **v2), mid)
        else:
            msg = V.Message.location(lat, lon, alt_m, id=mid)
        self._due.append((self.clock(), "voice" if voice else "rawpacket", (msg, dst)))
        return mid

    def report_battery(self, mv: int = 7400, pct: int = 80) -> None:
        self._due.append((self.clock(), "voice", V.Message.battery(mv, pct, id=self._next())))

    def _next(self) -> int:
        self._wire += 1
        return self._wire

    # the radio side
    def _on_control(self, req: K.Control) -> None:
        if req.opcode == K.OP_GET_STATUS:
            c = self.counters
            head = bytes([int(self.armed), int(self.arm_pending), int(self._stream_lsf is not None)]) + b"".join(
                (n & 0xFFFFFFFF).to_bytes(4, "big") for n in (c.tx_bursts, c.tx_refused, c.underruns, c.dropped_host_frames,
                                               c.dropped_rx_frames, c.protocol_violations))
            ext = K.pack_status_ext(False, self.tx_inhibit, False, False, None, c.tx_bursts, None, 0,
                                    version=K.STATUS_EXT_V3, packet_id=self._packet_id, packet_result=self._packet_result)
            return self._ctl_reply(req, head + ext)
        super()._on_control(req)
        if req.opcode == K.OP_TX_ARM_REQUEST and self.auto_confirm:
            self.operator_confirm()

    def _tx_packet(self, lsf: bytes, type_and_data: bytes) -> None:
        self._packet_id = (self._packet_id + 1) & 0xFF
        if not self._tx_allowed(0.2):
            self._packet_result = K.RESULT_REFUSED
            return
        self._packet_result = K.RESULT_SENT
        self.counters.tx_bursts += 1
        dst = decode_callsign(int.from_bytes(lsf[0:6], "big"))
        t, data = type_and_data[0], type_and_data[1:]
        self.heard.append((dst, t, bytes(data)))
        if dst != self.peer or t != VD_RAW:
            return
        try:
            m = V.decode(data)
        except V.VDError:
            return
        if m.flags & V.F_ACKREQ:
            ack = V.Message.ack(m.id, self.reply_result, id=self._next(), dst=encode_callsign(self.own))
            self._due.append((self.clock() + self.reply_delay, "voice", ack))

    def tick(self) -> None:
        now = self.clock()
        while self._due and self._due[0][0] <= now:
            _, kind, msg = self._due.popleft()
            dst_call = None
            if isinstance(msg, tuple):
                msg, dst_call = msg
            raw = msg.encode(loc_v2=len(msg.body) == 16 and msg.type == V.LOCATION)
            if kind == "voice":
                lsf = make_lsf(dst_call or self.own, self.peer, stream=True, data_type=DT_VOICE_DATA)
                slots = list(V.slot_stream([raw], repeats=2))
                slots += [V.IDLE_SLOT] * 2
                payloads = [bytes(8) + s for s in slots]        # voice half: silence in the simulation
                self._emit(K.PORT_STREAM, lsf)
                for fr in K.stream_frames(lsf, payloads):
                    self._emit(K.PORT_STREAM, fr)
            elif kind == "rawpacket":
                lsf = make_lsf(dst_call or self.own, self.peer, stream=False, data_type=1)
                body = bytes([VD_RAW]) + raw
                self._emit(K.PORT_FULL, lsf + body + K.crc16(body).to_bytes(2, "big"))
            else:
                ack = bool(msg.flags & V.F_ACKREQ)
                lsf = make_lsf(self.own, self.peer, stream=False, data_type=1)
                body = (bytes([VD_RAW]) + raw) if ack else (bytes([SMS]) + msg.as_text().encode() + b"\x00")
                self._emit(K.PORT_FULL, lsf + body + K.crc16(body).to_bytes(2, "big"))

    def read(self) -> bytes:
        if self.link_down:
            raise TransportError("simulated link loss")
        self.tick()         # the peer's scheduled transmissions (called under SimTransport's lock)
        return super().read()

    def write(self, data: bytes) -> None:
        if self.link_down:
            raise TransportError("simulated link loss")
        super().write(data)
