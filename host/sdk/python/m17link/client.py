# SPDX-License-Identifier: MIT
"""M17 KISS client: threads, bounded queues, control requests, reconnect.

    from m17link.client import KissClient
    from m17link.transport import SerialTransport
    with KissClient(SerialTransport("/dev/ttyUSB0")) as c:
        print(c.get_info())
        for ev in c.events(timeout=5):
            print(ev)

The client never keys a transmitter by itself. Any data frame it sends is
only transmitted if the radio is armed, and arming needs the operator's
confirmation on the radio (control extension v1, TX_ARM_REQUEST).
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field

from . import kiss as K
from . import quick_replies as QR
from .transport import Transport, TransportError


@dataclass
class RxLsf:
    lsf: bytes


@dataclass
class RxStream:
    frame: K.StreamFrame


@dataclass
class RxLoss:
    """0-byte port-2 frame: signal lost before EOS, or TX underrun."""


@dataclass
class RxPacket:
    port: int
    data: bytes              # port 0: application payload; port 1: type specifier + data (CRC checked, removed)
    lsf: bytes | None = None
    crc_ok: bool = True
    event_id: int | None = None      # RX_EVENT: the radio's receive event id, the same one its RX_META carries
    rx_at: float | None = field(default=None, compare=False)        # host clock when the frame came in


@dataclass
class RxRaw:
    frame: K.Frame


RxMeta = K.RxMeta              # RX_META (GATEWAY_META): queued like the frames it describes


@dataclass
class ClientStats:
    rx_frames: int = 0
    rx_dropped: int = 0          # bounded queue overflow (oldest dropped)
    rx_malformed: int = 0
    tx_frames: int = 0
    reconnects: int = 0
    transport_errors: int = 0
    keepalives: int = 0


class TxBusy(RuntimeError):
    """Another user of a shared connection holds the transmitter (CR-007)."""


class TxLease:
    """Exclusive right to transmit on one radio connection, shared by several applications (CR-007).

    One owner at a time. A lease carries an expiry, so an owner that dies or forgets to release cannot block the
    others for ever; holders extend it while they transmit. Re-entrant for the same owner."""

    def __init__(self, clock=time.monotonic):
        self._cv = threading.Condition()
        self.owner: str | None = None
        self._until = 0.0
        self._depth = 0
        self.clock = clock
        self.grants = 0
        self.expired = 0

    def _free(self, now: float) -> bool:
        if self.owner is not None and now >= self._until:
            self.owner, self._depth = None, 0
            self.expired += 1
        return self.owner is None

    def acquire(self, owner: str, hold_s: float = 15.0, timeout: float = 0.0) -> bool:
        end = self.clock() + timeout
        with self._cv:
            while True:
                now = self.clock()
                if self.owner == owner or self._free(now):
                    if self.owner != owner:
                        self.grants += 1
                    self.owner, self._until = owner, max(self._until if self.owner == owner else 0.0, now + hold_s)
                    self._depth += 1
                    return True
                left = min(end - now, self._until - now)
                if end - now <= 0:
                    return False
                self._cv.wait(max(0.001, left))

    def extend(self, owner: str, hold_s: float) -> None:
        with self._cv:
            if self.owner == owner:
                self._until = max(self._until, self.clock() + hold_s)

    def release(self, owner: str) -> None:
        with self._cv:
            if self.owner == owner:
                self._depth -= 1
                if self._depth <= 0:
                    self.owner, self._depth, self._until = None, 0, 0.0
                    self._cv.notify_all()

    def holder(self) -> str | None:
        with self._cv:
            self._free(self.clock())
            return self.owner


class Subscription:
    """One consumer's own bounded event queue (oldest dropped when full)."""

    def __init__(self, client: "KissClient", maxsize: int = 512, name: str = ""):
        self.client, self.name = client, name
        self.q: queue.Queue = queue.Queue(maxsize=maxsize)
        self.dropped = 0

    def _put(self, ev) -> None:
        while True:
            try:
                self.q.put_nowait(ev)
                return
            except queue.Full:
                try:
                    self.q.get_nowait()
                    self.dropped += 1
                except queue.Empty:
                    pass

    def get_event(self, timeout: float | None = None):
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self) -> None:
        self.client.unsubscribe(self)


