# SPDX-License-Identifier: MIT
"""One host API over several RF bearers (docs/architecture/TRANSPORT.md).

An application gives a bearer bytes and a destination and gets back a Transfer it can watch or cancel; what arrives
comes out as Datagram objects. Each bearer says what it can do (Capabilities), so an application can choose, and none
of them switches RF mode or keys a transmitter on its own: M17 TX needs the operator's arming on the radio, the DMR IP
gateway is the radio's own IP routing over PPP, and the simulated and replay bearers never touch a radio.

Bearers:
  M17PacketBearer   M17 packet mode through the M17 KISS TNC (port 1), CRC-16 per packet, up to 822 bytes
  M17StreamBearer   M17 data stream (type 1) through the TNC (port 2); our own length + CRC-16 framing
  DmrIpBearer       UDP through RadioFoundry's DMR IP gateway, reached over PPP (the radio routes it on DMR)
  SimBearer         two in-memory ends with loss, duplication, corruption, delay and a bit rate (SIMULATION)
  ReplayBearer      packets decoded from a recording; receive only

Nothing here assumes two bearers can run at once on one radio: DMR and M17 share the DM32's one RF chain, so a
DmrIpBearer and an M17 bearer on the same radio are alternatives, picked by the operator's channel, not concurrent.
"""
from __future__ import annotations

import collections
import enum
import itertools
import queue
import random
import socket
import threading
import time
from dataclasses import dataclass, field

from . import kiss as K

# ---- M17 addresses (spec 2.2.0, 2.1: base-40, big-endian 48 bits), without the C library -------------------------------
_CS = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."
ADDR_BROADCAST = 0xFFFFFFFFFFFF
_ADDR_BASE40_MAX = 40 ** 9 - 1


def encode_callsign(text: str) -> int:
    t = text.strip().upper()
    if t in ("@ALL", "ALL", "*"):
        return ADDR_BROADCAST
    if not t or len(t) > 9 or any(c not in _CS for c in t):
        raise ValueError(f"not an M17 station callsign: {text!r}")
    v = 0
    for c in reversed(t):
        v = v * 40 + _CS.index(c)
    return v


def decode_callsign(v: int) -> str:
    if v == ADDR_BROADCAST:
        return "@ALL"
    if v == 0 or v > _ADDR_BASE40_MAX:
        return f"#{v:012X}"
    s = []
    while v:
        v, r = divmod(v, 40)
        s.append(_CS[r])
    return "".join(s)


def make_lsf(dst: str, src: str, stream: bool, data_type: int = 1, can: int = 0) -> bytes:
    """A plain LSF: no encryption, no signature, META zero (what the DM32 firmware accepts from a host)."""
    t = (1 if stream else 0) | ((data_type & 3) << 1) | ((can & 0xF) << 7)
    body = encode_callsign(dst).to_bytes(6, "big") + encode_callsign(src).to_bytes(6, "big") + t.to_bytes(2, "big")
    return K.lsf_finalize(body + bytes(14))


# ---- common types ---------------------------------------------------------------------------------------------------
class Protocol(str, enum.Enum):
    M17_PACKET = "m17-packet"
    M17_STREAM = "m17-stream"
    DMR_IP = "dmr-ip-gateway"
    SIMULATION = "simulation"
    REPLAY = "replay"


@dataclass(frozen=True)
class Capabilities:
    protocol: Protocol
    mtu: int                         # largest payload submit() takes
    can_transmit: bool               # in this configuration (RX-only radio, replay: False)
    can_receive: bool
    integrity: str                   # what protects a delivered payload: "crc16", "crc16 (host framing)", "udp-checksum"
    nominal_bps: float               # air or link rate before overhead; 0 = unknown
    addressing: str                  # "m17-callsign" or "ipv4"
    half_duplex: bool = True
    operator_arming: bool = False    # TX waits for the operator's confirmation on the radio
    simulated: bool = False          # SIMULATION: no radio involved
    notes: str = ""


class LinkState(str, enum.Enum):
    CLOSED = "closed"
    RX_ONLY = "rx-only"
    OPEN = "open"
    ERROR = "error"


