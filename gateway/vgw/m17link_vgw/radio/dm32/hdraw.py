# SPDX-License-Identifier: MIT
"""HD DATA raw frames (KISS port 3) on the DM32's one serial connection. RECEIVE ONLY, used only with ``[hddata] source = "dm32"``.

``HdLink`` is what ``m17link_hd.rxsession.RxSession`` gets as its transport. ``HdTap`` sits between the SDK and the ``LineWatch``: complete
port-3 data frames leave the byte stream there, everything else goes to the SDK unchanged and at once. So a 3.6 s HD reception (90 messages)
cannot push M17 events out of the SDK's queue, while the line discipline still sees every byte and stays quiet during it.

Only HELLO and RX_ENABLE can be written, by the pump thread, when the line rules allow a write and nothing is being sent."""
from __future__ import annotations

import collections
import threading

FEND = b"\xc0"
PORT_DATA = 0x30                     # type byte: port 3, data


class HdLink:
    """write() is called by the HD session, take() by the pump thread, received() by the serial reader thread."""

    def __init__(self, simulated: bool):
        self.simulated = simulated
        self.on_read = lambda b: None
        self.on_open = lambda: None
        self._out: collections.deque[bytes] = collections.deque(maxlen=4)       # a stale greeting is worth nothing
        self.counters = {"bytes_in": 0, "written": 0, "refused_writes": 0}

    def write(self, data: bytes) -> None:
        from m17link import kiss
        from m17link_hd import rawif
        for f in kiss.Decoder().feed(data):
            m = rawif.unpack(f.payload) if f.port == rawif.PORT and f.cmd == kiss.CMD_DATA else None
            if m is None or m[0] not in (rawif.HELLO, rawif.RX_ENABLE):
                self.counters["refused_writes"] += 1
                raise RuntimeError("receive only: nothing but HELLO and RX_ENABLE goes to the radio")
            self._out.append(f.payload)

    def received(self, data: bytes) -> None:
        self.counters["bytes_in"] += len(data)
        self.on_read(data)

    def step(self, client) -> None:
        """Pump thread: the line is free."""
        while self._out:
            client.send_frame(3, self._out.popleft())
            self.counters["written"] += 1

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
        self._start = self._hd = False
        self.link.on_open()

    def close(self) -> None:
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