class ControlError(RuntimeError):
    def __init__(self, opcode: int, code: int):
        super().__init__(f"control opcode {opcode:#x} failed with error {code}")
        self.opcode, self.code = opcode, code


class KissClient:
    def __init__(self, transport: Transport, rx_queue: int = 512, reconnect_attempts: int = 5,
                 reconnect_backoff: float = 0.2, read_timeout: float = 0.05, keepalive: float | None = 10.0):
        """keepalive: seconds of host silence after which a PING is sent. The DM32 firmware closes the host
        session (and disarms host TX) after 30 s with no valid KISS frame from the host; None turns it off."""
        self.t = transport
        self.stats = ClientStats()
        self._q: queue.Queue = queue.Queue(maxsize=rx_queue)
        self._dec = K.Decoder()
        self._wlock = threading.Lock()
        self._stop = threading.Event()
        self._cancel = threading.Event()
        self._streaming = False
        self.stream_stopped_by_radio = False      # the latest send_stream: the radio ended it (needs the reader to run)
        self._pending: dict[int, list] = {}
        self._pcond = threading.Condition()
        self._seq = 0
        self.reconnect_attempts = reconnect_attempts
        self.reconnect_backoff = reconnect_backoff
        self.read_timeout = read_timeout
        self._thread: threading.Thread | None = None
        self.connected = threading.Event()
        self._reconnecting = threading.Event()
        self.keepalive = keepalive
        self._last_tx = time.monotonic()
        self._subs: list[Subscription] = []
        self._subs_lock = threading.Lock()
        self.tx = TxLease()
        self._host_features = 0            # what this host asked the radio for (get_info), repeated by every later GET_INFO

    # ---- lifecycle ---------------------------------------------------------
    def start(self) -> "KissClient":
        self.t.open()
        self.connected.set()
        self._stop.clear()
        self._thread = threading.Thread(target=self._reader, name="m17link-kiss-rx", daemon=True)
        self._thread.start()
        return self

    def close(self) -> None:
        self._stop.set()
        self._cancel.set()
        if self._thread:
            self._thread.join(timeout=2)
        self.t.close()
        self.connected.clear()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.close()

    def _reconnect(self, attempts: int | None = None) -> bool:
        self.connected.clear()
        if attempts is None:
            self._reconnecting.set()
        try:
            for i in range(self.reconnect_attempts if attempts is None else attempts):
                if self._stop.is_set():
                    return False
                try:
                    self.t.close()
                    self.t.open()
                    self._dec = K.Decoder()  # partial frame from before the break is discarded
                    self.stats.reconnects += 1
                    self.connected.set()
                    return True
                except TransportError:
                    time.sleep(self.reconnect_backoff * (2 ** i))
            return False
        finally:
            if attempts is None:
                self._reconnecting.clear()

    # ---- receive -------------------------------------------------------------
    def _reader(self) -> None:
        while not self._stop.is_set():
            try:
                data = self.t.read(self.read_timeout)
            except TransportError:
                self.stats.transport_errors += 1
                if not self._reconnect():
                    return
                continue
            if self.keepalive is not None and time.monotonic() - self._last_tx >= self.keepalive:
                self._send_keepalive()
            if not data:
                continue
            for f in self._dec.feed(data):
                self._dispatch(f)

    def _send_keepalive(self) -> None:
        # Fire and forget: the reply's sequence number is not pending, so _dispatch drops it
        with self._pcond:
            self._seq = (self._seq + 1) & 0xFF
            seq = self._seq
        try:
            self._write(K.Control(K.OP_PING, seq, b"ka").frame())
            self.stats.keepalives += 1
        except TransportError:
            self.stats.transport_errors += 1

    def subscribe(self, maxsize: int = 512, name: str = "") -> Subscription:
        """A separate event queue for one consumer (CR-007). Every received event goes to every subscription. Once a
        client has subscriptions, its own queue (get_event/events) only fills if someone reads it."""
        sub = Subscription(self, maxsize, name)
        with self._subs_lock:
            self._subs.append(sub)
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        with self._subs_lock:
            if sub in self._subs:
                self._subs.remove(sub)

    def _put(self, ev) -> None:
        with self._subs_lock:
            subs = list(self._subs)
        for sub in subs:
            sub._put(ev)
        if subs and not getattr(self, "_legacy_reader", False):
            return
        while True:
            try:
                self._q.put_nowait(ev)
                return
            except queue.Full:
                try:
                    self._q.get_nowait()
                    self.stats.rx_dropped += 1
                except queue.Empty:
                    pass

    def _dispatch(self, f: K.Frame) -> None:
        self.stats.rx_frames += 1
        if f.cmd == K.CMD_SETHARDWARE:
            ctl = K.Control.parse(f.payload)
            if ctl is not None and ctl.is_response:
                with self._pcond:
                    if ctl.seq in self._pending:
                        self._pending[ctl.seq].append(ctl)
                        self._pcond.notify_all()
                return
            meta = K.parse_rx_meta(ctl) if ctl is not None else None
            if meta is not None:
                meta.rx_at = time.time()
                return self._put(meta)
            return self._put(RxRaw(f))
        if f.cmd != K.CMD_DATA:
            return self._put(RxRaw(f))
        p = f.payload
        if f.port == K.PORT_STREAM:
            if len(p) == 0:
                if getattr(self, "_streaming", False):  # the radio stopped our stream: no more frames
                    self.stream_stopped_by_radio = True
                    self._cancel.set()
                return self._put(RxLoss())
            if len(p) == K.LSF_LEN:
                if K.lsf_valid(p):
                    return self._put(RxLsf(p))
                self.stats.rx_malformed += 1
                return
            try:
                return self._put(RxStream(K.StreamFrame.parse(p)))
            except ValueError:
                self.stats.rx_malformed += 1
                return
        if f.port == K.PORT_FULL:
            if len(p) < K.LSF_LEN + 3 or not K.lsf_valid(p[:K.LSF_LEN]):
                self.stats.rx_malformed += 1
                return
            p, event = K.split_event(p)
            body = p[K.LSF_LEN:]
            return self._put(RxPacket(1, body[:-2], p[:K.LSF_LEN], K.crc16(body) == 0, event, time.time()))
        if f.port == K.PORT_BASIC:
            return self._put(RxPacket(0, p))
        self._put(RxRaw(f))

    def events(self, timeout: float | None = None, max_events: int | None = None):
        """Yield received events until `timeout` seconds pass with nothing new."""
        self._legacy_reader = True
        n = 0
        while max_events is None or n < max_events:
            try:
                yield self._q.get(timeout=timeout)
                n += 1
            except queue.Empty:
                return

    def get_event(self, timeout: float | None = None):
        self._legacy_reader = True
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None

    # ---- transmit -----------------------------------------------------------
    def _write(self, data: bytes) -> None:
        with self._wlock:
            if self._reconnecting.is_set():
                # The reader is already reconnecting: fail now rather than block the caller (a transfer, a cancel,
                # a shutdown) for the whole reconnect schedule
                raise TransportError("link down: reconnecting")
            try:
                self.t.write(data)
            except TransportError:
                self.stats.transport_errors += 1
                if not self._reconnect(attempts=1):       # one immediate reopen; the reader keeps trying after
                    raise
                self.t.write(data)
            self.stats.tx_frames += 1
            self._last_tx = time.monotonic()

    def send_frame(self, port: int, payload: bytes, cmd: int = K.CMD_DATA) -> None:
        self._write(K.encode(port, cmd, payload))

    def send_basic_packet(self, payload: bytes) -> None:
        if not 0 < len(payload) <= K.BASIC_MAX:
            raise ValueError(f"basic packet payload must be 1..{K.BASIC_MAX} bytes")
        self.send_frame(K.PORT_BASIC, payload)

    def send_full_packet(self, lsf: bytes, type_and_data: bytes) -> None:
        self.send_frame(K.PORT_FULL, K.full_packet(lsf, type_and_data))

    def send_stream(self, lsf: bytes, payloads: list[bytes], interval: float = 0.040, lead: int = 3) -> int:
        """Send a stream on absolute 40 ms deadlines with `lead` frames written up front (CR-001, see
        m17link.pacing). Returns frames sent; cancel() stops early (the caller then sends abort()). The last run's
        pacing metrics are in self.last_pacing. An empty port 2 frame from the radio meanwhile (it stopped the stream)
        ends the writing too and sets stream_stopped_by_radio; nothing is resumed."""
        from .pacing import StreamPacer
        if not K.lsf_valid(lsf) or not K.lsf_is_stream(lsf):
            raise ValueError("stream needs a valid stream LSF")
        self._cancel.clear()
        self.stream_stopped_by_radio = False
        self.send_frame(K.PORT_STREAM, lsf)
        pacer = StreamPacer(lambda f: self.send_frame(K.PORT_STREAM, f), lead=lead, interval=interval,
                            cancelled=self._cancel.is_set)
        self._streaming = True
        try:
            sent = pacer.run(list(K.stream_frames(lsf, payloads)))
        finally:
            self._streaming = False
        self.last_pacing = pacer.stats.summary()
        return sent

    def cancel(self) -> None:
        self._cancel.set()

    def set_txdelay(self, tens_of_ms: int) -> None:
        self.send_frame(0, bytes([tens_of_ms & 0xFF]), K.CMD_TXDELAY)

    def set_full_duplex(self, on: bool) -> None:
        self.send_frame(0, bytes([int(on)]), K.CMD_FULLDUPLEX)

    # ---- control extension v1 ------------------------------------------------
    def control(self, opcode: int, args: bytes = b"", timeout: float = 1.0) -> bytes:
        with self._pcond:
            self._seq = (self._seq + 1) & 0xFF
            seq = self._seq
            self._pending[seq] = []
        try:
            self._write(K.Control(opcode, seq, args).frame())
            deadline = time.monotonic() + timeout
            with self._pcond:
                while not self._pending[seq]:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise TimeoutError(f"no response to control opcode {opcode:#x} "
                                           "(the far end may not implement the M17Link extension)")
                    self._pcond.wait(left)
                resp = self._pending[seq][0]
        finally:
            with self._pcond:
                self._pending.pop(seq, None)
        if resp.opcode == (K.OP_ERROR | K.CTL_RESPONSE):
            raise ControlError(resp.args[0] if resp.args else opcode, resp.args[1] if len(resp.args) > 1 else -1)
        return resp.args

    def ping(self, data: bytes = b"m17") -> bool:
        return self.control(K.OP_PING, data) == data

    def get_info(self, role: int | None = None, features: int | None = None) -> K.TncInfo:
        """GET_INFO. role (K.ROLE_*): declare this host's role; a radio with GATEWAY_META echoes it in host_role and,
        for ROLE_GATEWAY, sends RX_META until the session ends. Older radios ignore the argument.

        features (K.HOST_F_*): only for a radio with K.CAP_RX_EVENT. The radio drops the features at any GET_INFO without
        them, so this client repeats what was asked for in every later call; 0 turns them off."""
        if features is not None:
            self._host_features = features
        if features is not None or self._host_features:
            args = bytes([K.ROLE_KEEP if role is None else role, self._host_features])
        else:
            args = b"" if role is None else bytes([role])
        info = K.TncInfo.unpack(self.control(K.OP_GET_INFO, args))
        if not info.capabilities & K.CAP_RX_EVENT:
            self._host_features = 0                       # another radio, or older firmware, on the same line
        return info

    def get_status(self, timeout: float = 1.0) -> dict:
        """GET_STATUS. The 27-byte v1 answer always; the proposed extension (docs/coordination/
        HOST_FIRMWARE_API_PROPOSAL.md) only when the radio appends it, so keys like on_air exist only then."""
        return K.parse_status(self.control(K.OP_GET_STATUS, timeout=timeout))

    def get_device_status(self, timeout: float = 1.0):
        """GET_DEVICE (capability DEVICE_STATUS, bit 13; GATEWAY_SESSION_V1.md): the read-only device status record, a
        gwsession.DeviceStatus. None for a version this SDK does not know. Raises like control() when the radio has no
        such opcode (ERR_UNKNOWN_OPCODE): check K.CAP_DEVICE_STATUS in get_info() first. Changes nothing in the radio."""
        from . import gwsession
        return gwsession.parse_record(self.control(K.OP_GET_DEVICE, timeout=timeout))

    def request_tx_arm(self) -> bool:
        """Ask the radio to arm TX. Returns True only if it is already armed;
        normally the operator must confirm on the radio first."""
        return bool(self.control(K.OP_TX_ARM_REQUEST)[:1] == b"\x01")

    def disarm_tx(self) -> None:
        self.control(K.OP_TX_DISARM)

    def abort(self) -> None:
        self.cancel()
        self.control(K.OP_ABORT)

    # ---- quick reply sync (capability QUICK_REPLIES; Phase 9.5) ------------------------------------------------
    def quick_replies_get(self, timeout: float = 1.0) -> "QR.QrState":
        """QR_GET: the radio's quick replies (state.document) and the last SET's sequence and status. Raises
        ControlError(ERR_UNKNOWN_OPCODE) on firmware without the capability."""
        return QR.parse_qr_get(self.control(K.OP_QR_GET, timeout=timeout))

    def quick_replies_set(self, doc: dict, limits: "QR.Limits | None" = None, timeout: float = 2.0,
                          poll_s: float = 0.05) -> dict:
        """Replace the radio's whole quick reply list and read it back.

        Reads the radio's limits first (QR_GET) unless given, validates against them, sends QR_SET, then reads
        QR_GET until the radio's UI task applied this SET (set_seq) and compares the list it now holds with the
        document. Raises RecordError for a document the radio would refuse (nothing is sent), and RuntimeError if
        the radio refuses it, does not apply it in time, or reads back something else. Volatile: the radio keeps
        the list in RAM until power-off (result["persistent"] False)."""
        if limits is None:
            st = self.quick_replies_get(timeout=timeout)
            if st.record:
                limits = QR.radio_limits(st.document)
        rec = QR.to_record(doc, limits or QR.FIRMWARE)
        ans = self.control(K.OP_QR_SET, rec, timeout=timeout)
        if len(ans) < 2:
            raise RuntimeError(f"QR_SET answer of {len(ans)} bytes")
        if ans[0] != 0:
            name = QR.STATUS_NAMES[ans[0]] if ans[0] < len(QR.STATUS_NAMES) else str(ans[0])
            raise RuntimeError(f"the radio refused the quick replies: {name}")
        seq = ans[1]
        deadline = time.monotonic() + timeout
        while True:
            st = self.quick_replies_get(timeout=timeout)
            if st.set_seq == seq and not st.pending and st.record:
                break
            if st.set_seq != seq and not st.pending:
                raise RuntimeError(f"another QR_SET (seq {st.set_seq}) replaced seq {seq}: result unknown")
            if time.monotonic() > deadline:
                raise RuntimeError(f"the radio did not apply QR_SET seq {seq} within {timeout} s")
            time.sleep(poll_s)
        if st.set_status != 0:
            raise RuntimeError(f"the radio did not apply the quick replies: {st.set_status_name}")
        back = st.document
        if not QR.same_list(doc, back):
            raise RuntimeError("readback differs from what was sent")
        return {"seq": seq, "persistent": st.persistent, "readback": back, "limits": QR.radio_limits(back)}
