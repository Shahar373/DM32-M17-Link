# SPDX-License-Identifier: MIT
"""DATA ONLY application session: one radio link, one transfer at a time, an explicit state machine.

This is the application layer between a user interface (Studio's DATA ONLY tab, a script, a test) and the SDK's
``m17link.data_only.DataOnly`` bearer. All radio I/O happens on the session's own worker thread; every public method
returns immediately, so a Qt main thread never blocks. Results come back through ``on_event(kind, data)`` (called on
the worker thread) and ``snapshot()``.

Transfer states (docs/development/DATA_ONLY_STUDIO.md):

    IDLE -> PREPARING -> QUEUED -> [WAITING_FOR_AUTHORIZATION] -> TRANSMITTING -> SUBMITTED
                                                       \\-> FAILED | CANCELLED | TIMEOUT
    AWAITING_ACK and DELIVERED are reserved for a layer with real receipts (m17link.filexfer). DATA ONLY v1 has no
    acknowledgement, so a transfer never reaches DELIVERED here.

Milestones are kept apart and time-stamped, never inferred from each other:
    accepted          the application validated the payload
    sdk_submitted     handed to the DataOnly bearer
    radio_submitted   every frame was written to the radio's KISS port
    radio_completed   the radio reported the burst finished with no refusal, underrun or dropped frame
    remote_confirmed  the far end confirmed (never set by DATA ONLY v1)

Safety: the session never arms the radio, never retries by itself and never transmits without a send() call. When
the radio is not armed, a transfer waits (WAITING_FOR_AUTHORIZATION) for the operator's confirmation on the radio and
times out otherwise; request_arm() only asks the radio to show its question.
"""
from __future__ import annotations

import enum
import json
import logging
import math
import queue
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Callable

from . import bearer as B
from . import kiss as K
from . import payloads as PL
from .ports import REGISTRY, PortRegistry, needs_claim

log = logging.getLogger("m17link.data_session")

FRAME_S = 0.040
PREAMBLE_LSF_S = 0.080          # preamble + LSF before the first data frame


def _close(*opened) -> None:
    for x in opened:
        if x is not None:
            try:
                x.close()
            except Exception:  # noqa: BLE001  the error that brought us here is the one to report
                pass


class XState(str, enum.Enum):
    IDLE = "IDLE"
    PREPARING = "PREPARING"
    QUEUED = "QUEUED"
    WAITING_FOR_AUTHORIZATION = "WAITING_FOR_AUTHORIZATION"
    TRANSMITTING = "TRANSMITTING"
    SUBMITTED = "SUBMITTED"
    AWAITING_ACK = "AWAITING_ACK"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMEOUT = "TIMEOUT"


FINAL = {XState.SUBMITTED, XState.DELIVERED, XState.FAILED, XState.CANCELLED, XState.TIMEOUT}
ACTIVE = {XState.PREPARING, XState.QUEUED, XState.WAITING_FOR_AUTHORIZATION, XState.TRANSMITTING,
          XState.AWAITING_ACK}


