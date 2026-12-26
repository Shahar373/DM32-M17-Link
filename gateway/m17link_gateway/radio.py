# SPDX-License-Identifier: MIT
"""The gateway's radio adapter: one radio, through the integrated SDK (m17link.Messenger over m17link.KissClient).

It adds what a long-running service needs around the SDK and changes none of its rules:
* exclusive ownership of the serial device (an OS-level exclusive open and a lock file);
* capability discovery at every (re)connection: GET_INFO, the status extension version (v1/v2/v3), quick replies;
  firmware without the M17Link control extension is reported as unsupported and never driven;
* stale-status detection, reconnection with backoff (the SDK's), a radio restart seen as a status reset;
* the persisted VD wire-id counter, so a restarted gateway does not reuse ids a remote duplicate filter remembers;
* one thread: every call into the Messenger comes from the gateway's pump thread (GatewayCore holds its lock).

Transmission is the SDK's: a message goes out only after `submit`, and the radio refuses unless its own operator
armed host TX on the keypad. This adapter never arms the radio. `request_arm()` only asks the radio to show its
"Host TX?" question, and only when the configuration allows it.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Callable

from m17link import kiss as K
from m17link.client import ControlError
from m17link.connection import ConnectionHub, SharedClient
from m17link.messenger import Conn, HostMessage, Messenger, MessengerError, State
from .hostmsg import HostMessenger
from m17link.transport import SerialTransport, TcpTransport, Transport, TransportError

CAP_NAMES = {K.CAP_RX_STREAM: "rx_stream", K.CAP_RX_PACKET: "rx_packet", K.CAP_TX_STREAM: "tx_stream",
             K.CAP_TX_PACKET: "tx_packet", K.CAP_BERT: "bert", K.CAP_VOICE_3200: "voice_3200",
             K.CAP_VOICE_1600: "voice_1600", K.CAP_STATUS_EXT: "status_ext", K.CAP_QUICK_REPLIES: "quick_replies",
             K.CAP_RX_EVENT: "rx_event", K.CAP_SIMULATION: "simulation"}

STALE_S = 3.0


def cap_names(caps: int) -> list[str]:
    return [n for bit, n in sorted(CAP_NAMES.items()) if caps & bit]


class ExclusiveSerialTransport(SerialTransport):
    """SerialTransport that refuses to share the device: an exclusive open (pyserial `exclusive`, flock on POSIX) and
    a lock file naming the owner, so a second gateway, Studio or a terminal program cannot interleave bytes."""

    def __init__(self, port: str, baudrate: int = 115200, lock_dir: str = "", owner: str = "m17link-gateway"):
        super().__init__(port, baudrate)
        self.lock_dir, self.owner = lock_dir, owner
        self._devlock = None

    def open(self) -> None:
        if self._s is not None:
            raise TransportError(f"{self.port} did not close before; it is not opened again")
        self._take_lock()
        try:
            import serial
        except ImportError as e:  # pragma: no cover
            self._drop_lock()
            raise TransportError("pyserial is not installed (pip install pyserial)") from e
        try:
            kw = {"exclusive": True} if os.name == "posix" else {}
            # DTR and RTS are inactive before the port opens, not a moment after: on the DM32's cable they are next to
            # the PTT line (as SerialTransport does; S8-33)
            s = serial.Serial(None, self.baudrate, timeout=0, write_timeout=self.write_timeout,
                              rtscts=False, dsrdtr=False, **kw)
            s.dtr = False
            s.rts = False
            s.port = self.port
            s.open()
            self._s = s
        except Exception as e:  # noqa: BLE001
            self._drop_lock()
            raise TransportError(f"cannot open {self.port}: {e}") from e
        self.is_open = True

    def close(self) -> None:
        super().close()             # raises when the port did not close: the lock is kept then (S8-35)
        self._drop_lock()

    def _lock_path(self) -> str:
        from m17link.devlock import key_for, lock_path
        return lock_path(self.lock_dir, key_for(self.port))

    def _take_lock(self) -> None:
        """The shared M17Link device lock (Phase 16 IR-9, m17link/devlock.py): the same file, key and owner record as
        the Home Station and the SDR receiver, so any of them names the owner of a busy port."""
        if not self.lock_dir:
            return
        from m17link.devlock import DeviceBusy, DeviceLock, key_for
        try:
            self._devlock = DeviceLock(self.lock_dir, key_for(self.port), self.owner).acquire()
        except DeviceBusy as e:
            raise TransportError(f"{self.port} is in use by another program: {e}") from None
        except OSError as e:                     # the lock cannot be had: the port is not opened, and it is tried again
            raise TransportError(f"{self.port} was not opened, its lock cannot be taken: {e}") from None

    def _drop_lock(self) -> None:
        lk, self._devlock = self._devlock, None
        if lk is not None:
            lk.release()


@dataclass
class RadioInfo:
    firmware: str = ""
    profile: str = ""
    protocol_version: int = 0
    capabilities: int = 0
    max_tx_seconds: int = 0
    channel_can: int | None = None
    own_src: str | None = None
    status_ext: int = 0                 # 0 = v1 only (27 bytes), else the extension version (2 or 3)
    simulated: bool = False
    supported: bool = False
    problem: str = ""
    gw_ext_version: int | None = None   # GATEWAY_META: the radio reports its role echo
    host_role: int | None = None        # the role the radio last echoed for this session (None = never declared / not reported)
    rx_events: bool = False             # the radio said it names the packet each RX_META measured (RC2.3 C5)

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["capability_names"] = cap_names(self.capabilities)
        return d


@dataclass
class RadioState:
    connection: str = "disconnected"    # disconnected | connecting | connected | reconnecting | unsupported
    since: float = field(default_factory=time.time)
    last_status_at: float = 0.0
    status: dict = field(default_factory=dict)
    last_error: str = ""
    restarts_seen: int = 0
    reconnects: int = 0


class RadioAdapter:
    """One radio. `transport_factory` makes a fresh transport per connection attempt."""

    def __init__(self, callsign: str, transport_factory: Callable[[], Transport], simulated: bool = False,
                 status_interval: float = 0.25, reconnect_backoff: float = 1.0, info_timeout: float = 1.0,
                 describe: str = "", clock: Callable[[], float] = time.monotonic, send_receipts: bool = True):
        self.callsign = callsign.upper()
        self.factory = transport_factory
        self.simulated = simulated
        self.info_timeout = info_timeout
        self.describe = describe or ("simulation" if simulated else "radio")
        self.info = RadioInfo(simulated=simulated)
        self.state = RadioState()
        self.client: SharedClient | None = None
        # one physical connection, shared (CR-007): the Messenger and the file/voice transfer service each get their
        # own event subscription, and the connection's TX lease lets only one of them key the radio at a time
        self.hub = ConnectionHub(client_kw={"reconnect_attempts": 2, "reconnect_backoff": 0.05})
        self.target = describe or "radio"
        self.m = HostMessenger(self.callsign, history=None, send_receipts=send_receipts, status_interval=status_interval,
                           reconnect_backoff=reconnect_backoff, mono=clock)
        self._listeners: dict[str, list[Callable]] = {}
        self._unsupported_retry = 0.0
        self._clock = clock
        self._last_counters: dict = {}
        self.m.on("message_in", lambda hm: self._emit("message_in", hm))
        self.m.on("message_state", lambda hm: self._emit("message_state", hm))
        self.m.on("vd_ack", lambda d: self._emit("vd_ack", d))
        self.m.on("vd_in", lambda d: self._emit("vd_in", d))
        self.m.on("position", lambda d: self._emit("position", d))
        self.m.on("rc23_vd", lambda d: self._emit("rc23_vd", d))                  # RC2.3 C3: raw D1 / DT1 with LSF src/dst
        self.m.on("stream_event", lambda ev: self._emit("stream_event", ev))      # raw RxLsf / RxStream / RxLoss
        self.m.on("station", lambda c: self._emit("station", c))
        self.m.on("error", lambda e: self._emit("error", e))
        self.m.on("connection", self._on_conn)

    # ---- events ----------------------------------------------------------------------------------------------
    def on(self, kind: str, fn: Callable) -> None:
        """kinds: message_in(HostMessage), message_state(HostMessage), station(Contact), connection(str, detail),
        info(RadioInfo), status(dict), restart(), error(str)"""
        self._listeners.setdefault(kind, []).append(fn)

    def _emit(self, kind: str, *args) -> None:
        for fn in self._listeners.get(kind, []):
            try:
                fn(*args)
            except Exception:  # noqa: BLE001
                pass

    # ---- lifecycle -------------------------------------------------------------------------------------------
    def _make_client(self) -> SharedClient:
        c = self.hub.acquire(self.target, "gateway-messages", self.factory)
        self.client = c
        return c

    def open_shared(self, owner: str) -> SharedClient:
        """Another user of the same radio connection (file and voice transfers). Close it when done."""
        if not self.connected:
            raise TransportError("the radio is not connected")
        return self.hub.acquire(self.target, owner, self.factory)

    def start(self) -> None:
        self._set("connecting")
        self.m.connect(self.factory, simulated=self.simulated, client_factory=self._make_client)

    def stop(self) -> None:
        self.m.disconnect()
        self.client = None
        self.hub.close_all()
        self._set("disconnected", "stopped")

    def _set(self, conn: str, detail: str = "") -> None:
        if conn != self.state.connection:
            self.state.connection = conn
            self.state.since = time.time()
            if detail:
                self.state.last_error = detail
            self._emit("connection", conn, detail)

    def _on_conn(self, c: Conn) -> None:
        self.m.assoc.reset()                  # receive event ids are the radio's, per connection
        if c == Conn.CONNECTED:
            self._discover()
        elif c == Conn.RECONNECTING:
            self.state.reconnects += 1
            self.info.supported = False
            self._set("reconnecting", self.m.last_error)
        elif c == Conn.CONNECTING:
            self._set("connecting")
        elif c == Conn.DISCONNECTED and self.state.connection != "unsupported":
            self._set("disconnected", self.m.last_error)

    def _discover(self) -> None:
        """GET_INFO and one GET_STATUS right after the link opens. No answer: not M17Link firmware (or not ours)."""
        c = self.client
        info = RadioInfo(simulated=self.simulated)
        try:
            ti = c.control(K.OP_GET_INFO, timeout=self.info_timeout)
            ti = K.TncInfo.unpack(ti)
            info.firmware, info.profile, info.protocol_version = ti.firmware, ti.profile, ti.protocol_version
            info.capabilities, info.max_tx_seconds, info.channel_can = ti.capabilities, ti.max_tx_seconds, \
                ti.channel_can
            info.gw_ext_version, info.host_role = ti.gw_ext_version, None     # a new session: no role declared yet
            if ti.own_src:
                from m17link.bearer import decode_callsign
                info.own_src = decode_callsign(ti.own_src)
            st = c.get_status(timeout=self.info_timeout)
            info.status_ext = int(st.get("status_ext", 0) or 0)
            info.supported = bool(ti.capabilities & K.CAP_TX_PACKET or ti.capabilities & K.CAP_RX_PACKET)
            if not info.supported:
                info.problem = "the radio reports neither packet receive nor packet transmit"
            if info.capabilities & K.CAP_SIMULATION and not self.simulated:
                info.problem = "the device says it is a simulation, but the gateway is configured for a radio"
                info.supported = False
            self._note_status(st)
        except (TimeoutError, ControlError, ValueError, TransportError, OSError) as e:
            info.supported = False
            info.problem = f"no M17Link control answer ({e}): firmware without the M17Link extension, or not a radio"
        self.info = info
        self._emit("info", info)
        if info.supported:
            self._set("connected")
        else:
            # never drive firmware we do not understand: close it and look again later (it may be re-flashed)
            self._set("unsupported", info.problem)
            self._unsupported_retry = self._clock() + 30.0
            self.m.disconnect()
            self.client = None

    def _note_status(self, st: dict) -> None:
        prev = self._last_counters
        if prev and st.get("tx_bursts", 0) < prev.get("tx_bursts", 0):
            self.state.restarts_seen += 1     # counters went backwards: the radio restarted (or was power cycled)
            self.m.assoc.reset()
            self.info.rx_events = False
            self._emit("restart")
        self._last_counters = {k: st.get(k, 0) for k in ("tx_bursts", "tx_refused", "dropped_rx_frames")}
        self.state.status = st
        self.state.last_status_at = time.time()
        self._emit("status", st)

    # ---- the pump (GatewayCore's thread) ---------------------------------------------------------------------
    def process(self) -> None:
        if self.state.connection == "unsupported":
            if self._clock() >= self._unsupported_retry:
                self.start()
            return
        before = self.m.radio
        self.m.process(budget=0.02)
        if self.m.radio is not before and self.m.radio:
            self._note_status(self.m.radio)

    # ---- what the gateway asks -------------------------------------------------------------------------------
    @property
    def connected(self) -> bool:
        return self.state.connection == "connected"

    @property
    def armed(self) -> bool:
        return bool(self.state.status.get("armed")) and self.connected and not self.stale

    @property
    def tx_inhibit(self) -> bool | None:
        return self.state.status.get("tx_inhibit")

    @property
    def stale(self) -> bool:
        return self.connected and time.time() - self.state.last_status_at > STALE_S

    def compose_and_submit(self, dst: str, text: str, receipt: bool) -> int:
        """Hand one authorized message to the SDK. Raises MessengerError when the SDK refuses it."""
        local = self.m.compose(dst, text, receipt=receipt)
        try:
            self.m.submit(local)
        except MessengerError:
            self.m.cancel(local)
            raise
        return local

    def compose_host_and_submit(self, dst: str, text: str, receipt: bool, wire_id: int) -> int:
        """Like ``compose_and_submit`` with a Gateway-chosen wire id (G-5): a repeat passes the same id again."""
        local = self.m.compose_host(dst, text, receipt, wire_id)
        try:
            self.m.submit(local)
        except MessengerError:
            self.m.cancel(local)
            raise
        return local

    def compose_ack_and_submit(self, dst: str, acked: int, result: int) -> int:
        """One VD type 6 receipt with an explicit result (0 ok, 1 duplicate, 2 rejected), authorized by the caller."""
        local = self.m.compose_ack(dst, acked, result)
        try:
            self.m.submit(local)
        except MessengerError:
            self.m.cancel(local)
            raise
        return local

    def compose_vd_and_submit(self, dst: str, raw: bytes) -> int:
        """One ready VD message (RC2.3 C4B return telemetry) to one station: no receipt, never repeated."""
        local = self.m.compose_vd(dst, raw)
        try:
            self.m.submit(local)
        except MessengerError:
            self.m.cancel(local)
            raise
        return local

    def get_device_record(self, timeout: float = 1.0) -> bytes:
        """GET_DEVICE (opcode 0x0A, capability bit 13): the raw read-only status record. Raises ControlError / TimeoutError."""
        if not self.connected or self.client is None:
            raise MessengerError("not connected to the radio")
        return self.client.control(0x0A, timeout=timeout)

    def declare_role(self, role: int) -> int | None:
        """GET_INFO with the host-role argument. Returns the role the radio echoed (None: it does not report one, i.e. no
        GATEWAY_META). Never transmits and never arms. The role lasts until the session ends."""
        if not self.connected or self.client is None:
            raise MessengerError("not connected to the radio")
        ti = self.client.get_info(role=role)
        self.info.gw_ext_version, self.info.host_role = ti.gw_ext_version, ti.host_role
        return ti.host_role

    def request_rx_events(self) -> bool:
        """Ask a radio with CAP_RX_EVENT to name the packet each RX_META measured. The declared role is not touched, nothing is
        armed or sent. It lasts until the radio's session ends, so the caller asks again now and then."""
        if not self.connected or self.client is None or not self.info.capabilities & K.CAP_RX_EVENT:
            return False
        ti = self.client.get_info(features=K.HOST_F_RX_EVENT)
        self.info.rx_events = bool((ti.host_features or 0) & K.HOST_F_RX_EVENT)
        return self.info.rx_events

    def submit_existing(self, local: int) -> None:
        """A message the SDK created itself (a receipt it owes) and the gateway has now authorized."""
        self.m.submit(local)

    def cancel(self, local: int) -> bool:
        hm = self.m.find(local)
        if hm is None or hm.state not in (State.QUEUED, State.SUBMITTED):
            return False
        self.m.cancel(local)
        return True

    def request_arm(self) -> bool:
        """Shows the radio's "Host TX?" question. Returns True only if it is already armed. Never arms it."""
        if not self.connected:
            return False
        return self.m.request_arm()

    def find(self, local: int) -> HostMessage | None:
        return self.m.find(local)

    def known_locals(self) -> set[int]:
        """The local ids the SDK still remembers (its history is bounded)."""
        return {x.local for x in self.m.messages}

    @property
    def next_wire(self) -> int:
        return self.m._next_wire

    @next_wire.setter
    def next_wire(self, v: int) -> None:
        self.m._next_wire = max(1, min(0xFFFF, int(v)))

    def quick_replies_get(self):
        if self.client is None or not (self.info.capabilities & K.CAP_QUICK_REPLIES):
            raise MessengerError("this radio cannot exchange quick replies (capability bit 9 not set)")
        return self.client.quick_replies_get()

    def quick_replies_set(self, doc: dict, limits=None):
        if self.client is None or not (self.info.capabilities & K.CAP_QUICK_REPLIES):
            raise MessengerError("this radio cannot exchange quick replies (capability bit 9 not set)")
        return self.client.quick_replies_set(doc, limits)

    def snapshot(self) -> dict:
        st = self.state.status
        return {"connection": self.state.connection, "since": self.state.since, "transport": self.describe,
                "simulated": self.simulated, "callsign": self.callsign, "info": self.info.to_dict(), "host_role": self.info.host_role, "rx_meta": self.m.rx_meta, "rx_assoc": dict(self.m.assoc.counters), "last_host_vd": self.m.last_host_vd, "rx_meta_count": self.m.rx_meta_count,
                "armed": self.armed, "arm_pending": bool(st.get("arm_pending")), "tx_inhibit": self.tx_inhibit,
                "on_air": st.get("on_air"), "channel_can": st.get("channel_can", self.info.channel_can),
                "status_ext": st.get("status_ext", 0), "stale": self.stale,
                "last_status_age_s": round(time.time() - self.state.last_status_at, 2)
                if self.state.last_status_at else None,
                "last_result": st.get("last_result"), "last_refusal": st.get("last_refusal"),
                "queued": st.get("queued"), "capacity": st.get("capacity"),
                "counters": {k: st.get(k) for k in ("tx_bursts", "tx_refused", "underruns", "dropped_host_frames",
                                                     "dropped_rx_frames", "protocol_violations")},
                "channel_busy": None, "rx_active": None,   # S2-C: not reported until validated on hardware
                "last_error": self.state.last_error or self.m.last_error,
                "restarts_seen": self.state.restarts_seen, "reconnects": self.state.reconnects,
                "sdk_stats": dict(self.m.stats.__dict__)}


def make_transport_factory(cfg, data_dir: str, sim_world=None) -> tuple[Callable[[], Transport], str]:
    r = cfg.radio
    if r.transport == "simulation":
        from m17link.peer_sim import PeerTransport
        if sim_world is None:
            raise ValueError("simulation transport needs a simulation world")
        return (lambda: PeerTransport(sim_world.gateway_radio)), f"simulation:{sim_world.gateway_radio.cfg.callsign}"
    if r.transport == "serial":
        lock_dir = r.lock_dir or os.path.join(data_dir, "run")
        return (lambda: ExclusiveSerialTransport(r.port, r.baudrate, lock_dir=lock_dir)), f"serial:{r.port}"
    host, _, port = r.port.rpartition(":")
    return (lambda: TcpTransport(host, int(port))), f"tcp:{r.port}"
