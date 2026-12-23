# SPDX-License-Identifier: MIT
"""HD DATA raw frames (KISS port 3) on the DM32's one serial connection, used only with ``[hddata] source = "dm32"``. RECEIVE ONLY unless
``[hddata] transmit = true``, and for a real radio also ``real_transmit = true``.

``HdLink`` is what ``m17link_hd.rxsession.RxSession`` gets as its transport. ``HdTap`` sits between the SDK and the ``LineWatch``: complete
port-3 data frames leave the byte stream there, everything else goes to the SDK unchanged and at once. So a 3.6 s HD reception (90 messages)
cannot push M17 events out of the SDK's queue, while the line discipline still sees every byte and stays quiet during it.

HELLO, RX_ENABLE and STATUS_GET, and with ``transmit`` whole bursts, are written by the pump thread, when the line rules allow a write and nothing else is being
sent. A burst that finds no free line within ``BURST_WAIT_S`` is dropped and reported; it is never written later."""
from __future__ import annotations

import collections
import threading
import time

FEND = b"\xc0"
PORT_DATA = 0x30                     # type byte: port 3, data
BURST_WAIT_S = 3.0


class HdLink:
    """write() is called by the HD session, take() by the pump thread, received() by the serial reader thread."""

    def __init__(self, simulated: bool, transmit: bool = False, real: bool = False):
        self.simulated = simulated
        self.transmit = bool(transmit and (simulated or real is True))    # rawif.RawHost asks the same of its radio_tx; this is a second lock
        self.on_read = lambda b: None
        self.on_open = lambda: None
        self.on_close = lambda: None
        self.on_drop = lambda burst: None
        self.voice = None                                 # HdVoice: HD LIVE shares the port, its messages are 0xA0 to 0xAF
        self._split = None
        self._bursts: collections.deque[tuple[float, int, list[bytes]]] = collections.deque()
        self._out: collections.deque[bytes] = collections.deque(maxlen=4)       # a stale greeting is worth nothing
        self.counters = {"bytes_in": 0, "written": 0, "refused_writes": 0, "bursts": 0, "bursts_dropped": 0}

    def write(self, data: bytes) -> None:
        from m17link import kiss
        from m17link_hd import rawif
        greet, burst, number = [], [], 0
        for f in kiss.Decoder().feed(data):
            m = rawif.unpack(f.payload) if f.port == rawif.PORT and f.cmd == kiss.CMD_DATA else None
            if m is not None and m[0] in (rawif.HELLO, rawif.RX_ENABLE, rawif.STATUS_GET):
                greet.append(f.payload)
            elif m is not None and self.transmit and m[0] in (rawif.TX_BEGIN, rawif.TX_DATA, rawif.TX_COMMIT, rawif.TX_ABORT):
                burst.append(f.payload)
                number = int.from_bytes(m[1][:2], "big")
            else:
                self.counters["refused_writes"] += 1
                raise RuntimeError("receive only: nothing but HELLO, RX_ENABLE and STATUS_GET goes to the radio")
        self._out.extend(greet)
        if len(burst) == 1 and rawif.unpack(burst[0])[0] == rawif.TX_ABORT and self.drop(number):
            return                                          # the radio never got that burst
        if burst:
            self._bursts.append((time.monotonic(), number, burst))

    def received(self, data: bytes) -> None:
        self.counters["bytes_in"] += len(data)
        if self.voice is None:
            self.on_read(data)
            return
        from m17link import kiss
        from m17link_hd import rawif
        self._split = self._split or kiss.Decoder()
        for f in self._split.feed(data):
            m = rawif.unpack(f.payload)
            (self.voice.received if m and m[0] >> 4 == 0xA else self.on_read)(kiss.encode(f.port, f.cmd, f.payload))

    def drop(self, number: int | None = None) -> int:
        """Bursts that the radio does not have yet are not sent: all, or the one with this number."""
        n, keep = 0, []
        while self._bursts:
            x = self._bursts.popleft()
            if number in (None, x[1]):
                n += 1
                self.counters["bursts_dropped"] += 1
                self.on_drop(x[1])
            else:
                keep.append(x)
        self._bursts.extendleft(reversed(keep))
        return n

    def step(self, client, allowed: bool = True) -> None:
        """Pump thread: the line is free. ``allowed``: the Gateway's gate is still open; it was when the burst was made."""
        if not allowed:
            self.drop()
        while self._out:
            client.send_frame(3, self._out.popleft())
            self.counters["written"] += 1
        while self._bursts:
            born, number, parts = self._bursts.popleft()
            if time.monotonic() - born > BURST_WAIT_S:
                self.counters["bursts_dropped"] += 1
                self.on_drop(number)
                continue
            try:
                client.get_status()                         # contract revision 4: a burst is taken only right after a request with the next number
            except Exception:
                self.counters["bursts_dropped"] += 1
                self.on_drop(number)
                raise
            for p in parts:                                 # as one block: the radio keys only after the last of them
                client.send_frame(3, p)
            self.counters["bursts"] += 1

    def waiting(self) -> bool:
        return bool(self._bursts)

    def tap(self, inner) -> "HdTap":
        return HdTap(inner, self)


class HdTap:
    """A transport proxy; one per opened connection."""

    def __init__(self, inner, link: HdLink):
        self.inner, self.link = inner, link
        self._start = self._hd = False
        self._lock = threading.Lock()

    @property
    def is_open(self) -> bool:
        return self.inner.is_open

    @is_open.setter
    def is_open(self, v: bool) -> None:
        self.inner.is_open = v

    def open(self) -> None:
        self.inner.open()
        self.link._bursts.clear()
        self._start = self._hd = False
        self.link._split = None
        self.link.on_open()
        if self.link.voice:
            self.link.voice.opened()

    def close(self) -> None:
        self.link._bursts.clear()                           # what the radio never got must not leave on the next connection
        self.link.on_close()
        if self.link.voice:
            self.link.voice.closed()
        self.inner.close()

    def describe(self) -> str:
        return self.inner.describe()

    def write(self, data: bytes) -> None:
        self.inner.write(data)

    def read(self, timeout: float) -> bytes:
        b = self.inner.read(timeout)
        return self.split(b) if b else b

    def split(self, b: bytes) -> bytes:
        """Every FEND passes (an extra one is an empty frame to a KISS decoder), so nothing ever waits here for the end of a frame."""
        out, hd = bytearray(), bytearray()
        with self._lock:
            for i, part in enumerate(b.split(FEND)):
                if i:
                    out += FEND
                    if self._hd:
                        hd += FEND
                    self._start, self._hd = True, False
                if part:
                    if self._start:
                        self._start, self._hd = False, part[0] == PORT_DATA
                        if self._hd:
                            hd += FEND
                    if self._hd:
                        hd += part
                    else:
                        out += part
        if hd:
            self.link.received(bytes(hd))
        return bytes(out)

    def __getattr__(self, name):
        return getattr(self.inner, name)
