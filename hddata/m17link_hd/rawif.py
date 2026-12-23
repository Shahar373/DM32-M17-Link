# SPDX-License-Identifier: MIT
"""HDRAW version 1: the raw-frame interface between a computer and a radio that acts as an HD modem. Firmware: both halves in m17link-fp3-full, the receiving
half alone in m17link-fp3-hd-lab. Specification: docs/hd-data/RAW_FRAME_INTERFACE.md and docs/fp3/HOST_CONTRACT.md, revision 1.

The radio modulates and demodulates; coding, ARQ and storage stay on the computer. What crosses are coded 46-byte frames towards the radio and
368 four-bit soft values per frame back. Everything runs in KISS data frames on port 3, which M17 KISS v0.1 does not use.

TRANSMISSION: RawHost hands bursts to a simulated radio only, unless the program that makes it says radio_tx=True. No setting does that,
and this package contains no serial or USB transport. Even then nothing is sent unless the operator allowed host transmission on the radio's own keys."""
from __future__ import annotations

import random
import struct
import zlib

import numpy as np

from m17link import kiss

from . import wire as W

HOST_RADIO_TX_ENABLED = False                                             # the default of RawHost's radio_tx

PORT, VERSION = 3, 1
HELLO, TX_BEGIN, TX_DATA, TX_COMMIT, TX_ABORT, RX_ENABLE, STATUS_GET = 1, 2, 3, 4, 5, 6, 7
HELLO_REPLY, TX_STATE, RX_FRAME, RX_END, STATUS = 0x81, 0x90, 0x91, 0x92, 0x93
CAP_SIMULATED, CAP_TX, CAP_ARMED, CAP_STATUS, CAP_ANSWERS = 1, 2, 4, 8, 16             # flags of HELLO_REPLY
RX_OFF, RX_ON, RX_AND_ANSWER = b"\0", b"\1", b"\2"                                   # RX_ENABLE; the last only for a radio with CAP_ANSWERS
ACCEPTED, ON_AIR, DONE, REFUSED, ABORTED, EXPIRED = range(1, 7)           # TX_STATE
TX_NAMES = {ACCEPTED: "accepted", ON_AIR: "on_air", DONE: "done", REFUSED: "refused", ABORTED: "aborted", EXPIRED: "expired"}
FINAL = {DONE, REFUSED, ABORTED, EXPIRED}
R_OK, R_BUSY, R_CHANNEL, R_NOT_ARMED, R_DAMAGED, R_TOO_LONG, R_TX_OFF, R_OPERATOR, R_SESSION, R_CHECK, R_MODE, R_TIMEOUT, R_FAILED = range(13)
R_NOT_ASKED = 16                                                          # 13-15: liveif.py
REASONS = {R_OK: "", R_BUSY: "radio_busy", R_CHANNEL: "channel_busy", R_NOT_ARMED: "not_armed", R_DAMAGED: "burst_damaged", R_TOO_LONG: "too_long",
           R_TX_OFF: "tx_not_in_this_firmware", R_OPERATOR: "operator_took_over", R_SESSION: "host_session_lost", R_CHECK: "tx_inhibited", R_MODE: "hd_data_off",
           R_TIMEOUT: "time_out", R_FAILED: "transmitter_failed", R_NOT_ASKED: "status_not_asked"}
MAX_FRAMES = W.WINDOW + 2                                                 # of the protocol. A radio's own limit is in its HELLO: 64 in m17link-fp3-full
STATUS_FLAGS = ("armed", "inhibit", "running", "channel_busy", "waiting", "on_air")
MODES = ("standard", "hd_live", "hd_data")
FRAMES_PER_WRITE = 20                                                     # 20 * 47 B stay below KISS's 1,024
SOFT_MAX = 7


class TransmitDisabled(RuntimeError):
    """Transmitting through a real radio is switched off in this prototype."""


