# SPDX-License-Identifier: MIT
"""Two (or more) virtual DM32 radios on one simulated channel. PROTOCOL / TRANSPORT SIMULATION: no IQ, no RF.

Every VirtualRadio is a KISS endpoint with the M17Link control extension, so the unchanged SDK (KissClient,
DataOnly, M17PacketBearer, Messenger) can talk to it through ``SimTransport(radio)``. Unlike ``tnc_sim.SimulatedTNC``
(which buffers a whole stream until EOS and pushes it through the real IQ modem), a VirtualRadio models the
firmware's *rolling* stream path, taken from ``firmware/host_interface/m17_tnc.c`` and overlay 0002
(``radio_m17_host_stream_*``):

* the host's stream LSF opens a burst and counts ``tx_bursts`` immediately (as m17_tnc.c does);
* host frames go into an 8-frame ring (``RADIO_M17_HOST_STREAM_FRAMES``); a full ring drops the frame and counts
  ``dropped_host_frames``;
* the modem starts once 2 frames are queued (``radio_m17_host_stream_ready``) and pulls one frame per 40 ms slot;
  an empty ring sends 16 zero bytes and counts ``zero_fill`` (the firmware's ``hs_underruns``, NOT reported over
  KISS GET_STATUS);
* no host frame for 80 ms stops the burst and counts ``underruns`` (the TNC watchdog, reported over KISS);
* a 0-byte host frame during a stream is a protocol violation (it does not end the stream); ABORT does;
* the radio builds the on-air LSF itself: SRC = its own callsign, DST and data type from the host, CAN from its
  channel (the host's CAN is not used), FN counted by the modem from 0.

The channel between radios can lose, burst-lose, corrupt, duplicate, delay and reorder frames, be busy, and every
random choice comes from one seed, so a failing case can be replayed exactly. Serial latency, cable disconnect,
TX refusal, TX timeout and radio restart are injectable per radio.

What this proves: how the host software behaves against the firmware's documented stream rules. What it does not
prove: anything about RF, the real modem's timing, or the real radio's buffering. Never report it as a hardware result.
"""
from __future__ import annotations

import math
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from . import kiss as K
from . import quick_replies as QR
from .bearer import decode_callsign, encode_callsign
from .transport import TransportError

FRAME_S = 0.040
# m17l_msgr.c default_quick, ids 1..8
DEFAULT_QUICK = ("QSL", "On my way", "Call me", "OK", "Standing by", "QRT for now", "Where are you?",
                 "Test, please reply")
RING_FRAMES = 8            # RADIO_M17_HOST_STREAM_FRAMES (overlay 0002)
START_FRAMES = 2           # radio_m17_host_stream_ready(): hs_count() >= 2
UNDERRUN_S = 0.080         # M17_TNC_UNDERRUN_MS
LABEL = "SIMULATION (protocol/transport model, no RF)"


@dataclass
class ChannelModel:
    """What the simulated air does to each frame, per receiver. All probabilities are per frame."""
    loss: float = 0.0
    burst_start: float = 0.0       # Gilbert-Elliott: probability to enter a loss burst
    burst_len: int = 0             # frames lost once a burst starts
    corrupt: float = 0.0           # one payload bit flipped (stream frames have no CRC on air: the app CRC sees it)
    duplicate: float = 0.0
    delay_s: float = 0.0           # fixed propagation/processing delay added to every frame
    jitter_s: float = 0.0          # extra uniform 0..jitter delay (can reorder frames)
    lose_lsf: float = 0.0          # the receiver misses the stream's LSF (and so the whole stream)
    seed: int = 1


@dataclass
class RadioConfig:
    callsign: str
    can: int = 0                   # the channel's CAN (what the radio transmits)
    tx_capable: bool = True
    max_tx_seconds: float = 10.0
    ring_frames: int = RING_FRAMES
    start_frames: int = START_FRAMES
    rx_queue_frames: int = 256     # TNC -> host, oldest dropped
    serial_latency_s: float = 0.0  # host -> radio and radio -> host, each way
    rx_lost_slots: int = 3         # slots without a frame before the receiver reports signal loss (0-byte frame)
    lead_in_slots: int = 2         # preamble + LSF on air before the first data frame (2 x 40 ms)
    firmware: str = "m17link-peer-sim 1.0"
    profile: str = "simulation"
    # SIMULATION FIXTURE for the proposed firmware telemetry (docs/coordination/HOST_FIRMWARE_API_PROPOSAL.md):
    # False = today's firmware (27-byte GET_STATUS, plain GET_INFO); True = the proposed appended fields
    ext_status: bool = False
    status_ext_version: int = 3    # with ext_status: 3 = the integrated firmware's 24 bytes (per-transaction results,
                                   # Phase 9 S2-B); 2 = the 17-byte extension (Session 2, fef59f1);
                                   # 1 = the 12-byte layout Session 1 first proposed
    report_channel: bool = False   # valid bit 0x20: the firmware reports no channel activity (flags reserved)
    watchdog_poll_s: float = 0.020 # m17_tnc_poll runs every 20 ms: the 80 ms watchdog fires after 80-100 ms
    control_ext: bool = True       # False = a plain KISS TNC without the M17Link control extension (no answers)
    # SIMULATION FIXTURE for quick reply sync (QR_GET / QR_SET, capability bit 9; firmware/apps/m17l_qsync.h).
    # False = firmware without it (ERR_UNKNOWN_OPCODE). The limits are the radio's (8 x 24 daily, 12 x 48 msg-long);
    # a SET is applied quick_apply_s later, as the radio's UI task does on its next tick. RAM only, as the radio
    quick_replies: bool = False
    quick_slots: int = 8
    quick_max_bytes: int = 24
    quick_apply_s: float = 0.02