@dataclass
class Datagram:
    src: str
    dst: str
    payload: bytes
    protocol: Protocol
    received_at: float
    meta: dict = field(default_factory=dict)


class TransferState(str, enum.Enum):
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"            # handed to the radio / link. Not a delivery confirmation (that is the app layer's)
    FAILED = "failed"
    CANCELLED = "cancelled"


class BearerError(RuntimeError):
    pass


_ids = itertools.count(1)


class Transfer:
    def __init__(self, dst: str, payload: bytes):
        self.id = next(_ids)
        self.dst, self.payload = dst, payload
        self.size = len(payload)
        self.state = TransferState.QUEUED
        self.bytes_sent = 0
        self.error: str | None = None
        self.created = time.monotonic()
        self.finished: float | None = None
        self._done = threading.Event()
        self._cancel = threading.Event()

    @property
    def progress(self) -> float:
        return 1.0 if self.size == 0 else min(1.0, self.bytes_sent / self.size)

    @property
    def done(self) -> bool:
        return self._done.is_set()

    def cancel(self) -> None:
        self._cancel.set()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def _finish(self, state: TransferState, error: str | None = None) -> None:
        if self._done.is_set():
            return
        self.state, self.error, self.finished = state, error, time.monotonic()
        self._done.set()

    def __repr__(self) -> str:
        return f"Transfer({self.id}, {self.dst}, {self.size} B, {self.state.value}, {self.progress:.0%})"


class ThroughputMeter:
    """Bytes per second over a sliding window, measured, not computed from the bit rate."""

    def __init__(self, window: float = 10.0, clock=time.monotonic):
        self.window, self.clock = window, clock
        self._ev: collections.deque = collections.deque()
        self.total = 0

    def add(self, n: int) -> None:
        now = self.clock()
        self._ev.append((now, n))
        self.total += n
        self._trim(now)

    def _trim(self, now: float) -> None:
        while self._ev and now - self._ev[0][0] > self.window:
            self._ev.popleft()

    def bps(self) -> float:
        now = self.clock()
        self._trim(now)
        if len(self._ev) < 2:
            return 0.0
        span = max(now - self._ev[0][0], 1e-6)
        return 8.0 * sum(n for _, n in self._ev) / span


@dataclass
class QueueStats:
    depth: int = 0
    limit: int = 0
    submitted: int = 0
    sent: int = 0
    failed: int = 0
    cancelled: int = 0
    rejected_full: int = 0
    rx_delivered: int = 0
    rx_dropped: int = 0          # receive queue full (oldest dropped)
    rx_rejected: int = 0         # failed integrity or framing


@dataclass
class BearerStatus:
    state: LinkState
    protocol: Protocol
    armed: bool | None           # None: not applicable or unknown
    queue: QueueStats
    tx_bps: float
    rx_bps: float
    last_error: str | None
    detail: dict = field(default_factory=dict)