# ---- messages ----------------------------------------------------------------------------------------------------------
def pack(op: int, body: bytes = b"") -> bytes:
    b = bytes([op]) + body
    return kiss.encode(PORT, kiss.CMD_DATA, b + kiss.crc16(b).to_bytes(2, "big"))


def unpack(payload: bytes):
    """-> (op, body), or None if the CRC is wrong. KISS itself has no check."""
    if len(payload) < 3 or kiss.crc16(payload[:-2]) != int.from_bytes(payload[-2:], "big"):
        return None
    return payload[0], payload[1:-2]


def soft_pack(llr) -> bytes:
    """368 soft values -> 184 bytes; each is a 4-bit two's complement number from -7 to 7, the first in the high half. 0 = erasure."""
    q = np.clip(np.rint(np.asarray(llr)), -SOFT_MAX, SOFT_MAX).astype(np.int8).view(np.uint8) & 15
    return (q[0::2] << 4 | q[1::2]).tobytes()


def soft_unpack(b: bytes) -> np.ndarray:
    x = np.frombuffer(b, np.uint8)
    q = np.empty(2 * len(x), np.int8)
    q[0::2], q[1::2] = x >> 4, x & 15
    q[q > 7] -= 16
    return np.maximum(q, -SOFT_MAX).astype(np.float32)


def status_unpack(b: bytes) -> dict:
    """STATUS. Later revisions may append bytes. last: (burst id, state, reason) of the last burst that ended, None if there was none."""
    flags, mode, free, _spare, burst, state, reason, ms = struct.unpack(">BBBBHBBI", b[:12])
    return {k: bool(flags >> i & 1) for i, k in enumerate(STATUS_FLAGS)} | {
        "mode": MODES[mode] if mode < len(MODES) else "unknown", "free": free, "ms": ms,
        "last": (burst, state, REASONS.get(reason, f"reason_{reason}")) if state else None}


def _frames_bytes(frames):
    return b"".join(bytes([f.kind]) + f.coded for f in frames)


# ---- the computer's side -------------------------------------------------------------------------------------------------
class RawReceiver:
    """The receiving half, complete in itself: the only messages it can write are HELLO and RX_ENABLE.
    transport: write(bytes), on_read (attribute the transport calls with received bytes).
    on_rx([(kind, soft)], radio seconds of the first frame)."""

    def __init__(self, transport, on_rx=None, on_activity=None):
        self.transport, self.on_rx, self.on_activity = transport, on_rx or _ignore, on_activity or _ignore
        self.decoder = kiss.Decoder()
        self.info, self.answering = None, False
        self.stats = {"bad_messages": 0, "hellos": 0, "rx_bursts": 0, "rx_gaps": 0, "radio_restarts": 0}
        self._said = False
        self._rx_id, self._rx, self._rx_t, self._ms, self.frames = None, {}, 0.0, 0, 0
        transport.on_read = self.feed

    def open(self):
        """Also the heartbeat: a radio stops handing over frames 30 s after the last HELLO or RX_ENABLE."""
        self.transport.write(pack(HELLO, bytes([VERSION])) + self._enable())

    def _enable(self):
        """A radio leaves the answers to HD DATA to a computer only when that says so. An older one does not know the word, and takes it for damage."""
        self._said = self.answering and bool(self.info and self.info["flags"] & CAP_ANSWERS)
        return pack(RX_ENABLE, RX_AND_ANSWER if self._said else RX_ON)

    def close(self):
        self.transport.write(pack(RX_ENABLE, RX_OFF))

    def feed(self, data: bytes):
        for f in self.decoder.feed(data):
            if f.port != PORT:
                continue
            m = unpack(f.payload) if f.cmd == kiss.CMD_DATA else None
            if m is None or not self._message(*m):
                self.stats["bad_messages"] += 1

    def _message(self, op, b):
        if op == HELLO_REPLY and len(b) >= 4:
            self.info = {"version": b[0], "flags": b[1], "max_frames": b[2], "soft_bits": b[3]}
            self.stats["hellos"] += 1
            if self._said != (self.answering and bool(b[1] & CAP_ANSWERS)):   # another radio than the last HELLO's, or the first one
                self.transport.write(self._enable())
        elif op == RX_FRAME and len(b) == 9 + W.CODED_BITS // 2:
            rid, seq, kind, ms, _quality = struct.unpack(">HBBIB", b[:9])
            if 1000 < self._ms - ms < 1 << 31:
                self.stats["radio_restarts"] += 1
            self._ms, start = ms, ms / 1000 - seq * W.FRAME_S
            if rid != self._rx_id or abs(start - self._rx_t) > 1:         # the end of the one before got lost, or the radio restarted
                self.flush()
                self._rx_id, self._rx_t = rid, start
            self.frames += 1
            self._rx[seq] = (kind, soft_unpack(b[9:]))
            self.on_activity()
        elif op == RX_END and len(b) == 7:
            rid, n, _ms = struct.unpack(">HBI", b)
            if rid == self._rx_id:
                self.stats["rx_gaps"] += max(0, n - len(self._rx))
                self.flush()
        elif not (op == TX_STATE and len(b) == 8):                        # nobody asked for one; a radio may still report
            return False
        return True

    @property
    def receiving(self):
        return bool(self._rx)

    def flush(self):
        """Hand over what is there. The caller does this itself when a reception has gone silent without its RX_END."""
        rx, self._rx, self._rx_id = self._rx, {}, None
        if rx:
            self.stats["rx_bursts"] += 1
            self.on_rx([rx[i] for i in sorted(rx)], self._rx_t)


