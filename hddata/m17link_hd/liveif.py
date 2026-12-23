# SPDX-License-Identifier: MIT
"""HD LIVE between a computer and a radio as IMBE frames (docs/fp3/HD_VOICE_SERIAL.md, host contract revision 3). Reference code of the computer's side.

It carries units: 22 bytes, two IMBE 4400 frames, 40 ms. It has no codec and no transport. Nothing is on air unless the radio's operator
allowed it on the radio's own keys, chose HD LIVE there, and TX inhibit is off; `radio_tx=True` says that the program means a real transmission."""
from __future__ import annotations

import random
import struct

from m17link import kiss

from . import rawif
from .rawif import ACCEPTED, FINAL, ON_AIR, PORT, REASONS, TX_NAMES, TransmitDisabled, ask_status, pack, unpack

HELLO, RX_ENABLE, BEGIN, DATA, END, ABORT = range(0x10, 0x16)
INFO, RX_START, RX_DATA, RX_END, TX_STATE, TX_LEVEL = range(0xA0, 0xA6)
SIMULATED, CAN_TX, ARMED, LIVE, INHIBIT = 1, 2, 4, 8, 16
IMBE, UNIT, UNIT_S = 1, 22, .04
R_LATE, R_SOURCE, R_CODEC = 13, 14, 15
WHY = REASONS | {rawif.R_MODE: "hd_live_off", R_LATE: "audio_too_late", R_SOURCE: "not_this_radios_callsign", R_CODEC: "codec"}
ENDS = ("last_frame", "end_words", "signal_lost", "reset", "no_identity")
CAP_RX, CAP_TX = 1 << 18, 1 << 19                                          # GET_INFO