class Bearer:
    """Base: a bounded TX queue served by one worker thread, a bounded RX queue, meters, events.

    Subclasses implement _transmit(transfer) (blocking, may update transfer.bytes_sent, must watch transfer._cancel)
    and feed received payloads to _deliver(). They must never start a transmission that the radio's own rules would
    not allow; the radio has the last word anyway.
    """

    capabilities: Capabilities

    def __init__(self, tx_queue: int = 32, rx_queue: int = 256, clock=time.monotonic):
        self.clock = clock
        self._txq: queue.Queue = queue.Queue(maxsize=tx_queue)
        self._rxq: collections.deque = collections.deque()
        self._rx_limit = rx_queue
        self._rx_cv = threading.Condition()
        self.stats = QueueStats(limit=tx_queue)
        self.tx_meter = ThroughputMeter(clock=clock)
        self.rx_meter = ThroughputMeter(clock=clock)
        self.state = LinkState.CLOSED
        self.last_error: str | None = None
        self._listeners: list = []
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()
        self._current: Transfer | None = None

    # -- lifecycle --
    def open(self) -> "Bearer":
        if self._worker is None:
            self._stop.clear()
            self._worker = threading.Thread(target=self._run, name=f"{type(self).__name__}-tx", daemon=True)
            self._worker.start()
        self.state = LinkState.OPEN if self.capabilities.can_transmit else LinkState.RX_ONLY
        return self

    def close(self) -> None:
        self._stop.set()
        while True:
            try:
                t = self._txq.get_nowait()
            except queue.Empty:
                break
            t._finish(TransferState.CANCELLED, "bearer closed")
            self.stats.cancelled += 1
        if self._current is not None:
            self._current.cancel()
        if self._worker is not None:
            self._worker.join(timeout=5)
            self._worker = None
        self.state = LinkState.CLOSED

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()

    # -- TX --
    def submit(self, dst: str, payload: bytes) -> Transfer:
        if not self.capabilities.can_transmit:
            raise BearerError(f"{self.capabilities.protocol.value}: this bearer cannot transmit here")
        if len(payload) > self.capabilities.mtu:
            raise BearerError(f"payload {len(payload)} B over the bearer MTU {self.capabilities.mtu} B")
        if self.state not in (LinkState.OPEN,):
            raise BearerError(f"bearer is {self.state.value}")
        self._check_destination(dst)
        t = Transfer(dst, bytes(payload))
        try:
            self._txq.put_nowait(t)
        except queue.Full:
            self.stats.rejected_full += 1
            raise BearerError("transmit queue full") from None
        self.stats.submitted += 1
        return t

    def cancel(self, t: Transfer) -> None:
        t.cancel()

    def _check_destination(self, dst: str) -> None:
        if self.capabilities.addressing == "m17-callsign":
            encode_callsign(dst)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                t = self._txq.get(timeout=0.05)
            except queue.Empty:
                continue
            if t._cancel.is_set():
                t._finish(TransferState.CANCELLED)
                self.stats.cancelled += 1
                continue
            self._current = t
            t.state = TransferState.SENDING
            try:
                self._transmit(t)
            except Exception as e:  # noqa: BLE001  (any backend failure becomes the transfer's error)
                self.last_error = str(e)
                t._finish(TransferState.FAILED, str(e))
            self._current = None
            if t._cancel.is_set() and not t.done:
                t._finish(TransferState.CANCELLED)
            if not t.done:
                t.bytes_sent = t.size
                t._finish(TransferState.SENT)
            if t.state == TransferState.SENT:
                self.stats.sent += 1
                self.tx_meter.add(t.size)
            elif t.state == TransferState.CANCELLED:
                self.stats.cancelled += 1
            else:
                self.stats.failed += 1

    def _transmit(self, t: Transfer) -> None:
        raise NotImplementedError

    # -- RX --
    def _deliver(self, d: Datagram) -> None:
        self.rx_meter.add(len(d.payload))
        with self._rx_cv:
            if len(self._rxq) >= self._rx_limit:
                self._rxq.popleft()
                self.stats.rx_dropped += 1
            self._rxq.append(d)
            self.stats.rx_delivered += 1
            self._rx_cv.notify_all()
        for cb in list(self._listeners):
            cb(d)

    def receive(self, timeout: float | None = None) -> Datagram | None:
        end = None if timeout is None else time.monotonic() + timeout
        with self._rx_cv:
            while not self._rxq:
                left = None if end is None else end - time.monotonic()
                if left is not None and left <= 0:
                    return None
                self._rx_cv.wait(left)
            return self._rxq.popleft()

    def on_receive(self, callback) -> None:
        self._listeners.append(callback)

    # -- status --
    def armed(self) -> bool | None:
        return None

    def status(self) -> BearerStatus:
        self.stats.depth = self._txq.qsize()
        return BearerStatus(self.state, self.capabilities.protocol, self.armed(), self.stats,
                            self.tx_meter.bps(), self.rx_meter.bps(), self.last_error, self.detail())

    def detail(self) -> dict:
        return {}


# ---- M17 through the KISS TNC -----------------------------------------------------------------------------------------
PACKET_AIR_FRAME_S = 0.040
PACKET_OVERHEAD_S = 0.120     # preamble, LSF, EOT


