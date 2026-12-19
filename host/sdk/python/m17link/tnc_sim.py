# SPDX-License-Identifier: MIT
"""Simulated M17 KISS TNC. SYNTHETIC: no radio, no RF.

The simulator behaves like the DM32 KISS interface is specified to behave
(docs/protocol/KISS_INTERFACE.md), so that host software can be developed
and tested before any firmware exists:

* KISS ports 0/1/2 (M17 KISS v0.1) plus the M17Link control extension v1.
* Starts disarmed (no TX). TX_ARM_REQUEST only becomes effective after
  operator_confirm(), which stands for the confirmation on the radio's own
  keypad. TX_DISARM and ABORT always work.
* Bounded queues, a stream underrun watchdog (0-byte port-2 frame), a
  maximum transmission duration, and an RX-only profile.

"Transmission" here means: symbols from the real M17Link Core encoder are
modulated to baseband, passed through a simulated channel (optional AWGN)
and fed into the real M17Link Core receiver, whose output is returned to the
host as KISS frames. Loopback mode echoes our own transmission, like a
second radio listening on the bench.
"""
from __future__ import annotations

import array
import ctypes as C
import random
import time
from collections import deque
from dataclasses import dataclass, field

from . import core
from . import kiss as K

FRAME_SECONDS = 0.040


@dataclass
class SimConfig:
    profile: str = "simulation"
    tx_capable: bool = True          # False models the lab RX-only profile
    max_tx_seconds: float = 10.0     # firmware will use its own limit (RadioFoundry TOT: 180 s)
    underrun_seconds: float = 0.080  # two missed frame slots
    host_queue_frames: int = 64      # bounded stream buffer (about 2.5 s)
    rx_queue_frames: int = 256       # bounded TNC->host queue
    loopback: bool = True
    noise_hz_rms: float = 0.0        # AWGN on the deviation signal
    seed: int = 1
    tnc_id: str = "M17LINK"
    firmware: str = "m17link-sim 0.1.0"
    # Gateway session v1 (docs/protocol/GATEWAY_SESSION_V1.md): GET_DEVICE, and the firmware's rule that a host silent
    # for session_timeout_s loses its session and its TX rights. None: as before (no timeout, no GET_DEVICE)
    device_status: bool = False
    session_timeout_s: float | None = None


@dataclass
class SimCounters:
    rx_frames_in: int = 0
    tx_bursts: int = 0
    tx_refused: int = 0
    tx_aborted: int = 0
    underruns: int = 0
    max_duration_stops: int = 0
    dropped_host_frames: int = 0
    dropped_rx_frames: int = 0
    protocol_violations: int = 0
    stream_frames_bad_crc: int = 0