class LinkConn(str, enum.Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    ERROR = "error"


class SessionError(RuntimeError):
    pass


def frames_for(size: int) -> int:
    """Stream frames for a DATA ONLY datagram of size bytes (2-byte length + data + CRC-16, padded to 16)."""
    return math.ceil((size + 4) / 16)


def estimate_air_s(size: int) -> float:
    return PREAMBLE_LSF_S + frames_for(size) * FRAME_S


@dataclass
class SimOptions:
    """Offline two-peer simulation (m17link.peer_sim). Nothing is transmitted."""
    peer: str = "N0PEER"
    loss: float = 0.0
    burst_start: float = 0.0
    burst_len: int = 0
    corrupt: float = 0.0
    duplicate: float = 0.0
    jitter_s: float = 0.0
    serial_latency_s: float = 0.0
    seed: int = 1
    # which firmware the simulated radio answers like: 0 = the base firmware (27-byte GET_STATUS), 2 = Session 2's
    # TNC with status extension v2 (result_seq, valid, channel CAN in GET_INFO), 1 = Session 1's first proposal
    status_ext: int = 0


@dataclass
class TransferRecord:
    id: int
    kind: str
    name: str
    dst: str
    can: int
    size: int
    frames: int
    est_air_s: float
    est_bps: float
    crc16: str
    simulated: bool
    state: str = XState.PREPARING.value
    milestones: dict = field(default_factory=dict)
    bytes_submitted: int = 0
    frames_submitted: int = 0
    elapsed_s: float = 0.0
    measured_bps: float = 0.0
    retry_count: int = 0
    error: str = ""
    radio_delta: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    completion: str = ""            # how the end of the radio's transmission is known: confirmed / estimated (CR-005)
    pacing: dict = field(default_factory=dict)    # host pacing metrics of the last attempt (CR-001)
    abort: str = ""                 # result of the last abort (CR-002)

    @property
    def progress(self) -> float:
        return 1.0 if self.size == 0 else min(1.0, self.bytes_submitted / self.size)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["progress"] = self.progress
        return d


class DataOnlySession:
    def __init__(self, owner: str = "DATA ONLY", on_event: Callable[[str, dict], None] | None = None,
                 registry: PortRegistry = REGISTRY, poll_s: float = 0.25, auth_timeout_s: float = 60.0,
                 drain_timeout_s: float = 3.0, clock: Callable[[], float] = time.monotonic, hub=None):
        """hub: a m17link.connection.ConnectionHub to share the radio connection with other applications (CR-007);
        None (default) opens the port exclusively."""
        self.owner = owner
        self.hub = hub
        self.on_event = on_event
        self.registry = registry
        self.poll_s, self.auth_timeout_s, self.drain_timeout_s = poll_s, auth_timeout_s, drain_timeout_s
        self.clock = clock
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._rx: deque = deque(maxlen=64)
        # connection
        self.conn = LinkConn.DISCONNECTED
        self.target = ""
        self.own = ""
        self.can = 0
        self.info: K.TncInfo | None = None
        self.radio: dict = {}
        self.last_error = ""
        self.connected_at = 0.0
        self.simulated = False
        self.client = None
        self.link = None
        self.sim = None                 # (medium, local radio, peer radio, peer client, peer link)
        self.peer_received: list[dict] = []
        self.status_failures = 0
        # transfers
        self.transfers: list[TransferRecord] = []
        self._payloads: dict[int, PL.Payload] = {}
        self.current: TransferRecord | None = None
        self._t: B.Transfer | None = None
        self._base: dict = {}
        self._phase = ""
        self._deadline = 0.0
        self._t_start = 0.0
        self._next_id = 1
        self._next_poll = 0.0
        self._status_t = 0.0            # when self.radio was read
        self._drain_t = 0.0             # when the last frame was handed over
        self.received: list[dict] = []
        self._worker = threading.Thread(target=self._run, name="data-only-session", daemon=True)
        self._worker.start()

    # ================================================================================================================
    # public API: thread-safe, never blocks on radio I/O
    # ================================================================================================================
    def connect(self, target: str, own: str, can: int = 0, sim: SimOptions | None = None,
                transport_factory: Callable[[], object] | None = None) -> None:
        """transport_factory: open this transport instead of the one `target` names (tests, special links)."""
        own = own.strip().upper()
        B.encode_callsign(own)
        if B.encode_callsign(own) == B.ADDR_BROADCAST:
            raise SessionError("your own callsign cannot be the broadcast address")
        if not 0 <= int(can) <= 15:
            raise SessionError("CAN is 0..15")
        target = target.strip()
        if not target:
            raise SessionError("choose a port, tcp:HOST:PORT or simulation")
        with self._lock:
            if self.conn in (LinkConn.CONNECTED, LinkConn.CONNECTING):
                raise SessionError("already connected: disconnect first")
            self.registry.claim(target, self.owner, shared=self.hub is not None)   # raises PortBusy, before I/O
            self.conn = LinkConn.CONNECTING
        self._q.put(("connect", target, own, int(can), sim or SimOptions(), transport_factory))

    def disconnect(self) -> None:
        self._q.put(("disconnect",))

    def request_arm(self) -> None:
        """Ask the radio to show its Host TX question. Only the operator's answer on the radio arms it."""
        self._q.put(("arm",))

    def send(self, dst: str, payload: PL.Payload, confirm_broadcast: bool = False, retry_of: int | None = None) -> int:
        """Validate and queue one transfer. Raises SessionError on anything the user must fix."""
        dst = dst.strip().upper()
        try:
            addr = B.encode_callsign(dst)
        except ValueError as e:
            raise SessionError(str(e)) from None
        if addr == B.ADDR_BROADCAST and not confirm_broadcast:
            raise SessionError("broadcast destination needs explicit confirmation")
        if payload.size == 0:
            raise SessionError("nothing to send: the payload is empty")
        if payload.size > B.STREAM_MTU:
            raise SessionError(f"payload is {payload.size} bytes; DATA ONLY carries at most {B.STREAM_MTU}")
        with self._lock:
            if self.conn != LinkConn.CONNECTED:
                raise SessionError("not connected")
            if self.current is not None and XState(self.current.state) in ACTIVE:
                raise SessionError(f"transfer #{self.current.id} is still {self.current.state}")
            body = len(payload.data).to_bytes(2, "big") + payload.data
            rec = TransferRecord(
                id=self._next_id, kind=payload.kind, name=payload.name, dst="@ALL" if addr == B.ADDR_BROADCAST
                else dst, can=self.can, size=payload.size, frames=frames_for(payload.size),
                est_air_s=round(estimate_air_s(payload.size), 3),
                est_bps=round(8 * payload.size / estimate_air_s(payload.size), 1),
                crc16=f"0x{K.crc16(body):04X}", simulated=self.simulated)
            self._next_id += 1
            if retry_of is not None:
                prev = self.find(retry_of)
                rec.retry_count = (prev.retry_count + 1) if prev else 1
            rec.milestones["accepted"] = time.time()
            self.transfers.append(rec)
            self._payloads[rec.id] = payload
            self.current = rec
            self._set_state(rec, XState.QUEUED)
        self._q.put(("send", rec.id))
        return rec.id

    def retry(self, xid: int, confirm_broadcast: bool = False) -> int:
        """Manual retry: the same payload as a new transfer, only when the user asks for it."""
        rec = self.find(xid)
        if rec is None or xid not in self._payloads:
            raise SessionError("no such transfer")
        if XState(rec.state) in ACTIVE:
            raise SessionError("that transfer is still active")
        return self.send(rec.dst, self._payloads[xid], confirm_broadcast=confirm_broadcast or rec.dst == "@ALL",
                         retry_of=xid)

    def cancel(self) -> None:
        self._q.put(("cancel",))

    def shutdown(self, timeout: float = 5.0) -> bool:
        """Cancel, disconnect, stop the worker. True when the worker ended in time."""
        self._q.put(("cancel",))
        self._q.put(("disconnect",))
        self._q.put(("stop",))
        self._worker.join(timeout)
        return not self._worker.is_alive()

    def find(self, xid: int) -> TransferRecord | None:
        with self._lock:
            return next((t for t in self.transfers if t.id == xid), None)

    def snapshot(self) -> dict:
        with self._lock:
            info = self.info
            return {
                "connection": self.conn.value, "target": self.target, "own": self.own, "can": self.can,
                "simulated": self.simulated, "label": "SIMULATION" if self.simulated else "radio",
                "firmware": info.firmware if info else "", "profile": info.profile if info else "",
                "capabilities": _caps(info.capabilities) if info else [],
                "max_tx_seconds": info.max_tx_seconds if info else 0,
                "armed": self.radio.get("armed"), "arm_pending": self.radio.get("arm_pending"),
                "stream_active": self.radio.get("stream_active"),
                # None = not reported (firmware without the status extension, or a v2 radio whose `valid` byte
                # lacks the bit); the view labels each with its source (S1-7)
                "tx_inhibit": self.radio.get("tx_inhibit"), "status_ext": self.radio.get("status_ext"),
                "last_result": self.radio.get("last_result"), "result_seq": self.radio.get("result_seq"),
                "channel_can": self.radio.get("channel_can"),
                "radio": dict(self.radio), "last_error": self.last_error,
                "connected_for_s": round(self.clock() - self.connected_at, 1) if self.conn == LinkConn.CONNECTED
                else 0.0,
                "link_health": self._health(),
                "current": self.current.to_dict() if self.current else None,
                "mtu": B.STREAM_MTU,
                "rx_rejected": self.link.stats.rx_rejected if self.link else 0,
            }

    def export_log(self) -> str:
        with self._lock:
            return json.dumps({"schema": 1, "label": "SIMULATION" if self.simulated else "radio",
                               "transfers": [t.to_dict() for t in self.transfers],
                               "received": [{k: v for k, v in r.items() if k != "payload"} for r in self.received]},
                              ensure_ascii=False, indent=2)

    # ---- simulation controls (each stands for an action on the simulated radio, never on a real one) -------------
    def sim_confirm(self) -> None:
        self._q.put(("sim", "confirm"))

    def sim_control(self, action: str, *args) -> None:
        """actions: confirm, decline, unplug(bool), restart_local, restart_peer, busy(seconds), inhibit(bool),
        channel(**ChannelModel fields as a dict), peer_send(bytes)"""
        self._q.put(("sim", action, *args))

    # ================================================================================================================
    # worker
    # ================================================================================================================
    def _emit(self, kind: str, data: dict) -> None:
        if self.on_event is not None:
            try:
                self.on_event(kind, data)
            except Exception:  # noqa: BLE001  a listener's fault must not stop the session
                log.exception("event listener failed")

    def _set_state(self, rec: TransferRecord, st: XState, error: str = "") -> None:
        rec.state = st.value
        if error:
            rec.error = error
        log.info("transfer %d -> %s %s", rec.id, st.value, error)
        self._emit("transfer", rec.to_dict())

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                cmd = self._q.get(timeout=0.02)
            except queue.Empty:
                cmd = None
            try:
                if cmd is not None:
                    self._command(cmd)
                self._step()
            except Exception as e:  # noqa: BLE001  never let the worker die silently
                log.exception("session worker error")
                self.last_error = f"internal error: {e}"
                self._emit("error", {"message": self.last_error})

    def _command(self, cmd: tuple) -> None:
        op = cmd[0]
        if op == "connect":
            self._do_connect(*cmd[1:])
        elif op == "disconnect":
            self._do_disconnect("disconnected by the user")
        elif op == "stop":
            self._stop.set()
        elif op == "arm":
            if self.client is None:
                self.last_error = "not connected"
            else:
                try:
                    armed = self.client.request_tx_arm()
                    self._emit("log", {"message": "Host TX is armed." if armed else
                                       "The radio shows its Host TX question: answer it on the radio."})
                except Exception as e:  # noqa: BLE001
                    self.last_error = f"arm request failed: {e}"
                    self._emit("error", {"message": self.last_error})
        elif op == "send":
            pass                               # the state machine picks up self.current in _step()
        elif op == "cancel":
            self._do_cancel()
        elif op == "sim":
            self._do_sim(cmd[1], *cmd[2:])

    # ---- connection ----------------------------------------------------------------------------------------------
    def _do_connect(self, target: str, own: str, can: int, sim: SimOptions, transport_factory=None) -> None:
        from .client import KissClient
        from .data_only import DataOnly
        self.target, self.own, self.can = target, own, can
        self.simulated = target.lower() == "simulation"
        client = link = None
        try:
            if transport_factory is not None:
                factory = transport_factory
            elif self.simulated:
                t = self._make_sim(own, can, sim)
                factory = lambda: t  # noqa: E731
            elif target.lower().startswith("tcp:"):
                from .transport import TcpTransport
                _, host, port = target.split(":")
                factory = lambda: TcpTransport(host, int(port))  # noqa: E731
            else:
                from .transport import SerialTransport
                factory = lambda: SerialTransport(target)  # noqa: E731
            if self.hub is not None and not self.simulated:
                client = self.hub.acquire(target, self.owner, factory)
            else:
                client = KissClient(factory(), reconnect_attempts=3, reconnect_backoff=0.1)
                client.start()
            try:
                self.info = client.get_info()
            except Exception as e:  # noqa: BLE001
                raise SessionError(f"the radio did not answer the M17Link control extension ({e}). Is it in KISS "
                                   "host mode, and is this the right port?") from None
            link = DataOnly(client, own, can).open()
            if link.can != can:
                can = self.can = link.can
            if link.can_note:
                self._emit("log", {"message": f"{link.can_note} (the radio's CAN is authoritative)."})
            link.on_receive(lambda d: self._rx.append(d))
        except Exception as e:  # noqa: BLE001  shown to the user
            _close(link, client)               # the port first: nobody else may get it while it is open
            self.registry.release(target, self.owner)
            self._teardown_sim()
            with self._lock:
                self.conn = LinkConn.ERROR
                self.last_error = f"cannot connect: {e}"
            self._emit("connection", self.snapshot())
            return
        with self._lock:
            self.client, self.link = client, link
            self.conn = LinkConn.CONNECTED
            self.connected_at = self.clock()
            self.status_failures = 0
            self.last_error = ""
            self._next_poll = 0.0
        if self.info and self.info.capabilities & K.CAP_SIMULATION and not self.simulated:
            self._emit("log", {"message": "WARNING: the far end reports SIMULATION: this is not a radio."})
        self._emit("connection", self.snapshot())

    def _do_disconnect(self, why: str) -> None:
        if self.current is not None and XState(self.current.state) in ACTIVE:
            self._finish_current(XState.FAILED if why != "disconnected by the user" else XState.CANCELLED,
                                 f"link closed: {why}", abort=True)
        link, client = self.link, self.client
        self.link = self.client = None
        for close in (link.close if link else None, client.close if client else None):
            if close:
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass
        self._teardown_sim()
        if self.target:
            self.registry.release(self.target, self.owner)
        with self._lock:
            was = self.conn
            self.conn = LinkConn.DISCONNECTED if why == "disconnected by the user" else LinkConn.ERROR
            if why != "disconnected by the user":
                self.last_error = why
            self.radio = {}
        if was != self.conn or why:
            self._emit("connection", self.snapshot())

    def _health(self) -> str:
        if self.conn != LinkConn.CONNECTED:
            return "-"
        if self.status_failures:
            return f"no status answer ({self.status_failures} in a row)"
        c = self.client.stats if self.client else None
        if c and (c.reconnects or c.transport_errors):
            return f"recovered: {c.reconnects} reconnects, {c.transport_errors} transport errors"
        return "ok"

    def _poll(self, force: bool = False) -> bool:
        now = self.clock()
        if self.client is None or (not force and now < self._next_poll):
            return True
        self._next_poll = now + self.poll_s
        if self.client._thread is not None and not self.client._thread.is_alive():
            self._do_disconnect("the KISS link stopped (cable unplugged or port closed)")
            return False
        try:
            st = self.client.get_status()
        except Exception as e:  # noqa: BLE001
            self.status_failures += 1
            if self.status_failures >= 3:
                self._do_disconnect(f"no answer from the radio: {e}")
                return False
            return True
        self.status_failures = 0
        self._status_t = now
        with self._lock:
            changed = st != self.radio
            self.radio = st
        if changed:
            self._emit("status", self.snapshot())
        return True

    # ---- the transfer state machine --------------------------------------------------------------------------------
    def _step(self) -> None:
        if self.conn == LinkConn.CONNECTED:
            if not self._poll():
                return
        while self._rx:
            self._on_rx(self._rx.popleft())
        if self.sim is not None:
            self._sim_peer_rx()
        rec = self.current
        if rec is None or XState(rec.state) in FINAL:
            return
        st = XState(rec.state)
        now = self.clock()
        if st == XState.QUEUED:
            if self.conn != LinkConn.CONNECTED:
                return self._finish_current(XState.FAILED, "not connected")
            if not (self.info and self.info.capabilities & K.CAP_TX_STREAM):
                return self._finish_current(XState.FAILED, "this radio/profile cannot transmit M17 streams")
            if not self._poll(force=True):
                return
            if self.radio.get("stream_active"):
                return self._finish_current(XState.FAILED, "the radio is busy with another stream")
            if not self.radio.get("armed"):
                self._deadline = now + self.auth_timeout_s
                return self._set_state(rec, XState.WAITING_FOR_AUTHORIZATION,
                                       "Host TX is not armed: confirm Host TX on the radio")
            return self._start(rec)
        if st == XState.WAITING_FOR_AUTHORIZATION:
            if self.radio.get("armed"):
                rec.error = ""
                return self._start(rec)
            if now > self._deadline:
                return self._finish_current(XState.TIMEOUT, f"Host TX was not confirmed on the radio within "
                                            f"{self.auth_timeout_s:.0f} s")
            return
        if st == XState.TRANSMITTING:
            t = self._t
            if self._phase == "frames":
                rec.bytes_submitted = t.bytes_sent
                rec.frames_submitted = min(rec.frames, math.ceil(t.bytes_sent / 16)) if t.bytes_sent else 0
                rec.elapsed_s = round(now - self._t_start, 3)
                self._emit("progress", rec.to_dict())
                if t.done:
                    self._copy_bearer(rec, t)
                    if t.state == B.TransferState.SENT and "radio_delta" in t.info:
                        # CR-005: the bearer already watched the radio to the end of this transmission, with
                        # counters read while it held the transmitter (no other user's burst in the delta)
                        rec.bytes_submitted, rec.frames_submitted = rec.size, rec.frames
                        self._base = {k: 0 for k in t.info["radio_delta"]} | {"_zero_fill": self._base.get(
                            "_zero_fill", 0)}
                        return self._evaluate(rec, now, timed_out=False, delta=dict(t.info["radio_delta"]))
                    if t.state == B.TransferState.SENT:
                        rec.bytes_submitted, rec.frames_submitted = rec.size, rec.frames
                        rec.milestones.setdefault("radio_submitted", time.time())
                        self._phase = "drain"
                        self._deadline = now + self.drain_timeout_s
                        self._drain_t = now
                        self._next_poll = 0.0
                    elif t.state == B.TransferState.CANCELLED:
                        return self._finish_current(XState.CANCELLED, "cancelled")
                    else:
                        return self._finish_current(XState.FAILED, t.error or "the bearer failed")
                elif now > self._deadline:
                    return self._finish_current(XState.TIMEOUT, "the transfer took longer than its air time + 5 s",
                                                abort=True)
            if self._phase == "drain":
                if self._status_t <= self._drain_t:      # only a reading taken after the last frame counts
                    self._poll(force=True)
                    return
                if not self.radio.get("stream_active") or now > self._deadline:
                    return self._evaluate(rec, now, timed_out=bool(self.radio.get("stream_active")))

    def _start(self, rec: TransferRecord) -> None:
        self._base = dict(self.radio)
        if self.sim is not None:
            self._base["_zero_fill"] = self.sim[1].c.zero_fill
        try:
            self._t = self.link.submit(rec.dst, self._payloads[rec.id].data)
        except B.BearerError as e:
            return self._finish_current(XState.FAILED, str(e))
        rec.milestones["sdk_submitted"] = time.time()
        self._t_start = self.clock()
        self._phase = "frames"
        self._deadline = self._t_start + rec.est_air_s + 5.0
        rec.error = ""
        self._set_state(rec, XState.TRANSMITTING)

    @staticmethod
    def _copy_bearer(rec: TransferRecord, t) -> None:
        """The bearer's own milestones (monotonic) as wall-clock times, its completion type and metrics."""
        off = time.time() - time.monotonic()
        names = {"frames_handed": "radio_submitted", "radio_accepted": "radio_accepted", "radio_eos": "radio_eos",
                 "radio_finished": "radio_completed", "aborted": "aborted"}
        for k, v in getattr(t, "milestones", {}).items():
            if k in names:
                rec.milestones[names[k]] = v + off
        rec.completion = getattr(t, "completion", None) or ""
        info = getattr(t, "info", {})
        rec.pacing = info.get("pacing", {})
        rec.abort = info.get("abort", "")
        if rec.completion.startswith("estimated"):
            note = ("the end of the radio's transmission is estimated (this firmware does not report on_air; "
                    "see HOST_FIRMWARE_API_PROPOSAL.md)")
            if note not in rec.warnings:
                rec.warnings.append(note)

    def _evaluate(self, rec: TransferRecord, now: float, timed_out: bool, delta: dict | None = None) -> None:
        keys = ("tx_bursts", "tx_refused", "underruns", "dropped_host_frames", "protocol_violations")
        if delta is None:
            self._poll(force=True)
            delta = {k: self.radio.get(k, 0) - self._base.get(k, 0) for k in keys}
        delta = {k: delta.get(k, 0) for k in keys} | ({"zero_fill": delta["zero_fill"]} if "zero_fill" in delta
                                                       else {})
        rec.radio_delta = delta
        rec.elapsed_s = round(now - self._t_start, 3)
        rec.measured_bps = round(8 * rec.size / rec.elapsed_s, 1) if rec.elapsed_s > 0 else 0.0
        if self.sim is not None:
            zf = self.sim[1].c.zero_fill - self._base.get("_zero_fill", 0)
            if zf:
                rec.warnings.append(f"SIMULATION: the radio model zero-filled {zf} frame(s) because the host fell "
                                    "behind (not visible over KISS on a real radio; see CR-001/CR-003)")
        if timed_out:
            return self._finish_current(XState.TIMEOUT, "the radio still reports an active stream", abort=True)
        if delta["tx_refused"] > 0:
            return self._finish_current(XState.FAILED, "the radio refused the transmission (not armed, TX inhibit, "
                                        "busy channel, callsign mismatch or not an M17 channel)")
        bad = {k: v for k, v in delta.items() if k in ("underruns", "dropped_host_frames", "protocol_violations",
                                                         "zero_fill") and v > 0}
        if bad:
            return self._finish_current(XState.FAILED, "the radio reported a stream error, the data is incomplete: " +
                                        ", ".join(f"{k} +{v}" for k, v in bad.items()))
        if delta["tx_bursts"] <= 0:
            return self._finish_current(XState.FAILED, "the radio did not report a transmission")
        rec.milestones.setdefault("radio_completed", time.time())
        self._finish_current(XState.SUBMITTED, "")

    def _finish_current(self, st: XState, error: str, abort: bool = False) -> None:
        rec = self.current
        if rec is None:
            return
        if self._t is not None and self._t.done:
            self._copy_bearer(rec, self._t)
        if self._t is not None and not self._t.done:
            self._t.cancel()
        if abort and self.client is not None:
            try:
                self.client.abort()
            except Exception:  # noqa: BLE001
                pass
        self._t = None
        self._phase = ""
        self._set_state(rec, st, error)

    def _do_cancel(self) -> None:
        rec = self.current
        if rec is None or XState(rec.state) not in ACTIVE:
            return
        if XState(rec.state) == XState.TRANSMITTING and self._t is not None:
            self._t.cancel()
            if self.client is not None:
                try:
                    self.client.abort()          # ABORT stops the radio's burst now (an empty frame does not)
                except Exception:  # noqa: BLE001
                    pass
            deadline = self.clock() + 2.0
            while not self._t.done and self.clock() < deadline:
                time.sleep(0.01)
        self._finish_current(XState.CANCELLED, "cancelled by the user")

    # ---- receive -------------------------------------------------------------------------------------------------
    def _on_rx(self, d: B.Datagram) -> None:
        info = PL.classify(d.payload)
        r = {"id": len(self.received) + 1, "src": d.src, "dst": d.dst, "size": len(d.payload), "time": d.received_at,
             "crc": "OK (end-to-end CRC-16)", "kind": info["kind"], "text": info["text"], "rtl": info["rtl"],
             "payload": d.payload, "simulated": self.simulated}
        with self._lock:
            self.received.append(r)
            del self.received[:-200]
        self._emit("received", r)

    # ---- simulation ------------------------------------------------------------------------------------------------
    def _make_sim(self, own: str, can: int, o: SimOptions):
        from . import peer_sim as S
        from .client import KissClient
        from .data_only import DataOnly
        ch = S.ChannelModel(loss=o.loss, burst_start=o.burst_start, burst_len=o.burst_len, corrupt=o.corrupt,
                            duplicate=o.duplicate, jitter_s=o.jitter_s, seed=o.seed)
        ext = {"ext_status": True, "status_ext_version": o.status_ext} if o.status_ext else {}
        medium, local, peer = S.pair(own, o.peer.upper(), ch, can=can, serial_latency_s=o.serial_latency_s, **ext)
        pc = KissClient(S.PeerTransport(peer)).start()
        pl = DataOnly(pc, o.peer.upper(), can).open()
        self.sim = (medium, local, peer, pc, pl)
        self.peer_received = []
        return S.PeerTransport(local)

    def _teardown_sim(self) -> None:
        if self.sim is not None:
            _, _, _, pc, pl = self.sim
            for close in (pl.close, pc.close):
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass
            self.sim = None

    def _sim_peer_rx(self) -> None:
        pl = self.sim[4]
        while True:
            d = pl.receive(0)
            if d is None:
                break
            r = {"src": d.src, "size": len(d.payload), "ok": True, "time": d.received_at}
            self.peer_received.append(r)
            self._emit("peer_received", r)

    def _do_sim(self, action: str, *args) -> None:
        if self.sim is None:
            self.last_error = "simulation controls need a simulation connection"
            return
        medium, local, peer, pc, pl = self.sim
        if action == "confirm":
            ok = local.operator_confirm()
            self._emit("log", {"message": "SIMULATION: Host TX confirmed on the simulated radio" if ok else
                               "SIMULATION: no Host TX question pending (press Request Host TX first)"})
        elif action == "decline":
            local.operator_decline()
        elif action == "unplug":
            local.unplug(bool(args[0]) if args else True)
        elif action == "restart_local":
            local.restart()
        elif action == "restart_peer":
            peer.restart()
        elif action == "busy":
            medium.occupy(float(args[0]) if args else 3.0)
        elif action == "inhibit":
            local.inhibit = bool(args[0]) if args else True
            if local.inhibit:
                local.armed = False
        elif action == "channel":
            for k, v in (args[0] if args else {}).items():
                setattr(medium.ch, k, v)
            medium.rng.seed(medium.ch.seed)
        elif action == "peer_send":
            data = args[0] if args else "שלום from the simulated peer".encode()
            pc.request_tx_arm()
            peer.operator_confirm()            # the simulated far operator's own decision
            pl.submit(self.own, data)
        else:
            self.last_error = f"unknown simulation action {action}"
        self._emit("log", {"message": f"SIMULATION control: {action}"})


def _caps(c: int) -> list[str]:
    names = [(K.CAP_RX_STREAM, "RX stream"), (K.CAP_RX_PACKET, "RX packet"), (K.CAP_TX_STREAM, "TX stream"),
             (K.CAP_TX_PACKET, "TX packet"), (K.CAP_BERT, "BERT"), (K.CAP_VOICE_3200, "voice 3200"),
             (K.CAP_VOICE_1600, "voice 1600"), (K.CAP_SIMULATION, "SIMULATION")]
    return [n for bit, n in names if c & bit]