def packet_air_time(nbytes: int) -> float:
    """Air time of one M17 packet with nbytes of application data after the type byte (spec: 25-byte frames)."""
    frames = (1 + nbytes + 2 + 24) // 25
    return PACKET_OVERHEAD_S + frames * PACKET_AIR_FRAME_S


class _KissBearer(Bearer):
    def __init__(self, client, own_call: str, can: int = 0, pace: bool = True, **kw):
        super().__init__(**kw)
        self.client, self.own, self.can, self.pace = client, own_call.upper(), can & 0xF, pace
        encode_callsign(self.own)
        self._rx_thread: threading.Thread | None = None

    def open(self):
        super().open()
        if self._rx_thread is None:
            self._rx_thread = threading.Thread(target=self._rx_loop, name=f"{type(self).__name__}-rx", daemon=True)
            self._rx_thread.start()
        return self

    def close(self):
        super().close()
        if self._rx_thread is not None:
            self._rx_thread.join(timeout=2)
            self._rx_thread = None

    def armed(self) -> bool | None:
        try:
            return bool(self.client.get_status().get("armed"))
        except Exception:  # noqa: BLE001
            return None

    def _rx_loop(self) -> None:
        while not self._stop.is_set():
            ev = self.client.get_event(timeout=0.1)
            if ev is not None:
                self._on_event(ev)

    def _on_event(self, ev) -> None:
        pass


class M17PacketBearer(_KissBearer):
    """M17 packet mode, the TNC's port 1. The payload goes after a type specifier (default 0x00 RAW, application
    defined; 0x04 is IPv4, see ipnet.py). Each packet carries the spec's CRC-16 over type + data."""

    def __init__(self, client, own_call: str, can: int = 0, packet_type: int = 0x00, **kw):
        super().__init__(client, own_call, can, **kw)
        self.packet_type = packet_type & 0xFF
        caps = getattr(client, "capabilities", None)
        tx = True if caps is None else bool(caps & K.CAP_TX_PACKET) if isinstance(caps, int) else True
        self.capabilities = Capabilities(
            Protocol.M17_PACKET, mtu=K.BASIC_MAX, can_transmit=tx, can_receive=True, integrity="crc16",
            nominal_bps=3200.0, addressing="m17-callsign", operator_arming=True,
            notes="One packet: up to 33 frames, 1.5 s on air; delivery is not confirmed at this layer")

    def _transmit(self, t: Transfer) -> None:
        lsf = make_lsf(t.dst, self.own, stream=False, data_type=1, can=self.can)
        self.client.send_full_packet(lsf, bytes([self.packet_type]) + t.payload)
        if self.pace:   # the radio sends one transmission at a time: do not queue ahead of the air
            end = time.monotonic() + packet_air_time(t.size)
            while time.monotonic() < end and not t._cancel.is_set():
                time.sleep(0.01)
        t.bytes_sent = t.size

    def _on_event(self, ev) -> None:
        from .client import RxPacket
        if not isinstance(ev, RxPacket) or ev.port != 1 or not ev.data:
            return
        if ev.data[0] != self.packet_type:
            return
        src = dst = "?"
        if ev.lsf and len(ev.lsf) >= 12:
            dst = decode_callsign(int.from_bytes(ev.lsf[0:6], "big"))
            src = decode_callsign(int.from_bytes(ev.lsf[6:12], "big"))
        self._deliver(Datagram(src, dst, ev.data[1:], Protocol.M17_PACKET, time.time(),
                               {"packet_type": ev.data[0], "crc_ok": ev.crc_ok}))


# Stream datagram framing (ours, host to host): u16 length, data, CRC-16 (M17's polynomial) over length + data, zero
# padding to whole 16-byte frames. A stream frame has no CRC of its own; this one is end to end.
STREAM_MAX_FRAMES = 240          # 9.6 s: under the TNC's 10 s TX limit
STREAM_MTU = STREAM_MAX_FRAMES * 16 - 4