@dataclass
class RadioCounters:
    tx_bursts: int = 0
    tx_refused: int = 0
    underruns: int = 0             # 80 ms watchdog (reported over KISS)
    dropped_host_frames: int = 0
    dropped_rx_frames: int = 0
    protocol_violations: int = 0
    zero_fill: int = 0             # empty ring at a modem slot (firmware hs_underruns; NOT reported over KISS)
    tx_completed: int = 0          # bursts whose last frame went on air (proposed telemetry)
    last_refusal: int = 0          # reason code of the last refusal (kiss.REFUSAL_REASONS)
    last_result: int = 0           # kiss.TX_RESULTS: what became of the latest host TX (status extension v2)
    result_seq: int = 0            # u8, wraps: bumps with every result or refusal
    stream_id: int = 0             # v3: u8, one per stream LSF the TNC handles (accepted or refused)
    stream_result: int = 0         # v3: that stream's result, 0 while it is open or draining
    stream_refusal: int = 0
    stream_drops: int = 0          # v3: its frames refused for a full queue (saturates at 255)
    packet_id: int = 0             # v3: u8, one per packet submission
    packet_result: int = 0
    packet_refusal: int = 0
    max_duration_stops: int = 0
    aborts: int = 0
    frames_aired: int = 0
    packets_aired: int = 0
    rx_streams: int = 0
    rx_frames: int = 0
    rx_packets: int = 0


@dataclass
class _Burst:
    lsf: bytes                     # on-air LSF (built by the radio)
    ring: deque = field(default_factory=deque)
    eos_queued: bool = False
    on_air: bool = False
    fn: int = 0
    next_slot: float = 0.0
    last_host: float = 0.0
    started: float = 0.0
    cancelled: bool = False
    ends_at: float = 0.0           # set when the last frame went out: on air until the end of its slot
    zero_fill0: int = 0            # the radio's zero_fill when the stream began (SENT vs SENT with zero fill)