def ask_status(transport):
    ask = getattr(transport, "ask_status", None)
    if ask:
        ask()


class RawHost(RawReceiver):
    """Both halves. transport also has `simulated` (bool). on_tx(burst id, state, reason, radio seconds); on_status(status_unpack's result).

    transport.ask_status(), if it has one, writes a GET_STATUS control request with the next number and does not wait: a radio takes a burst only
    within 0.8 s of one (contract revision 4), so it is called right before each. Without it the caller has to have asked.
    ABORTED may have been on air: treat it as sent. A burst without any final state: ask with status(), and if that does not name it, the same.
    first_burst: the first id is the one after it. Random by default: a radio does not send the id it ended last with the same content again."""

    def __init__(self, transport, on_tx=None, on_rx=None, on_activity=None, *, radio_tx=HOST_RADIO_TX_ENABLED, on_status=None, first_burst=None):
        super().__init__(transport, on_rx, on_activity)
        self.on_tx, self.on_status, self.radio_tx, self.last_status = on_tx or _ignore, on_status or _ignore, radio_tx is True, None
        self.burst = random.randrange(1 << 16) if first_burst is None else first_burst
        self.stats["tx_bursts"] = 0
        self.answering = self.radio_tx

    def answers(self, on: bool):
        """Whether this program answers other stations' HD DATA now. While it may not send, say False: the radio then answers by itself, if its operator
        allowed that. Without radio_tx it stays False."""
        on = bool(on and self.radio_tx)
        if on != self.answering:
            self.answering = on
            self.transport.write(self._enable())

    def transmit(self, frames, expires_ms: int = 3000) -> int:
        """Hand a whole burst over. The radio keys only after COMMIT and only if every byte arrived, so USB timing never reaches the air."""
        if not self.info or not self.info["flags"] & CAP_TX:
            raise TransmitDisabled("this radio has not said that it can transmit HD DATA")
        if not self.radio_tx and not (getattr(self.transport, "simulated", False) is True and self.info["flags"] & CAP_SIMULATED):
            raise TransmitDisabled("HD DATA is sent through a simulated radio only, unless the program was given radio_tx")
        if not 1 <= len(frames) <= self.info["max_frames"]:
            raise ValueError("burst length")
        self.burst = self.burst + 1 & 0xFFFF
        b = struct.pack(">H", self.burst)
        out = [pack(TX_BEGIN, b + struct.pack(">BIH", len(frames), zlib.crc32(_frames_bytes(frames)), expires_ms))]
        for i in range(0, len(frames), FRAMES_PER_WRITE):
            out.append(pack(TX_DATA, b + bytes([i]) + _frames_bytes(frames[i:i + FRAMES_PER_WRITE])))
        ask_status(self.transport)
        self.transport.write(b"".join(out) + pack(TX_COMMIT, b))
        self.stats["tx_bursts"] += 1
        return self.burst

    def status(self):
        """Ask; on_status and last_status have the answer. A radio without CAP_STATUS says nothing."""
        self.transport.write(pack(STATUS_GET))

    def abort(self):
        self.transport.write(pack(TX_ABORT, struct.pack(">H", self.burst)))

    def _message(self, op, b):
        if op == TX_STATE and len(b) == 8:
            burst, state, reason, ms = struct.unpack(">HBBI", b)
            self.on_tx(burst, state, REASONS.get(reason, f"reason_{reason}"), ms / 1000)
            return True
        if op == STATUS and len(b) >= 12:
            self.last_status = status_unpack(b)
            self.on_status(self.last_status)
            return True
        return super()._message(op, b)