def stream_frame_payloads(data: bytes) -> list[bytes]:
    if len(data) > STREAM_MTU:
        raise BearerError(f"stream datagram over {STREAM_MTU} B")
    body = len(data).to_bytes(2, "big") + data
    body += K.crc16(body).to_bytes(2, "big")
    body += bytes(-len(body) % 16)
    return [body[i:i + 16] for i in range(0, len(body), 16)]


def stream_unframe(payloads: bytes) -> bytes | None:
    if len(payloads) < 4:
        return None
    n = int.from_bytes(payloads[:2], "big")
    if 2 + n + 2 > len(payloads):
        return None
    body = payloads[:2 + n + 2]
    return payloads[2:2 + n] if K.crc16(body) == 0 else None


class M17StreamBearer(_KissBearer):
    """M17 data stream (LSF data type 1), the TNC's port 2, one datagram per transmission, frames paced at 40 ms."""

    def __init__(self, client, own_call: str, can: int = 0, data_type: int = 1, **kw):
        super().__init__(client, own_call, can, **kw)
        self.data_type = data_type
        self.capabilities = Capabilities(
            Protocol.M17_STREAM, mtu=STREAM_MTU, can_transmit=True, can_receive=True,
            integrity="crc16 (host framing)", nominal_bps=3200.0, addressing="m17-callsign", operator_arming=True,
            notes="Stream frames carry no CRC in M17; this bearer adds its own end-to-end CRC-16")
        self._rx_buf: bytearray | None = None
        self._rx_lsf: bytes | None = None

    def _transmit(self, t: Transfer) -> None:
        lsf = make_lsf(t.dst, self.own, stream=True, data_type=self.data_type, can=self.can)
        frames = stream_frame_payloads(t.payload)
        self.client.send_frame(K.PORT_STREAM, lsf)
        for i, f in enumerate(K.stream_frames(lsf, frames)):
            if t._cancel.is_set():
                self.client.send_frame(K.PORT_STREAM, b"")   # an empty frame ends the stream early
                return
            self.client.send_frame(K.PORT_STREAM, f)
            t.bytes_sent = min(t.size, (i + 1) * 16)
            if self.pace:
                time.sleep(0.040)

    def _on_event(self, ev) -> None:
        from .client import RxLoss, RxLsf, RxStream
        if isinstance(ev, RxLsf):
            self._rx_lsf, self._rx_buf = ev.lsf, bytearray()
        elif isinstance(ev, RxStream) and self._rx_buf is not None:
            self._rx_buf += ev.frame.payload
            if ev.frame.eos:
                self._finish_rx()
        elif isinstance(ev, RxLoss) and self._rx_buf is not None:
            self.stats.rx_rejected += 1
            self._rx_buf = None

    def _finish_rx(self) -> None:
        data = stream_unframe(bytes(self._rx_buf))
        lsf = self._rx_lsf or bytes(30)
        self._rx_buf = None
        if data is None:
            self.stats.rx_rejected += 1
            return
        self._deliver(Datagram(decode_callsign(int.from_bytes(lsf[6:12], "big")),
                               decode_callsign(int.from_bytes(lsf[0:6], "big")), data, Protocol.M17_STREAM,
                               time.time(), {"data_type": (lsf[13] >> 1) & 3}))


# ---- the radio's DMR IP gateway, over PPP ----------------------------------------------------------------------------
def dmr_radio_ip(dmr_id: int) -> str:
    """The CAI address of a radio (TS 102 361-3 5.1.1, RadioFoundry usb-network.md 3.1): 12.x.y.z."""
    if not 0 < dmr_id < 0xFFFFFF:
        raise ValueError("DMR ID out of range")
    return f"12.{dmr_id >> 16 & 255}.{dmr_id >> 8 & 255}.{dmr_id & 255}"


def dmr_host_ip(dmr_id: int) -> str:
    """The address of the host behind a radio (peripheral, ID 1): 13.x.y.z."""
    return "13." + dmr_radio_ip(dmr_id)[3:]


def dmr_group_ip(talkgroup: int) -> str:
    return "225." + dmr_radio_ip(talkgroup)[3:]