class Medium:
    """One simplex channel shared by every radio that joins it."""

    def __init__(self, channel: ChannelModel | None = None, clock: Callable[[], float] = time.monotonic,
                 frame_s: float = FRAME_S):
        self.ch = channel or ChannelModel()
        self.clock = clock
        self.frame_s = frame_s
        self.lock = threading.RLock()
        self.radios: list[VirtualRadio] = []
        self.rng = random.Random(self.ch.seed)
        self.busy_until = 0.0          # an external (non-radio) station occupies the channel until then
        self.log: list[tuple] = []     # (t, event, detail) for reproduction
        self._burst_left: dict[str, int] = {}

    def join(self, cfg: RadioConfig) -> "VirtualRadio":
        r = VirtualRadio(cfg, self)
        self.radios.append(r)
        return r

    def busy(self, exclude: "VirtualRadio | None" = None) -> bool:
        now = self.clock()
        return now < self.busy_until or any(r is not exclude and r.on_air() for r in self.radios)

    def occupy(self, seconds: float) -> None:
        """A station outside the simulation transmits: the channel is busy for this long."""
        with self.lock:
            self.busy_until = self.clock() + seconds

    def advance(self) -> None:
        now = self.clock()
        with self.lock:
            for r in self.radios:
                r._advance(now)

    # ---- the air ----------------------------------------------------------------------------------------------
    def _air(self, sender: "VirtualRadio", kind: str, now: float, **kw) -> None:
        self.log.append((round(now, 4), kind, sender.cfg.callsign, kw.get("fn")))
        for r in self.radios:
            if r is sender:
                continue
            self._to(r, kind, now, kw)

    def _to(self, r: "VirtualRadio", kind: str, now: float, kw: dict) -> None:
        ch, rng = self.ch, self.rng
        key = r.cfg.callsign
        if kind == "lsf":
            if rng.random() < ch.lose_lsf:
                self.log.append((round(now, 4), "lost-lsf", key, None))
                return
        elif kind in ("frame", "packet"):
            left = self._burst_left.get(key, 0)
            if left > 0:
                self._burst_left[key] = left - 1
                self.log.append((round(now, 4), "lost-burst", key, kw.get("fn")))
                return
            if ch.burst_len and rng.random() < ch.burst_start:
                self._burst_left[key] = ch.burst_len - 1
                self.log.append((round(now, 4), "lost-burst", key, kw.get("fn")))
                return
            if rng.random() < ch.loss:
                self.log.append((round(now, 4), "lost", key, kw.get("fn")))
                return
            if ch.corrupt and rng.random() < ch.corrupt:
                kw = dict(kw)
                if kind == "frame":
                    p = bytearray(kw["payload"])
                    i = rng.randrange(len(p) * 8)
                    p[i // 8] ^= 1 << (i % 8)
                    kw["payload"] = bytes(p)
                else:
                    kw["corrupt"] = True
                self.log.append((round(now, 4), "corrupt", key, kw.get("fn")))
        copies = 2 if ch.duplicate and kind == "frame" and rng.random() < ch.duplicate else 1
        for _ in range(copies):
            delay = ch.delay_s + (rng.random() * ch.jitter_s if ch.jitter_s else 0.0)
            r._air_in(now + delay, kind, kw)


class VirtualRadio:
    """One simulated DM32 in KISS host mode. Use it with transport.SimTransport(radio)."""

    synthetic = True

    def __init__(self, cfg: RadioConfig, medium: Medium):
        self.cfg, self.medium = cfg, medium
        self.own_addr = encode_callsign(cfg.callsign)
        self.c = RadioCounters()
        self.dec = K.Decoder()
        self.out: deque = deque()          # (release_time, kiss bytes)
        self.inbox: deque = deque()        # host bytes in transit: (release_time, bytes)
        self.air_pending: list = []        # (time, seq, kind, kw) frames arriving from the air
        self._air_seq = 0
        self.armed = False
        self.arm_pending = False
        self.inhibit = False               # TX inhibit (operator / profile): every TX refused
        self.refuse_tx = False             # fault: the radio refuses every TX (e.g. not an M17 channel)
        self.refuse_when_busy = True       # the radio does not key over another station
        self.stuck_tx = False              # fault: the transmitter never ends a burst on its own (only ABORT stops it)
        self.unplugged = False
        self.burst: _Burst | None = None
        self.rx_open = False
        self.rx_lsf: bytes | None = None
        self.rx_last = 0.0
        self.rx_bad_frames = 0
        self.ring_min, self.ring_max = 1 << 30, 0     # true ring depth seen by the modem (simulation insight)
        self._next_poll = 0.0
        # quick replies (m17l_msgr defaults, ids 1..8) and the QR exchange: RAM only, so a restart brings them back
        self.quick = [(i + 1, t.encode()) for i, t in enumerate(DEFAULT_QUICK[:cfg.quick_slots])]
        self.qr_pending: tuple | None = None   # (due time, record)
        self.qr_seq = 0
        self.qr_status = QR.STATUS_NONE

    # ---- operator / fault controls (each stands for something done on the radio or to the cable) ------------------
    def operator_confirm(self) -> bool:
        """The operator answers Yes to the radio's Host TX question."""
        with self.medium.lock:
            if self.arm_pending and self.cfg.tx_capable:
                self.armed, self.arm_pending = True, False
                return True
            return False

    confirm = operator_confirm

    def operator_decline(self) -> None:
        with self.medium.lock:
            self.arm_pending = False

    def unplug(self, down: bool = True) -> None:
        self.unplugged = down

    def restart(self) -> None:
        """Power cycle: disarmed, queues and streams gone, counters reset (like a fresh boot)."""
        with self.medium.lock:
            self.__init__(self.cfg, self.medium)

    def on_air(self) -> bool:
        return self.burst is not None and self.burst.on_air

    def status(self) -> dict:
        return {"callsign": self.cfg.callsign, "armed": self.armed, "on_air": self.on_air(),
                "counters": dict(self.c.__dict__), "label": LABEL}

    # ---- KISS byte interface (SimTransport calls these) -----------------------------------------------------------
    def write(self, data: bytes) -> None:
        if self.unplugged:
            raise TransportError("simulated cable unplugged")
        now = self.medium.clock()
        with self.medium.lock:
            if self.cfg.serial_latency_s:
                self.inbox.append((now + self.cfg.serial_latency_s, bytes(data)))
            else:
                for f in self.dec.feed(data):
                    self._on_frame(f, now)
        self.medium.advance()

    def read(self) -> bytes:
        if self.unplugged:
            raise TransportError("simulated cable unplugged")
        self.medium.advance()
        now = self.medium.clock()
        with self.medium.lock:
            out = []
            while self.out and self.out[0][0] <= now:
                out.append(self.out.popleft()[1])
            return b"".join(out)

    def poll(self) -> None:
        self.medium.advance()

    # ---- internals ----------------------------------------------------------------------------------------------
    def _emit(self, port: int, payload: bytes, cmd: int = K.CMD_DATA, now: float | None = None) -> None:
        now = self.medium.clock() if now is None else now
        if len(self.out) >= self.cfg.rx_queue_frames:
            self.out.popleft()
            self.c.dropped_rx_frames += 1
        self.out.append((now + self.cfg.serial_latency_s, K.encode(port, cmd, payload)))

    def _reply(self, req: K.Control, args: bytes = b"", error: int | None = None) -> None:
        if error is not None:
            msg = K.Control(K.OP_ERROR | K.CTL_RESPONSE, req.seq, bytes([req.opcode, error]))
        else:
            msg = K.Control(req.opcode | K.CTL_RESPONSE, req.seq, args)
        self._emit(0, msg.payload(), K.CMD_SETHARDWARE)

    def _caps(self) -> int:
        c = K.CAP_RX_STREAM | K.CAP_RX_PACKET | K.CAP_SIMULATION
        if self.cfg.tx_capable:
            c |= K.CAP_TX_STREAM | K.CAP_TX_PACKET
        if self.cfg.quick_replies:
            c |= K.CAP_QUICK_REPLIES
        return c

    def _on_frame(self, f: K.Frame, now: float) -> None:
        if f.cmd == K.CMD_SETHARDWARE:
            req = K.Control.parse(f.payload)
            if req is not None and not req.is_response and self.cfg.control_ext:
                self._on_control(req, now)
            return
        if f.cmd != K.CMD_DATA:
            return
        if self.burst is not None and f.port != K.PORT_STREAM:
            self.c.protocol_violations += 1
            self._stop_burst(cancel=True)
            return
        if f.port == K.PORT_STREAM:
            self._host_stream(f.payload, now)
        elif f.port == K.PORT_FULL:
            self._host_packet(f.payload, now)
        else:
            self.c.protocol_violations += 1

    def _on_control(self, req: K.Control, now: float) -> None:
        if req.version != K.CTL_VERSION:
            return self._reply(req, error=K.ERR_VERSION)
        op = req.opcode
        if op == K.OP_PING:
            return self._reply(req, req.args)
        if op == K.OP_GET_INFO:
            info = K.TncInfo(K.CTL_VERSION, self.cfg.firmware, self._caps(), self.cfg.profile,
                             int(self.cfg.max_tx_seconds))
            if self.cfg.ext_status:
                info.channel_can, info.own_src = self.cfg.can, self.own_addr
                info.capabilities |= K.CAP_STATUS_EXT
            return self._reply(req, info.pack())
        if op == K.OP_GET_STATUS:
            c = self.c
            # byte 2 is m17_tnc.c's `t->state == M17_TNC_STREAM`: it drops when the TNC takes the EOS frame, while
            # the modem may still be airing the ring (hs_on_air). Only the proposed extension reports on_air.
            b = self.burst
            st = bytes([int(self.armed), int(self.arm_pending),
                        int(b is not None and not b.eos_queued and not b.ends_at)])
            # (byte 2 as the firmware: the TNC leaves STREAM when it takes the EOS frame)
            nums = [c.tx_bursts, c.tx_refused, c.underruns, c.dropped_host_frames, c.dropped_rx_frames,
                    c.protocol_violations]
            body = st + b"".join(n.to_bytes(4, "big") for n in nums)
            if self.cfg.ext_status:
                body += K.pack_status_ext(
                    b is not None, self.inhibit or not self.cfg.tx_capable, self.medium.busy(exclude=self),
                    self.rx_open, c.zero_fill, c.tx_completed, self.cfg.can, c.last_refusal,
                    version=self.cfg.status_ext_version, last_result=c.last_result, result_seq=c.result_seq,
                    queued=len(b.ring) if b is not None else 0, capacity=self.cfg.ring_frames,
                    valid=0x1F | (0x20 if self.cfg.report_channel else 0), stream_id=c.stream_id,
                    stream_result=c.stream_result, stream_refusal=c.stream_refusal, stream_drops=c.stream_drops,
                    packet_id=c.packet_id, packet_result=c.packet_result, packet_refusal=c.packet_refusal)
            return self._reply(req, body)
        if op == K.OP_TX_DISARM:
            self.armed = self.arm_pending = False
            self._stop_burst(cancel=True)
            return self._reply(req)
        if op == K.OP_TX_ARM_REQUEST:
            if not self.cfg.tx_capable:
                return self._reply(req, error=K.ERR_NOT_ALLOWED)
            self.arm_pending = not self.armed
            return self._reply(req, bytes([int(self.armed)]))
        if op == K.OP_ABORT:
            if self.burst is not None:
                self.c.aborts += 1
            self._stop_burst(cancel=True)
            return self._reply(req)
        if op == K.OP_SET_POLARITY:
            return self._reply(req) if len(req.args) == 2 else self._reply(req, error=K.ERR_BAD_LENGTH)
        if op in (K.OP_QR_GET, K.OP_QR_SET) and self.cfg.quick_replies:
            return self._on_quick(req, now)
        return self._reply(req, error=K.ERR_UNKNOWN_OPCODE)

    def _quick_record(self) -> bytes:
        """m17l_quick_encode: the list in slot order with this radio's limits."""
        body = bytearray(QR.RECORD_MAGIC + bytes([QR.RECORD_VERSION, len(self.quick), self.cfg.quick_max_bytes,
                                                  self.cfg.quick_slots]))
        for rid, raw in self.quick:
            body += bytes([rid, len(raw)]) + raw
        return bytes(body) + QR.crc16(bytes(body)).to_bytes(2, "big")

    def _on_quick(self, req: K.Control, now: float) -> None:
        """m17_tnc.c QR_GET / QR_SET over m17l_qsync: checked whole at SET, applied later, read back by GET."""
        if req.opcode == K.OP_QR_GET:
            if req.args:
                return self._reply(req, error=K.ERR_BAD_LENGTH)
            flags = QR.F_PENDING if self.qr_pending else 0
            head = bytes([QR.QSYNC_VERSION, flags, self.qr_seq, self.qr_status])
            return self._reply(req, head if self.qr_pending else head + self._quick_record())
        if not req.args:
            return self._reply(req, error=K.ERR_BAD_LENGTH)
        st = QR.check_record(req.args, self.cfg.quick_slots, self.cfg.quick_max_bytes)
        if st:
            return self._reply(req, bytes([st, 0]))
        if self.qr_pending:
            return self._reply(req, error=K.ERR_BUSY)
        self.qr_seq = (self.qr_seq + 1) & 0xFF
        self.qr_pending = (now + self.cfg.quick_apply_s, bytes(req.args))
        return self._reply(req, bytes([0, self.qr_seq]))

    def _quick_apply(self) -> None:
        _, rec = self.qr_pending
        self.qr_pending = None
        self.qr_status = QR.check_record(rec, self.cfg.quick_slots, self.cfg.quick_max_bytes)
        if self.qr_status == 0:
            doc = QR.from_record(rec)
            self.quick = [(r["id"], r["text"].encode()) for r in doc["replies"]]

    def _result(self, code: int, refusal: int = 0) -> None:
        """m17_tnc.c set_result(): the latest TX's outcome, and a new result_seq (u8, wraps)."""
        self.c.last_result = code
        if refusal:
            self.c.last_refusal = refusal
        self.c.result_seq = (self.c.result_seq + 1) & 0xFF

    def _stream_result(self, code: int, refusal: int = 0) -> None:
        """v3: the result of stream `stream_id` (and v2's shared fields, as before)."""
        self._result(code, refusal)
        self.c.stream_result, self.c.stream_refusal = code, refusal

    def _packet_result(self, code: int, refusal: int = 0) -> None:
        """v3: a new packet transaction and its result (and v2's shared fields)."""
        self._result(code, refusal)
        self.c.packet_id = (self.c.packet_id + 1) & 0xFF
        self.c.packet_result, self.c.packet_refusal = code, refusal

    def _refuse(self, why: int, kind: str = "") -> None:
        self.c.tx_refused += 1
        if kind == "stream":
            self._stream_result(6, why)
        elif kind == "packet":
            self._packet_result(6, why)
        else:
            self._result(6, why)                           # a second LSF while a stream is on air: v2 fields only

    def _tx_allowed(self, lsf: bytes, kind: str = "") -> bool:
        """In the firmware's order: TNC checks (profile, armed, callsign), TX inhibit (arming is still accepted), source
        callsign, encryption, then the radio's own checks (CAN of the channel, busy channel)."""
        src = int.from_bytes(lsf[6:12], "big")
        can = (int.from_bytes(lsf[12:14], "big") >> 7) & 0xF
        why = (8 if not self.cfg.tx_capable else 1 if not self.armed else 5 if self.refuse_tx else
               2 if self.inhibit else 4 if src != self.own_addr else 6 if lsf[13] & 0x18 else
               10 if can != self.cfg.can else
               3 if self.refuse_when_busy and self.medium.busy(exclude=self) else 0)
        if why:
            self._refuse(why, kind)
        return not why

    def _air_lsf(self, host_lsf: bytes) -> bytes:
        """The radio's own LSF: its callsign, the host's DST and data type, the channel's CAN."""
        typ = int.from_bytes(host_lsf[12:14], "big")
        typ = (typ & ~(0xF << 7)) | ((self.cfg.can & 0xF) << 7)
        body = host_lsf[0:6] + self.own_addr.to_bytes(6, "big") + typ.to_bytes(2, "big") + bytes(14)
        return K.lsf_finalize(body)

    def _host_stream(self, p: bytes, now: float) -> None:
        b = self.burst
        if b is not None and (b.ends_at or b.eos_queued):
            # m17_tnc.c returns to IDLE when it takes the EOS frame, but the modem is still airing the ring:
            # a new stream LSF is refused (radio_m17_stream_tx_prepare: hs_on_air), other frames are violations
            if len(p) == K.LSF_LEN:
                self._refuse(7)
            else:
                self.c.protocol_violations += 1
            return
        if b is None:
            if len(p) != K.LSF_LEN or not K.lsf_valid(p) or not K.lsf_is_stream(p):
                self.c.protocol_violations += 1
                return
            c = self.c                               # v3: a new stream transaction, accepted or refused
            c.stream_id = (c.stream_id + 1) & 0xFF
            c.stream_result = c.stream_refusal = c.stream_drops = 0
            if not self._tx_allowed(p, "stream"):
                return
            self.burst = _Burst(self._air_lsf(p), last_host=now, started=now, zero_fill0=self.c.zero_fill)
            self.c.tx_bursts += 1
            return
        try:
            f = K.StreamFrame.parse(p)
        except ValueError:
            self.c.protocol_violations += 1      # includes the 0-byte "stop" some hosts send: not a stop here
            return
        if f.crc_present and not f.crc_ok:
            self.c.protocol_violations += 1
            return
        b.last_host = now
        if (b.fn + len(b.ring) + 2) * self.medium.frame_s > self.cfg.max_tx_seconds:
            self.c.max_duration_stops += 1
            self._stop_burst(cancel=True, result=5, refusal=9)
            return
        if b.eos_queued or len(b.ring) >= self.cfg.ring_frames:
            self.c.dropped_host_frames += 1
            self.c.last_refusal = 11                       # queue full: result_seq moves, last_result does not
            self.c.result_seq = (self.c.result_seq + 1) & 0xFF
            self.c.stream_drops = min(255, self.c.stream_drops + 1)   # v3: counted against the stream, not a result
            return
        b.ring.append(f.payload)
        self.ring_max = max(self.ring_max, len(b.ring))
        b.eos_queued = f.eos
        if not b.on_air and (len(b.ring) >= self.cfg.start_frames or b.eos_queued):
            b.on_air = True
            b.next_slot = now + self.cfg.lead_in_slots * self.medium.frame_s
            self.medium._air(self, "lsf", now, lsf=b.lsf)

    def _host_packet(self, p: bytes, now: float) -> None:
        if len(p) < K.LSF_LEN + 3 or not K.lsf_valid(p[:K.LSF_LEN]) or K.lsf_is_stream(p[:K.LSF_LEN]) or \
                K.crc16(p[K.LSF_LEN:]) != 0 or len(p) - K.LSF_LEN > K.FULL_DATA_MAX:
            self.c.protocol_violations += 1
            return
        if not self._tx_allowed(p[:K.LSF_LEN], "packet"):
            return
        self.c.tx_bursts += 1
        self.c.packets_aired += 1
        self._packet_result(8)                              # packet handed to the TX pipeline
        self.medium._air(self, "packet", now, lsf=self._air_lsf(p[:K.LSF_LEN]), body=p[K.LSF_LEN:-2])

    def _stop_burst(self, cancel: bool, result: int = 3, refusal: int = 0) -> None:
        b = self.burst
        if b is None:
            return
        if cancel:
            # during the stream: its result; after the EOS frame (draining) the host's ABORT or disarm stops the
            # radio's drain: m17_tnc.c stream_stop() reports ABORTED (3) then, as it does mid-stream
            self._stream_result(result, refusal) if not (b.ends_at or b.eos_queued) else self._stream_result(3)
        if b.on_air and cancel:
            # the engine sends one more (zero) frame marked EOS, then stops
            self.medium._air(self, "frame", self.medium.clock(), fn=b.fn, eos=True, payload=bytes(16), lsf=b.lsf)
            self.c.frames_aired += 1
        self.burst = None

    def _advance(self, now: float) -> None:
        if self.qr_pending and now >= self.qr_pending[0]:
            self._quick_apply()
        # host bytes delayed by the simulated serial line
        while self.inbox and self.inbox[0][0] <= now:
            t, data = self.inbox.popleft()
            for f in self.dec.feed(data):
                self._on_frame(f, t)
        b = self.burst
        if b is not None and b.ends_at:
            if now >= b.ends_at and not self.stuck_tx:
                self.burst = None
                self.c.tx_completed += 1                    # the drain is over: m17_tnc_poll reports the end
                self._stream_result(2 if self.c.zero_fill != b.zero_fill0 else 1)
            b = None
        poll = self.cfg.watchdog_poll_s
        polled = not poll or now >= self._next_poll
        if polled and poll:
            self._next_poll = now - (now % poll) + poll
        if b is not None:
            if polled and not b.eos_queued and now - b.last_host > UNDERRUN_S:
                self.c.underruns += 1
                self._stop_burst(cancel=True, result=4)
            elif b.on_air:
                fs = self.medium.frame_s
                while self.burst is b and not b.ends_at and now >= b.next_slot:
                    if b.ring:
                        payload = b.ring.popleft()
                        self.ring_min = min(self.ring_min, len(b.ring) + 1)   # depth seen at the slot
                    else:
                        payload = bytes(16)
                        self.c.zero_fill += 1
                        self.ring_min = 0
                    last = b.eos_queued and not b.ring
                    self.medium._air(self, "frame", b.next_slot, fn=b.fn, eos=last, payload=payload, lsf=b.lsf)
                    self.c.frames_aired += 1
                    b.fn += 1
                    b.next_slot += fs
                    if last:
                        b.ends_at = b.next_slot
                    elif (b.fn + 1) * fs > self.cfg.max_tx_seconds:
                        self.c.max_duration_stops += 1
                        self._stop_burst(cancel=True, result=5, refusal=9)
        # frames arriving from the air
        if self.air_pending:
            self.air_pending.sort(key=lambda x: (x[0], x[1]))
            while self.air_pending and self.air_pending[0][0] <= now:
                t, _, kind, kw = self.air_pending.pop(0)
                self._rx(kind, kw, t)
        if self.rx_open and now - self.rx_last > self.cfg.rx_lost_slots * self.medium.frame_s:
            self.rx_open = False
            self._emit(K.PORT_STREAM, b"", now=now)          # signal lost before EOS

    def _air_in(self, t: float, kind: str, kw: dict) -> None:
        self._air_seq += 1
        self.air_pending.append((t, self._air_seq, kind, kw))

    def _rx(self, kind: str, kw: dict, t: float) -> None:
        if kind == "lsf":
            if self.rx_open:
                self._emit(K.PORT_STREAM, b"", now=t)        # a new stream replaced an unfinished one
            self.rx_lsf, self.rx_open, self.rx_last = kw["lsf"], True, t
            self.c.rx_streams += 1
            self._emit(K.PORT_STREAM, kw["lsf"], now=t)
        elif kind == "frame":
            if not self.rx_open or kw["lsf"] != self.rx_lsf:
                return                                       # no LSF heard for this stream (no late entry here)
            fn = kw["fn"]
            cnt = fn % 6
            sf = K.StreamFrame(K.lich_chunk(kw["lsf"], cnt), cnt, fn, kw["eos"], kw["payload"])
            self.c.rx_frames += 1
            self.rx_last = t
            self._emit(K.PORT_STREAM, sf.pack(), now=t)
            if kw["eos"]:
                self.rx_open = False
        elif kind == "packet":
            if kw.get("corrupt"):
                return                                       # the packet CRC fails: the radio drops it
            body = kw["body"]
            self.c.rx_packets += 1
            self._emit(K.PORT_FULL, kw["lsf"] + body + K.crc16(body).to_bytes(2, "big"), now=t)

    # ---- a station outside the host's control (e.g. someone talking in voice) ---------------------------------------
    def air_stream(self, dst: str, payloads: list[bytes], data_type: int = 2) -> None:
        """Transmit a whole stream from this radio's own keypad/mic (not from the host): for mixed-traffic tests."""
        with self.medium.lock:
            now = self.medium.clock()
            typ = 1 | ((data_type & 3) << 1) | ((self.cfg.can & 0xF) << 7)
            lsf = K.lsf_finalize(encode_callsign(dst).to_bytes(6, "big") + self.own_addr.to_bytes(6, "big") +
                                 typ.to_bytes(2, "big") + bytes(14))
            self.medium._air(self, "lsf", now, lsf=lsf)
            for i, p in enumerate(payloads):
                self.medium._air(self, "frame", now + i * self.medium.frame_s, fn=i, eos=i == len(payloads) - 1,
                                 payload=bytes(p), lsf=lsf)


def pair(a: str = "N0AAA", b: str = "N0BBB", channel: ChannelModel | None = None, can: int = 0,
         clock: Callable[[], float] = time.monotonic, **radio_kw) -> tuple[Medium, VirtualRadio, VirtualRadio]:
    """Two radios on one channel: the usual starting point."""
    m = Medium(channel, clock=clock)
    return m, m.join(RadioConfig(a, can=can, **radio_kw)), m.join(RadioConfig(b, can=can, **radio_kw))


class ManualClock:
    """A clock tests advance by hand: deterministic, no sleeping."""

    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


def describe(lsf: bytes) -> str:
    return (f"{decode_callsign(int.from_bytes(lsf[6:12], 'big'))} -> "
            f"{decode_callsign(int.from_bytes(lsf[0:6], 'big'))}")


class PeerTransport:
    """transport.Transport for a VirtualRadio (needs no C library, unlike transport.SimTransport)."""

    is_open = False

    def __init__(self, radio: VirtualRadio):
        self.radio = radio

    def open(self) -> None:
        if self.radio.unplugged:
            raise TransportError("simulated cable unplugged")
        self.is_open = True

    def close(self) -> None:
        self.is_open = False

    def write(self, data: bytes) -> None:
        if not self.is_open:
            raise TransportError("not open")
        self.radio.write(data)

    def read(self, timeout: float) -> bytes:
        if not self.is_open:
            raise TransportError("not open")
        b = self.radio.read()
        if not b and timeout > 0:
            time.sleep(min(timeout, 0.002))
        return b

    def describe(self) -> str:
        return f"sim-peer:{self.radio.cfg.callsign}"


class _NullTransport:
    is_open = True

    def open(self): ...
    def close(self): ...
    def write(self, data): ...
    def read(self, timeout): return b""


class ProtocolHarness:
    """Deterministic, single-threaded DATA ONLY run: a modelled host sender -> radio A -> channel -> radio B -> the
    SDK's real KISS parser and DataOnly receiver. A ManualClock replaces time, so 1000 transfers take seconds and any
    failure replays exactly from (seed, parameters). PROTOCOL SIMULATION ONLY.

    The sender models the SDK's host pacing with three knobs: lead (frames written before pacing starts),
    drift_s (extra delay added per frame, cumulative: the current SDK's relative sleep) and jitter_s (random extra
    delay per frame, from the seed).
    """

    def __init__(self, seed: int = 1, channel: ChannelModel | None = None, own: str = "N0AAA", peer: str = "N0BBB",
                 can: int = 0, rx_can: int | None = None, lead: int = 3, drift_s: float = 0.0, jitter_s: float = 0.0,
                 step_s: float = 0.005, **radio_kw):
        from .client import KissClient
        from .data_only import DataOnly
        self.clock = ManualClock()
        ch = channel or ChannelModel()
        ch.seed = seed
        self.medium, self.a, self.b = pair(own, peer, ch, can=can, clock=self.clock, **radio_kw)
        self.a.armed = True                 # harness shortcut for the operator's confirmation on radio A
        self.own, self.peer, self.can = own, peer, can
        self.lead, self.drift_s, self.jitter_s, self.step_s = lead, drift_s, jitter_s, step_s
        self.rng = random.Random(seed ^ 0x5EED)
        self.rx_client = KissClient(_NullTransport())
        self.rx = DataOnly(self.rx_client, peer, can if rx_can is None else rx_can)

    def _pump(self) -> None:
        self.medium.advance()
        data = self.b.read()
        if data:
            for f in self.rx_client._dec.feed(data):
                self.rx_client._dispatch(f)
        while True:
            ev = self.rx_client.get_event(timeout=0)
            if ev is None:
                break
            self.rx._on_event(ev)

    def run(self, until: float) -> None:
        while self.clock() < until:
            self.clock.advance(self.step_s)
            self._pump()

    def write(self, port: int, payload: bytes) -> None:
        self.a.write(K.encode(port, K.CMD_DATA, payload))

    def send_paced(self, data: bytes, pacer: str = "sdk", lead: int = 3, overshoot_s: float = 0.0,
                   jitter_s: float = 0.0, granularity_s: float = 0.0, stalls: dict | None = None,
                   settle_s: float = 0.6, cancel_at: int | None = None) -> tuple[bytes | None, dict]:
        """Send one datagram with the SDK's real pacer code (m17link.pacing) on this harness's manual clock.

        The host scheduler is modelled on every sleep() call: the sleep lasts the requested time rounded up to
        `granularity_s` (e.g. 0.015625 for a coarse Windows timer), plus `overshoot_s`, plus uniform 0..`jitter_s`,
        plus a one-off stall from `stalls` ({frames_written: seconds}) the first time the pacer sleeps after that many
        frames. pacer="legacy" runs the pre-CR-001 algorithm. Returns (delivered payload or None, metrics)."""
        from . import pacing as PC
        from .bearer import make_lsf, stream_frame_payloads
        lsf = make_lsf(self.peer, self.own, stream=True, data_type=1, can=self.can)
        raw = K.stream_frames(lsf, stream_frame_payloads(data))
        stalls = dict(stalls or {})
        written = {"n": 0}

        def write(f):
            self.write(K.PORT_STREAM, f)
            written["n"] += 1

        def sleep(sec):
            d = sec
            if granularity_s:
                d = max(1, math.ceil(d / granularity_s - 1e-9)) * granularity_s
            d += overshoot_s + (self.rng.random() * jitter_s if jitter_s else 0.0)
            d += stalls.pop(written["n"], 0.0)
            self.run(self.clock() + d)

        cancelled = (lambda: written["n"] >= cancel_at) if cancel_at is not None else (lambda: False)
        cls = PC.LegacyRelativePacer if pacer == "legacy" else PC.StreamPacer
        z0, d0, u0 = self.a.c.zero_fill, self.a.c.dropped_host_frames, self.a.c.underruns
        self.a.ring_min, self.a.ring_max = 1 << 30, 0
        self.write(K.PORT_STREAM, lsf)
        p = cls(write, lead=lead, clock=self.clock, sleep=sleep, cancelled=cancelled)
        p.start()
        p.run(raw)
        t_end_host = self.clock()
        # let the radio finish: until its burst is gone, then settle
        while self.a.burst is not None and self.clock() < t_end_host + 15:
            self.run(self.clock() + self.step_s)
        t_air_end = self.clock()
        self.run(self.clock() + settle_s)
        d = self.rx.receive(0)
        st = p.stats
        m = st.summary()
        m.update(radio_zero_fill=self.a.c.zero_fill - z0, radio_dropped=self.a.c.dropped_host_frames - d0,
                 radio_underruns=self.a.c.underruns - u0,
                 radio_ring_min=None if self.a.ring_max == 0 else min(self.a.ring_min, self.a.ring_max),
                 radio_ring_max=self.a.ring_max, completion_s=round(t_air_end - st.started, 4),
                 ok=d is not None and d.payload == data)
        m["goodput_bps"] = round(8 * len(data) / m["completion_s"], 1) if m["ok"] and m["completion_s"] else 0.0
        return (d.payload if d else None), m

    def send(self, data: bytes, dst: str | None = None, data_type: int = 1, frames: list[bytes] | None = None,
             host_lsf: bytes | None = None, settle_s: float = 0.6) -> bytes | None:
        """Send one datagram like M17StreamBearer would; returns what the receiving DataOnly delivered (or None)."""
        from .bearer import make_lsf, stream_frame_payloads
        lsf = host_lsf or make_lsf(dst or self.peer, self.own, stream=True, data_type=data_type, can=self.can)
        raw = frames if frames is not None else K.stream_frames(lsf, stream_frame_payloads(data))
        self.write(K.PORT_STREAM, lsf)
        t0 = self.clock()
        late = 0.0
        for i, f in enumerate(raw):
            late += self.drift_s                                  # cumulative (relative sleep)
            jit = self.rng.random() * self.jitter_s if self.jitter_s else 0.0   # per frame, not cumulative
            due = t0 + max(0, i - self.lead) * self.medium.frame_s + late + jit
            self.run(due)
            if f is not None:
                self.write(K.PORT_STREAM, f)
        self.run(self.clock() + settle_s)
        d = self.rx.receive(0)
        return d.payload if d else None