class SimulatedTNC:
    def __init__(self, config: SimConfig | None = None, clock=time.monotonic):
        self.cfg = config or SimConfig()
        self.clock = clock
        self.dec = K.Decoder()
        self.out: deque[bytes] = deque()
        self.counters = SimCounters()
        self.armed = False
        self.arm_pending = False
        self.rx_invert = False
        self.tx_invert = False
        self.full_duplex = False
        self.txdelay = 0
        self._stream_lsf: bytes | None = None
        self._stream_frames: list[bytes] = []
        self._last_frame_t = 0.0
        self._rng = random.Random(self.cfg.seed)
        self._rx_lsf: bytes | None = None
        self._rx_stream_open = False
        self.channel_log: list[str] = []
        # Gateway session v1 state (device_status): the role is the operator's label, volatile, Handheld at start
        self.role = 0
        self.role_switches = 0
        self.rights_dropped = 0
        self.last_rx_src = None
        self._rx_age_t = 0.0
        self.channel_busy = self.rx_active = self.tx_inhibit = False
        self._last_host_t: float | None = None
        self.host_role = 0              # declared in GET_INFO (1 gateway); forgotten when the session ends
        self.host_role_lost = 0
        self.host_pkt = (0, 0, 0, 0, 0)   # packet_id, result, refusal, vd_type, vd_id of the latest host packet
        self._pkt_n = 0
        self.host_pkt_any = False
        self.rxack = None                  # (acked_id, result, src, time) of the latest receipt for this station

    # ---- host side -------------------------------------------------------
    def write(self, data: bytes) -> None:
        self.poll()
        for f in self.dec.feed(data):
            self._last_host_t = self.clock()
            self._on_frame(f)

    # ---- Gateway session v1 (the operator's side of the radio) -------------
    def set_role(self, role: int) -> bool:
        """The operator selects a role on the radio's keys. Drops TX rights, a pending question and a stream; arms nothing."""
        if role not in (0, 1, 2):
            return False
        if role == self.role:
            return True
        if self.armed or self.arm_pending or self._stream_lsf is not None:
            self.rights_dropped += 1
        self._abort_stream()
        self.armed = self.arm_pending = False
        self.role = role
        self.role_switches += 1
        return True

    def hear(self, src: int) -> None:
        """A station was received (for 'last heard')."""
        self.last_rx_src, self._rx_age_t = src, self.clock()

    def hear_ack(self, src: int, acked_id: int, result: int = 0) -> None:
        """A receipt (VD ack) addressed to this station was received."""
        self.rxack = (acked_id, result, src, self.clock())

    def session_open(self) -> bool:
        if self._last_host_t is None:
            return False
        if self.cfg.session_timeout_s is None:
            return True
        return self.clock() - self._last_host_t <= self.cfg.session_timeout_s

    def _expire_session(self) -> None:
        if self.cfg.session_timeout_s is not None and self._last_host_t is not None and not self.session_open():
            self.armed = self.arm_pending = False          # a host that went silent loses its rights, and never gets them back
            if self.host_role:
                self.host_role_lost += 1                   # the radio acknowledges again, at once
            self.host_role = 0
            self._abort_stream()
            self._last_host_t = None

    def _device_record(self) -> bytes:
        from . import gwsession as G
        sess = self.session_open()
        c = self.counters
        valid = G.V_SESSION | G.V_COUNTERS | G.V_CHANNEL | G.V_INHIBIT | G.V_HOSTROLE | G.V_OWNER
        age = G.AGE_UNKNOWN
        if self.host_pkt_any:
            valid |= G.V_HOSTTX
        rxack = (0xFF, 0, 0, G.AGE_UNKNOWN)
        if self.rxack:
            valid |= G.V_RXACK
            rxack = (self.rxack[1], self.rxack[0], self.rxack[2], int((self.clock() - self.rxack[3]) * 1000))
        if self.last_rx_src is not None:
            valid |= G.V_LAST_RX
            age = int((self.clock() - self._rx_age_t) * 1000)
        auth = (G.AUTH_NO_SESSION if not sess else G.AUTH_INHIBITED if self.tx_inhibit else G.AUTH_ARMED if self.armed
                else G.AUTH_ASKED if self.arm_pending else G.AUTH_NONE)
        flags = ((G.F_SESSION if sess else 0) | (G.F_BUSY if self.channel_busy or self.rx_active else 0)
                 | (G.F_RX if self.rx_active else 0) | (G.F_INHIBIT if self.tx_inhibit else 0))
        counters = {"rx_lsf": 0, "rx_packets": 0, "rx_stream_frames": 0, "tx_packets": c.tx_bursts, "tx_streams": 0,
                    "err_tx_refused": c.tx_refused, "err_stream_aborts": c.tx_aborted,
                    "err_protocol": c.protocol_violations, "err_ring_drops": c.dropped_rx_frames}
        declared = sess and self.host_role == 1
        why = 0
        if sess:
            if declared != (self.role == G.ROLE_GATEWAY):
                why |= G.LINKWHY_MISMATCH
            if self.tx_inhibit:
                why |= G.LINKWHY_INHIBIT
        link = G.LINK_DISCONNECTED if not sess else G.LINK_DEGRADED if why else G.LINK_CONNECTED
        return G.pack_record(valid, self.role, auth, flags, self.host_role if sess else 0, self._caps(),
                             self.last_rx_src or 0, age, counters, self.role_switches, self.rights_dropped,
                             G.OWNER_HOST if declared else G.OWNER_RADIO, link, why, self.host_role_lost,
                             self.host_pkt, rxack)

    def read(self) -> bytes:
        self.poll()
        b = b"".join(self.out)
        self.out.clear()
        return b

    def operator_confirm(self) -> bool:
        """Stands for the operator confirming TX on the radio itself."""
        if self.arm_pending and self.cfg.tx_capable:
            self.armed, self.arm_pending = True, False
            return True
        return False

    def poll(self) -> None:
        """Watchdog: called on every interaction. Terminates an underrun stream."""
        self._expire_session()
        if self._stream_lsf is not None and self.clock() - self._last_frame_t > self.cfg.underrun_seconds:
            self.counters.underruns += 1
            self._transmit_stream(eos_seen=False)
            self._emit(K.PORT_STREAM, b"")  # M17 KISS v0.1: 0-byte frame = early stop

    # ---- internals -------------------------------------------------------
    def _emit(self, port: int, payload: bytes, cmd: int = K.CMD_DATA) -> None:
        if len(self.out) >= self.cfg.rx_queue_frames:
            self.out.popleft()
            self.counters.dropped_rx_frames += 1
        self.out.append(K.encode(port, cmd, payload))

    def _ctl_reply(self, req: K.Control, args: bytes = b"", error: int | None = None) -> None:
        if error is not None:
            msg = K.Control(K.OP_ERROR | K.CTL_RESPONSE, req.seq, bytes([req.opcode, error]))
        else:
            msg = K.Control(req.opcode | K.CTL_RESPONSE, req.seq, args)
        self._emit(0, msg.payload(), K.CMD_SETHARDWARE)

    def _caps(self) -> int:
        c = K.CAP_RX_STREAM | K.CAP_RX_PACKET | K.CAP_BERT | K.CAP_SIMULATION
        if self.cfg.tx_capable:
            c |= K.CAP_TX_STREAM | K.CAP_TX_PACKET
        if self.cfg.device_status:
            c |= K.CAP_DEVICE_STATUS
        return c

    def _on_frame(self, f: K.Frame) -> None:
        self.counters.rx_frames_in += 1
        if f.cmd == K.CMD_SETHARDWARE:
            req = K.Control.parse(f.payload)
            if req is not None and not req.is_response:
                self._on_control(req)
            return  # other vendors' SetHardware payloads are ignored
        if f.cmd == K.CMD_TXDELAY:
            self.txdelay = f.payload[0] if f.payload else 0
            return
        if f.cmd == K.CMD_FULLDUPLEX:
            self.full_duplex = bool(f.payload and f.payload[0])
            return
        if f.cmd != K.CMD_DATA:
            return  # P, SlotTime, TXtail: accepted, no effect in the simulator
        if self._stream_lsf is not None and f.port != K.PORT_STREAM:
            # v0.1: data on another port during a stream terminates it, frame dropped
            self.counters.protocol_violations += 1
            self._abort_stream()
            return
        if f.port == K.PORT_BASIC:
            self._tx_basic(f.payload)
        elif f.port == K.PORT_FULL:
            self._tx_full(f.payload)
        elif f.port == K.PORT_STREAM:
            self._tx_stream_frame(f.payload)
        else:
            self.counters.protocol_violations += 1

    def _on_control(self, req: K.Control) -> None:
        if req.version != K.CTL_VERSION:
            return self._ctl_reply(req, error=K.ERR_VERSION)
        op = req.opcode
        self._expire_session()
        if op == K.OP_GET_DEVICE and self.cfg.device_status:
            if req.args:
                return self._ctl_reply(req, error=K.ERR_BAD_LENGTH)
            return self._ctl_reply(req, self._device_record())      # read only
        if op == K.OP_PING:
            return self._ctl_reply(req, req.args)
        if op == K.OP_GET_INFO:
            if self.cfg.device_status and len(req.args) >= 1:
                self.host_role = req.args[0] if req.args[0] in (0, 1) else 0
            info = K.TncInfo(K.CTL_VERSION, self.cfg.firmware, self._caps(), self.cfg.profile,
                             int(self.cfg.max_tx_seconds))
            return self._ctl_reply(req, info.pack())
        if op == K.OP_GET_STATUS:
            c = self.counters
            st = bytes([int(self.armed), int(self.arm_pending), int(self._stream_lsf is not None)])
            nums = [c.tx_bursts, c.tx_refused, c.underruns, c.dropped_host_frames, c.dropped_rx_frames,
                    c.protocol_violations]
            return self._ctl_reply(req, st + b"".join(n.to_bytes(4, "big") for n in nums))
        if op == K.OP_TX_DISARM:
            self.armed = self.arm_pending = False
            self._abort_stream()
            return self._ctl_reply(req)
        if op == K.OP_TX_ARM_REQUEST:
            if not self.cfg.tx_capable:
                return self._ctl_reply(req, error=K.ERR_NOT_ALLOWED)
            self.arm_pending = True
            return self._ctl_reply(req, bytes([int(self.armed)]))
        if op == K.OP_SET_POLARITY:
            if len(req.args) != 2:
                return self._ctl_reply(req, error=K.ERR_BAD_LENGTH)
            self.rx_invert, self.tx_invert = bool(req.args[0]), bool(req.args[1])
            return self._ctl_reply(req)
        if op == K.OP_ABORT:
            self._abort_stream()
            return self._ctl_reply(req)
        return self._ctl_reply(req, error=K.ERR_UNKNOWN_OPCODE)

    def _tx_allowed(self, seconds: float) -> bool:
        if not (self.cfg.tx_capable and self.armed):
            self.counters.tx_refused += 1
            return False
        if seconds > self.cfg.max_tx_seconds:
            self.counters.max_duration_stops += 1
            self.counters.tx_refused += 1
            return False
        return True

    def _lsf(self, dst: str, stream: bool, data_type: int) -> bytes:
        src = core.addr_encode(self.cfg.tnc_id)
        d = core.addr_encode(dst)
        type_ = (1 if stream else 0) | (data_type << 1)
        return core.lsf_bytes(d, src, type_)

    def _tx_basic(self, payload: bytes) -> None:
        if len(payload) == 0 or len(payload) > K.BASIC_MAX:
            self.counters.protocol_violations += 1
            return
        self._tx_packet(self._lsf("@ALL", False, 1), b"\x00" + payload)

    def _tx_full(self, payload: bytes) -> None:
        if len(payload) < K.LSF_LEN + 3:
            self.counters.protocol_violations += 1
            return
        lsf, body = payload[:K.LSF_LEN], payload[K.LSF_LEN:]
        if not K.lsf_valid(lsf) or K.lsf_is_stream(lsf) or K.crc16(body) != 0 or len(body) > K.FULL_DATA_MAX:
            self.counters.protocol_violations += 1
            return
        self._tx_packet(lsf, body[:-2])

    def _tx_packet(self, lsf: bytes, type_and_data: bytes) -> None:
        nframes = (len(type_and_data) + 2 + 24) // 25
        self._pkt_n = (self._pkt_n + 1) & 0xFF            # wraps through 0 like the radio's counter
        vd = (type_and_data[2], int.from_bytes(type_and_data[4:6], "big")) \
            if len(type_and_data) >= 6 and type_and_data[0] == 0 and type_and_data[1] == 0xD1 else (0, 0)
        if not self._tx_allowed((nframes + 3) * FRAME_SECONDS):
            self.host_pkt_any = True
            self.host_pkt = (self._pkt_n, 6, 1, *vd)      # REFUSED (not armed): never sent
            return
        self.host_pkt_any = True
        self.host_pkt = (self._pkt_n, 8, 0, *vd)              # handed to the TX pipeline (not "aired")
        n = (nframes + 3) * 192
        out = (C.c_int8 * n)()
        k = core.lib.m17_tx_packet_symbols(core.buf(lsf), core.buf(type_and_data), len(type_and_data), out, n)
        self._channel(out, k, "packet")

    def _tx_stream_frame(self, payload: bytes) -> None:
        now = self.clock()
        if self._stream_lsf is None:
            if len(payload) == K.LSF_LEN and K.lsf_valid(payload) and K.lsf_is_stream(payload):
                if not self._tx_allowed(0):
                    return
                self._stream_lsf = bytes(payload)
                self._stream_frames = []
                self._last_frame_t = now
            else:
                self.counters.protocol_violations += 1  # v0.1: ignored until a stream LSF
            return
        try:
            sf = K.StreamFrame.parse(payload)
        except ValueError:
            self.counters.protocol_violations += 1
            return
        if sf.crc_present and not sf.crc_ok:
            self.counters.stream_frames_bad_crc += 1
        if len(self._stream_frames) >= self.cfg.host_queue_frames:
            self.counters.dropped_host_frames += 1
            return
        self._stream_frames.append(sf.payload)
        self._last_frame_t = now
        if (len(self._stream_frames) + 2) * FRAME_SECONDS > self.cfg.max_tx_seconds:
            self.counters.max_duration_stops += 1
            self._transmit_stream(eos_seen=False)
            self._emit(K.PORT_STREAM, b"")
            return
        if sf.eos:
            self._transmit_stream(eos_seen=True)

    def _abort_stream(self) -> None:
        if self._stream_lsf is not None:
            self.counters.tx_aborted += 1
        self._stream_lsf = None
        self._stream_frames = []

    def _transmit_stream(self, eos_seen: bool) -> None:
        lsf, frames = self._stream_lsf, self._stream_frames
        self._stream_lsf, self._stream_frames = None, []
        if lsf is None or not frames or not self.armed:
            return
        # On an early stop (eos_seen False) the core encoder still marks the last
        # buffered frame EOS, so the burst ends cleanly on air.
        n = (len(frames) + 3) * 192
        out = (C.c_int8 * n)()
        k = core.lib.m17_tx_stream_symbols(core.buf(lsf), core.buf(b"".join(frames)), len(frames), out, n)
        self._channel(out, k, "stream")

    def _channel(self, syms, nsym: int, kind: str) -> None:
        if nsym == 0:
            self.counters.tx_refused += 1
            return
        self.counters.tx_bursts += 1
        self.channel_log.append(f"{kind}:{nsym}")
        if not self.cfg.loopback:
            return
        sps = 10
        n = (nsym + 8) * sps
        bb = (C.c_float * n)()
        core.lib.m17_modulate_baseband(syms, nsym, sps, bb, n)
        a = array.array("f", bb)
        sign = -1.0 if self.tx_invert != self.rx_invert else 1.0
        sigma = self.cfg.noise_hz_rms
        g = self._rng.gauss
        if sigma > 0 or sign < 0:
            for i in range(len(a)):
                a[i] = sign * a[i] + (g(0.0, sigma) if sigma else 0.0)
        # quiet channel before and after so acquisition and loss detection behave as on air
        quiet = array.array("f", [g(0.0, sigma) if sigma else 0.0 for _ in range(sps * 192 * 2)])
        rx = core.Receiver(48000.0, sps=sps, on_event=self._on_rx_event)
        rx.feed(quiet)
        rx.feed(a)
        rx.feed(quiet)
        rx.flush()
        rx.close()
        if self._rx_stream_open:
            self._rx_stream_open = False
            self._emit(K.PORT_STREAM, b"")  # lost before EOS

    def _on_rx_event(self, d: dict, ev) -> None:
        e = d["event"]
        if e == "lsf" and d.get("crc_ok"):
            lsf = bytes.fromhex(d["lsf"])
            self._rx_lsf = lsf
            if K.lsf_is_stream(lsf):
                self._emit(K.PORT_STREAM, lsf)
                self._rx_stream_open = True
        elif e == "stream" and self._rx_stream_open and d.get("trusted"):
            cnt = d["lich_cnt"]
            sf = K.StreamFrame(bytes.fromhex(d["lich"])[:5], cnt, d["fn"], d["eos"], bytes.fromhex(d["payload"]))
            self._emit(K.PORT_STREAM, sf.pack())
            if d["eos"]:
                self._rx_stream_open = False
        elif e == "packet" and d.get("crc_ok") and self._rx_lsf is not None:
            data = bytes.fromhex(d["data"])
            self._emit(K.PORT_FULL, self._rx_lsf + data + K.crc16(data).to_bytes(2, "big"))
            if data[:1] == b"\x00":
                self._emit(K.PORT_BASIC, data[1:])
        elif e == "lost" and self._rx_stream_open:
            self._rx_stream_open = False
            self._emit(K.PORT_STREAM, b"")