class DmrIpBearer(Bearer):
    """UDP datagrams through RadioFoundry's DMR IP gateway. The host reaches it over PPP (rfoundry_ppp.sh); the radio
    routes 12.x.y.z / 13.x.y.z / 225.x.y.z addresses onto DMR data. Destinations here are DMR IDs ("2345678"),
    talkgroups ("tg:91") or an IPv4 address. MTU: the PPP MRU 584 less IPv4 and UDP headers."""

    PPP_MRU = 584

    def __init__(self, port: int = 4007, bind: str = "0.0.0.0", **kw):
        super().__init__(**kw)
        self.port = port
        self.capabilities = Capabilities(
            Protocol.DMR_IP, mtu=self.PPP_MRU - 28, can_transmit=True, can_receive=True, integrity="udp-checksum",
            nominal_bps=0.0, addressing="ipv4", half_duplex=True,
            notes="RadioFoundry's gateway; DMR Tier II data rate and confirmation as the radio sets them")
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((bind, port))
        self._sock.settimeout(0.1)
        self._rx_thread: threading.Thread | None = None

    @staticmethod
    def resolve(dst: str) -> str:
        d = dst.strip()
        if d.lower().startswith("tg:"):
            return dmr_group_ip(int(d[3:]))
        if d.isdigit():
            return dmr_host_ip(int(d))
        socket.inet_aton(d)
        return d

    def _check_destination(self, dst: str) -> None:
        self.resolve(dst)

    def open(self):
        super().open()
        if self._rx_thread is None:
            self._rx_thread = threading.Thread(target=self._rx_loop, daemon=True)
            self._rx_thread.start()
        return self

    def close(self):
        super().close()
        if self._rx_thread is not None:
            self._rx_thread.join(timeout=2)
            self._rx_thread = None
        self._sock.close()

    def _transmit(self, t: Transfer) -> None:
        self._sock.sendto(t.payload, (self.resolve(t.dst), self.port))
        t.bytes_sent = t.size

    def _rx_loop(self) -> None:
        while not self._stop.is_set():
            try:
                data, (ip, port) = self._sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                return
            self._deliver(Datagram(ip, "local", data, Protocol.DMR_IP, time.time(), {"udp_port": port}))


# ---- simulation -----------------------------------------------------------------------------------------------------
@dataclass
class SimChannel:
    """What the simulated air does to each transmission. All of it is SIMULATION."""
    loss: float = 0.0
    duplicate: float = 0.0
    corrupt: float = 0.0          # a corrupted packet fails the bearer's integrity check and is dropped (counted)
    delay_s: float = 0.0
    bps: float = 0.0              # 0: no air time
    overhead_s: float = 0.0       # per transmission (M17: 120 ms)
    seed: int = 1


class SimBearer(Bearer):
    """One end of a simulated link. Make two with SimBearer.pair(); what one submits, the other may receive."""

    def __init__(self, name: str, channel: SimChannel | None = None, mtu: int = 822, time_scale: float = 1.0,
                 can_transmit: bool = True, **kw):
        super().__init__(**kw)
        self.name, self.ch, self.time_scale = name.upper(), channel or SimChannel(), time_scale
        self.peer: SimBearer | None = None
        self.medium: SimMedium | None = None
        self.rng = random.Random(self.ch.seed)
        self.capabilities = Capabilities(
            Protocol.SIMULATION, mtu=mtu, can_transmit=can_transmit, can_receive=True, integrity="crc16",
            nominal_bps=self.ch.bps, addressing="m17-callsign", simulated=True,
            notes="SIMULATION: no radio, no RF")
        self.lost = self.duplicated = self.corrupted = 0

    @classmethod
    def pair(cls, a: str, b: str, channel: SimChannel | None = None, **kw) -> tuple["SimBearer", "SimBearer"]:
        ch = channel or SimChannel()
        x = cls(a, ch, **kw)
        y = cls(b, SimChannel(**{**ch.__dict__, "seed": ch.seed + 1}), **kw)
        x.peer, y.peer = y, x
        return x, y

    def _sleep(self, s: float, t: Transfer) -> None:
        end = time.monotonic() + s / self.time_scale
        while time.monotonic() < end and not t._cancel.is_set():
            time.sleep(min(0.005, max(0.0, end - time.monotonic())))

    def _transmit(self, t: Transfer) -> None:
        air = self.ch.overhead_s + (8 * len(t.payload) / self.ch.bps if self.ch.bps else 0.0)
        self._sleep(air, t)
        if t._cancel.is_set():
            return
        t.bytes_sent = t.size
        peers = self.medium.others(self) if self.medium is not None else [self.peer]
        for peer in peers:
            if peer is None or peer.state == LinkState.CLOSED:
                continue
            if self.rng.random() < self.ch.loss:
                self.lost += 1
                continue
            if self.rng.random() < self.ch.corrupt:
                self.corrupted += 1
                peer.stats.rx_rejected += 1
                continue
            copies = 2 if self.rng.random() < self.ch.duplicate else 1
            self.duplicated += copies - 1
            d = Datagram(self.name, t.dst.upper(), t.payload, Protocol.SIMULATION, time.time(), {"simulated": True})
            if self.ch.delay_s:
                for _ in range(copies):
                    threading.Timer(self.ch.delay_s / self.time_scale, peer._deliver, args=(d,)).start()
            else:
                for _ in range(copies):
                    peer._deliver(d)


