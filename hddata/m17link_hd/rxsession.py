# SPDX-License-Identifier: MIT
"""Receive-only HD DATA from a radio's raw frames (HDRAW, docs/hd-data/RAW_FRAME_INTERFACE.md): the ONE host side that the Gateway, Studio and
the tests use.

    s = RxSession("N0CALL", transport, path)      # transport: write(bytes); calls its attribute on_read(bytes), from any thread; simulated (bool)
    s.snapshot(); s.close()

It cannot send. station.ListenStation has no transmitter and builds no answers, so the sending station never learns that an object arrived: it
ends UNKNOWN there. Lost frames are not asked for: the same object sent again fills the gaps. An object of more than one block (88 frames, 2,992
bytes at rate 3) does not arrive at all, because a sender waits for the answer to its first block.

What goes wrong on the line is expected and counted: a radio that never answers, one that restarts, and lost, repeated or damaged messages. The
only things written are HELLO and RX_ENABLE. Opening a port is the caller's business; nothing here can."""
from __future__ import annotations

import collections
import threading
import time

from m17link import bearer

from . import rawif
from .session import Session
from .station import ListenStation
from .store import Store

FIRST_S, BEAT_S, SLOW_S = 2.0, 10.0, 60.0       # between HELLOs: at the start, normally (the radio's limit is 30 s), and when nobody ever answered
LOST_S, SILENCE_S = 35.0, 1.0
MAX_WAITING = 1 << 20                           # bytes from the line that are not handled yet


class RxSession(Session):
    backend, receive_only = "raw frames", True

    def __init__(self, me: str, transport, path=":memory:", on_event=None, clock=time.monotonic, thread=True):
        self.me, self.transport, self.clock = me.upper(), transport, clock
        self._listeners = [on_event] if on_event else []
        self._lock, self._wake = threading.RLock(), threading.Condition()
        self._events, self._stop = [], False
        self._in, self._waiting = collections.deque(), 0
        self.line = {"write_errors": 0, "overflow_bytes": 0, "early_bursts": 0}
        self._hellos = self._answers = 0
        self._answered, self._heard, self._state, self._next = None, clock(), "", clock() + FIRST_S
        transport.on_read = self._arrived
        self.store = Store(path, time.time)
        self.station = ListenStation(bearer.encode_callsign(self.me), self, self.store, clock, on_event=lambda k, i: self._events.append((k, self._named(i))))
        self.radio, take = self.station.radio, self.station.radio.on_rx

        def burst(frames, started):
            if self.info_problem():
                self.line["early_bursts"] += 1                                  # what this radio is, is not known yet, or it does not fit
            else:
                take(frames, started)
        self.radio.on_rx = burst
        self._thread = threading.Thread(target=self._run, name="hddata-rx", daemon=True) if thread else None
        if thread:
            self._thread.start()

    # ---- the line ---------------------------------------------------------------------------------------------------------
    def write(self, b: bytes):
        """What the station's RawReceiver writes to."""
        try:
            self.transport.write(b)
        except (OSError, RuntimeError):
            self.line["write_errors"] += 1

    def _arrived(self, b: bytes):
        """In the line's reader: only put it aside, so that decoding never delays other traffic on the same line."""
        if self._waiting + len(b) > MAX_WAITING:
            self.line["overflow_bytes"] += len(b)
            return
        self._waiting += len(b)
        self._in.append(b)
        with self._wake:
            self._wake.notify_all()

    def reopened(self):
        """The caller opened the line again: greet at once instead of at the next beat."""
        self._next = self.clock()
        with self._wake:
            self._wake.notify_all()

    # ---- the thread ---------------------------------------------------------------------------------------------------------
    def tick(self):
        """Everything that is due. The thread calls it; a test without a thread calls it itself."""
        with self._lock:
            if self._stop:
                return
            while self._in:
                b = self._in.popleft()
                self._waiting -= len(b)
                n = self.radio.frames
                self.radio.feed(b)
                if self.radio.frames != n:
                    self._heard = self.clock()
            now = self.clock()
            if self.radio.receiving and now - self._heard > SILENCE_S:
                self.radio.flush()                                                # its RX_END got lost
            if self.radio.stats["hellos"] != self._answers:
                self._answers, self._answered = self.radio.stats["hellos"], now
            if now >= self._next:
                self._hellos += 1
                self._next = now + (BEAT_S if self._answered is not None or self._hellos > 3 else FIRST_S)
                if self._answered is None and self._hellos > 6:
                    self._next = now + SLOW_S
                self.radio.open()
            st = self.radio_state()
            if st != self._state:
                self._state = st
                self._events.append(("radio", {"state": st}))
        self._flush()

    def _run(self):
        while not self._stop:
            self.tick()
            with self._wake:
                if not self._in and not self._stop:
                    self._wake.wait(.25)

    # ---- what a user interface shows ------------------------------------------------------------------------------------------
    @property
    def simulated(self) -> bool:
        return getattr(self.transport, "simulated", False) is True

    @property
    def label(self):
        return "SIMULATION" if self.simulated else "RECEIVE ONLY"

    def info_problem(self) -> str:
        i = self.radio.info
        if i is None:
            return "no answer to HELLO yet"
        if i["version"] != rawif.VERSION or i["soft_bits"] != 4:
            return f"raw-frame interface version {i['version']}, {i['soft_bits']} soft bits: not known here"
        if i["flags"] & rawif.CAP_SIMULATED and not self.simulated:
            return "the device says that it is a simulation"
        return ""

    def radio_state(self) -> str:
        """waiting, no_answer (this firmware may not have the interface), listening, lost, unsupported"""
        if self._answered is None:
            return "no_answer" if self._hellos >= 3 else "waiting"
        if self.info_problem():
            return "unsupported"
        return "listening" if self.clock() - self._answered < LOST_S else "lost"

    def snapshot(self) -> dict:
        with self._lock:
            return super().snapshot() | {"radio": {"state": self.radio_state(), "problem": self.info_problem(), "simulated": self.simulated,
                                                   "info": self.radio.info} | self.line | self.radio.stats}

    def close(self):
        with self._lock:
            if self._stop:
                return
            self._stop = True
            self.radio.close()
        with self._wake:
            self._wake.notify_all()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(5)
        with self._lock:
            self.transport.on_read = lambda b: None
            self.station.stop()
            self.store.close()