class LiveHost:
    """transport: write(bytes); hand every byte that is received to feed(), or let the transport call on_read.

    on_start(dict), on_unit(number, 22 bytes or None when lost, corrected bits), on_end(why, units in all): a received call.
    on_tx(call id, state name, reason, units on air, units filled): the call that is sent. After a final state the call is over; ABORTED may have been heard.
    tick(now) once in 20 ms or so: the heartbeat, and the flow of queued units.

    The DM32's data line is also its PTT line, and both directions at once are not safe on it. So nothing is written while a call is received, and
    while one is sent each message waits for the radio's answer to the one before (or 100 ms)."""

    TURN, QUIET, BEAT = .1, .1, 10.0

    def __init__(self, transport, *, on_start=None, on_unit=None, on_end=None, on_tx=None, radio_tx=False, first_call=None):
        self.transport, self.radio_tx, self.decoder = transport, radio_tx is True, kiss.Decoder()
        self.on_start, self.on_unit, self.on_end, self.on_tx = (f or (lambda *_: None) for f in (on_start, on_unit, on_end, on_tx))
        self.info, self.rx, self.bad, self.missing, self._beat = None, None, 0, 0, -1e9
        self._now, self._asked, self._heard, self._ended = 0.0, None, -1e9, False
        self.call = random.randrange(1 << 16) if first_call is None else first_call
        self.state, self.sent, self.want, self.waiting, self.total, self.units = None, 0, 0, 0, None, []
        transport.on_read = self.feed

    # receiving
    def tick(self, now):
        self._now = now
        if self.rx and now - self._heard > 1:
            self._over("signal_lost")                                      # its end did not arrive
        if self.rx or now - self._heard < self.QUIET:
            return
        if now - self._beat >= self.BEAT and not self.sending:
            self._beat = now
            self.transport.write(pack(HELLO, b"\1") + pack(RX_ENABLE, b"\1"))
        self._push()

    def close(self):
        self.transport.write(pack(RX_ENABLE, b"\0"))

    # sending
    @property
    def sending(self):
        return self.state is not None and self.state not in FINAL

    def begin(self, dst: bytes, src: bytes = bytes(6)) -> int:
        i = self.info
        if not i or not i["flags"] & CAN_TX:
            raise TransmitDisabled("this radio has not said that it can send HD LIVE from a computer")
        if not self.radio_tx and not (getattr(self.transport, "simulated", False) is True and i["flags"] & SIMULATED):
            raise TransmitDisabled("HD LIVE is sent through a simulated radio only, unless the program was given radio_tx")
        if self.sending:
            raise RuntimeError("one call at a time")
        if self.rx:
            raise RuntimeError("a call is being received")
        self.call = self.call + 1 & 0xFFFF
        self.state, self.sent, self.want, self.waiting, self.total, self.units = 0, 0, 0, 0, None, []
        self._asked, self._ended = self._now, False
        ask_status(self.transport)                                         # as rawif.RawHost does
        self.transport.write(pack(BEGIN, struct.pack(">H6s6sB", self.call, dst, src, IMBE)))
        return self.call

    def unit(self, b: bytes):
        """The next 40 ms, when they were spoken. Not faster than real time: the radio holds info['hold'] units."""
        assert len(b) == UNIT
        if self.sending and self.total is None:
            self.units.append(b)
            self._push()

    def end(self):
        if self.sending and self.total is None:
            self.total = len(self.units)
            self._push()

    def abort(self):
        if self.sending:
            self.transport.write(pack(ABORT, struct.pack(">H", self.call)))

    def _push(self):
        if not self.sending or self._ended or (self._asked is not None and self._now - self._asked < self.TURN):
            return
        n = min(len(self.units) - self.sent, self.info["per_message"], self.want + self.info["hold"] - self.waiting - self.sent)
        if n < 2 and self.total is None or n <= 0 and self.sent != self.total:
            return
        out = pack(DATA, struct.pack(">HH", self.call, self.sent) + b"".join(self.units[self.sent:self.sent + n])) if n else b""
        self.sent += n
        if self.sent == self.total:
            out, self._ended = out + pack(END, struct.pack(">HH", self.call, self.total)), True
        self._asked = self._now
        self.transport.write(out)

    # the radio's messages
    def feed(self, data: bytes):
        for f in self.decoder.feed(data):
            if f.port == PORT and f.cmd == kiss.CMD_DATA:
                m = unpack(f.payload)
                if m is None:
                    self.bad += 1
                elif m[0] >> 4 == 0xA:
                    self._message(*m)

    def _message(self, op, b):
        if op == INFO and len(b) >= 8:
            self.info = dict(zip(("version", "flags", "codec", "unit", "per_message", "first", "hold", "longest_s"), b[:8], strict=True))
        elif op == RX_START and len(b) >= 20:
            rid, src, dst, codec, flags, ms = struct.unpack(">H6s6sBBI", b[:20])
            self._heard = self._now
            self._over("signal_lost")                                      # the end of the one before was lost
            self.rx = {"id": rid, "src": src, "dst": dst, "codec": codec, "late": bool(flags & 1), "joined": bool(flags & 2), "ms": ms, "next": None}
            self.on_start(self.rx)
        elif op == RX_DATA and len(b) >= 6 + UNIT:
            rid, n, flags, errs = struct.unpack(">HHBB", b[:6])
            self._heard = self._now
            if self.rx and self.rx["id"] == rid:
                if self.rx["next"] is not None:
                    self.missing += n - self.rx["next"] & 0xFFFF
                self.rx["next"] = n + 1 & 0xFFFF
                self.on_unit(n, None if flags & 1 else b[6:6 + UNIT], errs)
        elif op == RX_END and len(b) >= 9:
            rid, n, why, _ms = struct.unpack(">HHBI", b[:9])
            if self.rx and self.rx["id"] == rid:
                self._over(ENDS[why] if why < len(ENDS) else f"end_{why}", n)
        elif op == TX_STATE and len(b) >= 11:
            call, state, why, n, filled, _ms = struct.unpack(">HBBHBI", b[:11])
            if call == self.call:
                self.state = state
            self.on_tx(call, TX_NAMES.get(state, f"state_{state}"), WHY.get(why, f"reason_{why}"), n, filled)
        elif op == TX_LEVEL and len(b) >= 5:
            call, want, waiting = struct.unpack(">HHB", b[:5])
            if call == self.call and self.sending:
                self.want, self.waiting, self._asked = want, waiting, None
                self._push()

    def _over(self, why, n=None):
        if self.rx:
            rx, self.rx, self._heard, self._beat = self.rx, None, self._now, -1e9      # and speak soon: the radio holds the session for 2 s
            self.on_end(why, n if n is not None else rx["next"])


__all__ = ["ACCEPTED", "ON_AIR", "LiveHost"]