class SimMedium:
    """A shared simulated channel: what one member sends, every other member hears (each filters by destination),
    like stations on one simplex frequency. SIMULATION only."""

    def __init__(self, channel: SimChannel | None = None, **kw):
        self.ch, self.kw = channel or SimChannel(), kw
        self.members: list[SimBearer] = []

    def join(self, name: str) -> SimBearer:
        b = SimBearer(name, SimChannel(**{**self.ch.__dict__, "seed": self.ch.seed + len(self.members)}), **self.kw)
        b.medium = self
        self.members.append(b)
        return b

    def others(self, b: "SimBearer") -> list["SimBearer"]:
        return [m for m in self.members if m is not b]


# ---- replay ---------------------------------------------------------------------------------------------------------
class ReplayBearer(Bearer):
    """Receive only: the packets and streams of a recording, decoded by the shared core (m17link.core)."""

    def __init__(self, path: str, fmt: str = "sym", sample_rate: float = 48000.0, **kw):
        super().__init__(**kw)
        self.path, self.fmt, self.rate = path, fmt, sample_rate
        self.capabilities = Capabilities(Protocol.REPLAY, mtu=0, can_transmit=False, can_receive=True,
                                         integrity="crc16", nominal_bps=0.0, addressing="m17-callsign",
                                         notes="Recording replay: receive only")

    def run(self) -> int:
        """Decode the whole file; returns the number of datagrams delivered."""
        import array
        from . import core
        n0 = self.stats.rx_delivered
        raw = open(self.path, "rb").read()
        if self.fmt == "sym":
            rx = core.Receiver(sample_rate=4800.0, sps=1, matched_filter=False)
            samples = array.array("f", [float(v) for v in array.array("b", raw)])
        elif self.fmt == "cf32":
            rx = core.IqReceiver(sample_rate=self.rate)
            samples = array.array("f", raw)
        else:
            rx = core.Receiver(sample_rate=self.rate)
            samples = array.array("f", raw)
        try:
            rx.feed(samples)
            rx.flush()
            evs = list(rx.events)
        finally:
            rx.close()
        lsf = None
        for e in evs:
            kind = e.get("event")
            if kind == "lsf" and e.get("crc_ok"):
                lsf = bytes.fromhex(e["lsf"])
            elif kind == "packet" and e.get("crc_ok"):
                body = bytes.fromhex(e["data"])
                src = decode_callsign(int.from_bytes(lsf[6:12], "big")) if lsf else "?"
                dst = decode_callsign(int.from_bytes(lsf[0:6], "big")) if lsf else "?"
                self._deliver(Datagram(src, dst, body[1:], Protocol.REPLAY, time.time(),
                                       {"packet_type": body[0] if body else None, "source": self.path}))
        return self.stats.rx_delivered - n0