def _ignore(*_):
    pass


# ---- the radio's side, simulated ----------------------------------------------------------------------------------------
class SimRadio:
    """What the firmware would do, on a simulated air. `air` provides now, transmit(radio, frames) -> seconds on air, busy(radio), at(delay, call)."""

    def __init__(self, air, transport, armed=True, tx_built_in=True, key_up_s=.15, max_frames=MAX_FRAMES):
        self.max_frames, self.inhibit, self.running, self.last = max_frames, False, True, None
        self.air, self.transport, self.armed, self.tx_built_in, self.key_up_s = air, transport, armed, tx_built_in, key_up_s
        self.decoder = kiss.Decoder()
        self.load = None                                                  # the one burst buffer
        self.keyed = self.rx_on = self.host_answers = False
        self.knows_answers = True                                          # False: a radio of contract revision 3
        self.on_air_until = 0.0
        self.stats = {"refused": 0, "bad_messages": 0, "bursts": 0}
        self._rx_id, self._ending = 0, None                                 # _ending: id, frames, CRC of the burst whose end is told next
        transport.on_read = self.feed

    def _ms(self):
        return int(self.air.now * 1000) & 0xFFFFFFFF

    def _state(self, burst, state, reason=R_OK):
        self.stats["refused"] += state == REFUSED
        if state in FINAL and self._ending:
            self.last, self._ending = (*self._ending, state, reason), None
        self.transport.write(pack(TX_STATE, struct.pack(">HBBI", burst, state, reason, self._ms())))

    def feed(self, data):
        for f in self.decoder.feed(data):
            m = unpack(f.payload) if f.port == PORT and f.cmd == kiss.CMD_DATA else None
            if m is None:
                self.stats["bad_messages"] += 1
            else:
                self._message(*m)

    def _message(self, op, b):
        if op == HELLO:
            flags = CAP_SIMULATED | CAP_TX * self.tx_built_in | CAP_ARMED * self.armed | CAP_STATUS | CAP_ANSWERS * self.knows_answers
            self.transport.write(pack(HELLO_REPLY, bytes([VERSION, flags, self.max_frames, 4])))
        elif op == RX_ENABLE and len(b) == 1 and b[0] < 2 + self.knows_answers:
            self.rx_on, self.host_answers = bool(b[0]), b[0] == 2
        elif op == TX_BEGIN and len(b) == 9:
            burst, n, crc, exp = struct.unpack(">HBIH", b)
            if self.keyed or self.load and self.load["committed"]:
                if (self.load["id"], self.load["n"], self.load["crc"]) != (burst, n, crc):
                    self._state(burst, REFUSED, R_BUSY)
                return
            if self.last and self.last[:3] == (burst, n, crc):
                return self._state(burst, *self.last[3:])                 # one request is never sent twice
            self._ending = burst, n, crc
            why = R_TOO_LONG if not 1 <= n <= self.max_frames else R_MODE if not self.running else R_CHECK if self.inhibit else R_OK
            if why:
                self._state(burst, REFUSED, why)
            else:                                                         # an unfinished upload is replaced
                self.load = {"id": burst, "n": n, "crc": crc, "until": self.air.now + exp / 1000, "f": {}, "committed": False}
        elif op == TX_DATA and len(b) > 3 and not (len(b) - 3) % 47:
            burst, first = struct.unpack(">HB", b[:3])
            if self.load and self.load["id"] == burst and not self.load["committed"]:
                for i in range((len(b) - 3) // 47):
                    self.load["f"][first + i] = b[3 + 47 * i:50 + 47 * i]
        elif op == TX_COMMIT and len(b) == 2:
            self._commit(struct.unpack(">H", b)[0])
        elif op == TX_ABORT and len(b) == 2:
            if self.load and self.load["id"] == struct.unpack(">H", b)[0]:
                burst, self.load = self.load["id"], None
                self.air.stop(self)
                self.keyed = False
                self._state(burst, ABORTED)
        elif op == STATUS_GET and not b:
            q = self.load
            flags = self.armed | self.inhibit << 1 | self.running << 2 | self.air.busy(self) << 3 | (q is not None) << 4 | self.keyed << 5
            last = (self.last[0], *self.last[3:]) if self.last else (0, 0, 0)
            self.transport.write(pack(STATUS, struct.pack(">BBBBHBBI", flags, 2 * self.running, not (q and q["committed"]), 0, *last, self._ms())))
        else:
            self.stats["bad_messages"] += 1

    def _commit(self, burst):
        q = self.load
        if not q or q["id"] != burst or q["committed"]:
            return
        raw = b"".join(q["f"].get(i, b"") for i in range(q["n"]))
        why = (R_DAMAGED if len(raw) != 47 * q["n"] or zlib.crc32(raw) != q["crc"] else R_TX_OFF if not self.tx_built_in else
               R_NOT_ARMED if not self.armed else R_OK)
        if why:
            self.load = None
            return self._state(burst, REFUSED, why)
        q["committed"], q["raw"] = True, raw
        self._state(burst, ACCEPTED)
        self.air.at(self.key_up_s, lambda: self._key(q))

    def _key(self, q):
        if self.load is not q:
            return
        why = (EXPIRED, R_OK) if self.air.now > q["until"] else (REFUSED, R_NOT_ARMED) if not self.armed else (REFUSED, R_CHECK) if self.inhibit else (REFUSED, R_CHANNEL) if self.air.busy(self) else None
        if why:
            self.load = None
            return self._state(q["id"], *why)
        frames = [W.AirFrame(q["raw"][i], q["raw"][i + 1:i + 47]) for i in range(0, len(q["raw"]), 47)]
        self.keyed = True
        self.stats["bursts"] += 1
        self._state(q["id"], ON_AIR)

        def done():
            if self.load is q:
                self.load, self.keyed = None, False
                self._state(q["id"], DONE)
        self.air.at(self.air.transmit(self, frames), done)

    def disarm(self):
        """The operator's hand on the radio: ends everything at once."""
        self.armed = False
        if self.load:
            burst, self.load, self.keyed = self.load["id"], None, False
            self.air.stop(self)
            self._state(burst, ABORTED, R_OPERATOR)

    # called by the air
    def rx_start(self):
        self._rx_id = self._rx_id + 1 & 0xFFFF
        return self._rx_id

    def rx_frame(self, rid, seq, kind, llr, quality=0):
        if self.rx_on:
            self.transport.write(pack(RX_FRAME, struct.pack(">HBBIB", rid, seq, kind, self._ms(), quality) + soft_pack(llr)))

    def rx_end(self, rid, n):
        if self.rx_on:
            self.transport.write(pack(RX_END, struct.pack(">HBI", rid, n, self._ms())))
