# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Half-duplex radio state machine for one SDR that receives and transmits (one ADALM-PLUTO).

Ownership: the gateway decides *whether* and *when* to transmit (authorisation, arming, scheduling, listen before
talk, rate limits). This controller owns *how* the hardware gets from receive to transmit and back: buffer life
cycle, the order of hardware operations, and leaving the transmitter idle whatever happens. It has no queue and no
scheduler of its own; ``transmit`` is a single synchronous operation the gateway's scheduler calls.

States and the only allowed transitions (``TRANSITIONS``)::

    DISCONNECTED -> INITIALIZING -> RX_READY <-> RX_ACTIVE
    RX_READY / RX_ACTIVE -> TX_PREPARING -> TX_ACTIVE -> TX_CLEANUP -> RX_RECOVERING -> RX_READY (-> RX_ACTIVE)
    RX_READY / RX_ACTIVE <-> INHIBITED
    any -> FAULT on an unrecoverable error;  FAULT / any idle state -> DISCONNECTED (shutdown)

Guarantees (each covered by sdr/tests/test_hw_halfduplex.py against the fake device):

* one lock around every hardware operation: RX reads and TX never overlap;
* TX only from RX_READY or RX_ACTIVE, never while INHIBITED or INITIALIZING, never unless the radio is armed;
* refused before any state change when the burst is longer than ``max_airtime_s``;
* any exception during TX idles the transmitter (attenuation -89.75 dB, TX LO powered down, buffer destroyed) and
  ends in FAULT, never in a transmitting state;
* cancellation before TX_ACTIVE aborts with nothing transmitted; cancellation during the airtime idles at once;
* after TX the RX buffers filled during the burst are read and discarded (``flush_reads``, at least one) and the
  receiver is told ``discontinuity("tx")`` so no frame is stitched across our own transmission.

Timing: ``software_overhead_ms`` is measured with ``time.perf_counter`` around each phase and excludes the airtime
wait. It is the cost of this code and of the driver calls on *this* machine. The physical RX->TX and TX->RX
switching latency of the Pluto (PLL settling, buffer latency over USB, the real end of RF energy) is NOT measured
here and stays unverified until the operator's SDR-PL-12 test.
"""
from __future__ import annotations

import collections
import contextlib
import enum
import threading
import time
from typing import Any, Callable

import numpy as np


class State(str, enum.Enum):
    DISCONNECTED = "DISCONNECTED"
    INITIALIZING = "INITIALIZING"
    RX_READY = "RX_READY"
    RX_ACTIVE = "RX_ACTIVE"
    TX_PREPARING = "TX_PREPARING"
    TX_ACTIVE = "TX_ACTIVE"
    TX_CLEANUP = "TX_CLEANUP"
    RX_RECOVERING = "RX_RECOVERING"
    FAULT = "FAULT"
    INHIBITED = "INHIBITED"


S = State
TRANSITIONS: dict[State, frozenset[State]] = {
    S.DISCONNECTED: frozenset({S.INITIALIZING}),
    S.INITIALIZING: frozenset({S.RX_READY, S.FAULT, S.DISCONNECTED}),
    S.RX_READY: frozenset({S.RX_ACTIVE, S.TX_PREPARING, S.INHIBITED, S.RX_RECOVERING, S.FAULT, S.DISCONNECTED}),
    S.RX_ACTIVE: frozenset({S.RX_READY, S.TX_PREPARING, S.INHIBITED, S.RX_RECOVERING, S.FAULT, S.DISCONNECTED}),
    S.TX_PREPARING: frozenset({S.TX_ACTIVE, S.TX_CLEANUP, S.FAULT}),
    S.TX_ACTIVE: frozenset({S.TX_CLEANUP, S.FAULT}),
    S.TX_CLEANUP: frozenset({S.RX_RECOVERING, S.FAULT}),
    S.RX_RECOVERING: frozenset({S.RX_READY, S.RX_ACTIVE, S.FAULT, S.DISCONNECTED}),
    S.INHIBITED: frozenset({S.RX_READY, S.RX_RECOVERING, S.FAULT, S.DISCONNECTED}),
    S.FAULT: frozenset({S.DISCONNECTED, S.INITIALIZING}),
}
TX_STATES = frozenset({S.TX_PREPARING, S.TX_ACTIVE, S.TX_CLEANUP})


class IllegalTransition(RuntimeError):
    pass


def _default_wait(seconds: float, cancel: threading.Event | None) -> bool:
    """Wait for the airtime; True when cancelled."""
    if cancel is not None:
        return cancel.wait(seconds)
    time.sleep(seconds)
    return False


class HalfDuplexController:
    def __init__(self, radio, rx_sink, *, clock: Callable[[], float] = time.monotonic,
                 wait: Callable[[float, threading.Event | None], bool] = _default_wait, flush_reads: int = 1,
                 tail_s: float = 0.0, log_len: int = 512, lock_timeout_s: float = 5.0):
        self.radio, self.rx_sink = radio, rx_sink
        self.clock, self._wait = clock, wait
        self.flush_reads = max(1, int(flush_reads))
        self.tail_s = tail_s                 # extra wait after the airtime for the buffer to drain (hardware-specific)
        self.lock_timeout_s = lock_timeout_s
        self.state = S.DISCONNECTED
        self.log: collections.deque = collections.deque(maxlen=log_len)
        self.illegal: list[tuple[str, str, str]] = []
        self._lock = threading.RLock()
        self._streaming = False              # RX_ACTIVE wanted (kept across TX and INHIBITED)
        self.inhibit_reason: str | None = None
        self.last_error = ""
        self.counters = {"tx_ok": 0, "tx_refused": 0, "tx_failed": 0, "tx_cancelled": 0, "rx_blocks": 0,
                         "rx_samples": 0, "rx_discarded_after_tx": 0, "gaps": 0, "faults": 0}

    # ---- state ------------------------------------------------------------------------------------------------------
    def _to(self, new: State, why: str = "") -> None:
        old = self.state
        if new == old:
            return
        if new not in TRANSITIONS[old]:
            self.illegal.append((old.value, new.value, why))
            self.log.append((self.clock(), old.value, new.value, f"ILLEGAL: {why}"))
            raise IllegalTransition(f"{old.value} -> {new.value} is not allowed ({why})")
        self.state = new
        self.log.append((self.clock(), old.value, new.value, why))

    @contextlib.contextmanager
    def _locked(self):
        if not self._lock.acquire(timeout=self.lock_timeout_s):
            raise TimeoutError("radio busy (another hardware operation holds the lock)")
        try:
            yield
        finally:
            self._lock.release()

    def _fault(self, why: str) -> None:
        self.last_error = why
        self.counters["faults"] += 1
        try:
            self.radio.tx_idle()
        except Exception:  # noqa: BLE001
            pass
        if self.state != S.FAULT:
            if S.FAULT in TRANSITIONS[self.state]:
                self._to(S.FAULT, why)
            else:                            # every non-FAULT state allows FAULT except DISCONNECTED
                self.state = S.FAULT
                self.log.append((self.clock(), "?", S.FAULT.value, why))

    # ---- life cycle ---------------------------------------------------------------------------------------------------
    def connect(self) -> State:
        with self._locked():
            if self.state == S.FAULT:
                self._to(S.DISCONNECTED, "reset after fault")
            self._to(S.INITIALIZING, "connect")
            try:
                self.radio.open()
                self.radio.tx_idle()
            except Exception as e:  # noqa: BLE001
                self._fault(f"open failed: {type(e).__name__}: {e}")
                return self.state
            self._to(S.RX_READY, "opened, TX idle")
            return self.state

    def start_rx(self) -> State:
        with self._locked():
            self._streaming = True
            if self.state == S.RX_READY:
                self._to(S.RX_ACTIVE, "start_rx")
            return self.state

    def stop_rx(self) -> State:
        with self._locked():
            self._streaming = False
            if self.state == S.RX_ACTIVE:
                self._to(S.RX_READY, "stop_rx")
            return self.state

    def shutdown(self) -> State:
        with self._locked():
            try:
                self.radio.close()
            except Exception as e:  # noqa: BLE001
                self.last_error = f"close: {e}"
            self._streaming = False
            if self.state != S.DISCONNECTED:
                if S.DISCONNECTED not in TRANSITIONS[self.state]:
                    self._fault("shutdown from " + self.state.value)
                self._to(S.DISCONNECTED, "shutdown")
            return self.state

    def inhibit(self, reason: str) -> State:
        with self._locked():
            self.inhibit_reason = reason
            if self.state in (S.RX_READY, S.RX_ACTIVE):
                self._to(S.INHIBITED, reason)
            return self.state

    def release_inhibit(self) -> State:
        with self._locked():
            self.inhibit_reason = None
            if self.state == S.INHIBITED:
                self._to(S.RX_READY, "inhibit released")
                if self._streaming:
                    self._to(S.RX_ACTIVE, "resume rx")
            return self.state

    # ---- RX -------------------------------------------------------------------------------------------------------------
    def poll_rx(self) -> int:
        """One read into the receiver. Returns the number of samples delivered (0 if not receiving)."""
        with self._locked():
            if not (self.state == S.RX_ACTIVE or (self.state == S.INHIBITED and self._streaming)):
                return 0
            try:
                z = self.radio.read()
            except Exception as e:  # noqa: BLE001
                self._fault(f"rx: {type(e).__name__}: {e}")
                return 0
            gap = getattr(self.radio, "last_gap", None)
            if gap:
                self.counters["gaps"] += 1
                if gap == "reconnect" and self.state == S.RX_ACTIVE:
                    self._to(S.RX_RECOVERING, "device reconnected")
                    self._to(S.RX_ACTIVE, "rx resumed")
                self.rx_sink.discontinuity(gap)
            if len(z):
                self.rx_sink.feed(z)
                self.counters["rx_blocks"] += 1
                self.counters["rx_samples"] += len(z)
            return len(z)

    # ---- TX -------------------------------------------------------------------------------------------------------------
    def transmit(self, iq: np.ndarray, *, max_airtime_s: float, cancel_event: threading.Event | None = None,
                 sample_rate: float | None = None) -> dict:
        rate = float(sample_rate or self.radio.cfg.sample_rate)
        x = np.asarray(iq)
        airtime = len(x) / rate
        res: dict[str, Any] = {"ok": False, "airtime_s": 0.0, "error": "", "state_trace": [],
                               "software_overhead_ms": {}, "hw_wait_ms": 0.0, "transmitted": False}

        def refuse(why: str) -> dict:
            self.counters["tx_refused"] += 1
            res["error"] = why
            return res

        if airtime > max_airtime_s:
            return refuse(f"burst of {airtime:.3f} s exceeds max_airtime_s {max_airtime_s:.3f} s")
        if len(x) == 0:
            return refuse("empty burst")
        with self._locked():
            return self._transmit_locked(x, airtime, max_airtime_s, cancel_event, res, refuse)

    def _transmit_locked(self, x, airtime, max_airtime_s, cancel_event, res, refuse) -> dict:
        start_len = len(self.log)
        if self.state not in (S.RX_READY, S.RX_ACTIVE):
            return refuse(f"not ready to transmit in state {self.state.value}"
                          + (f" ({self.inhibit_reason})" if self.inhibit_reason else ""))
        if self.inhibit_reason:
            return refuse(f"inhibited: {self.inhibit_reason}")
        if not getattr(self.radio, "armed", False):
            return refuse("radio not armed")
        if cancel_event is not None and cancel_event.is_set():
            self.counters["tx_cancelled"] += 1
            return refuse("cancelled before start")
        ov = res["software_overhead_ms"]
        pc = time.perf_counter
        # RX pause: holding the lock already stops poll_rx; nothing else to do in software
        t = pc()
        self._to(S.TX_PREPARING, f"{len(x)} samples, {airtime:.3f} s")
        ov["rx_pause"] = round((pc() - t) * 1000, 4)
        try:
            t = pc()
            if cancel_event is not None and cancel_event.is_set():
                self.counters["tx_cancelled"] += 1
                res["error"] = "cancelled before TX"
                ov["tx_prepare"] = round((pc() - t) * 1000, 4)
                self._to(S.TX_CLEANUP, "cancelled")
            else:
                z = np.ascontiguousarray(x, np.complex64)
                ov["tx_prepare"] = round((pc() - t) * 1000, 4)
                t = pc()
                self._to(S.TX_ACTIVE, "burst queued")
                self.radio.transmit(z)
                res["transmitted"] = True
                ov["tx"] = round((pc() - t) * 1000, 4)
                tw = pc()
                cancelled = self._wait(airtime + self.tail_s, cancel_event)
                res["hw_wait_ms"] = round((pc() - tw) * 1000, 3)
                if cancelled:
                    self.counters["tx_cancelled"] += 1
                    res["error"] = "cancelled during TX"
                else:
                    res["airtime_s"] = round(airtime, 6)
                self._to(S.TX_CLEANUP, "cancelled" if cancelled else "airtime elapsed")
            t = pc()
            self.radio.tx_idle()
            ov["tx_cleanup"] = round((pc() - t) * 1000, 4)
        except Exception as e:  # noqa: BLE001 - whatever happened, the transmitter is idled
            self.counters["tx_failed"] += 1
            res["error"] = f"TX error: {type(e).__name__}: {e}"
            self._fault(res["error"])
            res["state_trace"] = [r[2] for r in list(self.log)[start_len:]]
            return res
        t = pc()
        try:
            self._to(S.RX_RECOVERING, "after TX")
            for _ in range(self.flush_reads):
                try:
                    stale = self.radio.read()
                    self.counters["rx_discarded_after_tx"] += len(stale)
                except Exception as e:  # noqa: BLE001
                    self._fault(f"rx recovery: {type(e).__name__}: {e}")
                    res["state_trace"] = [r[2] for r in list(self.log)[start_len:]]
                    res["software_overhead_ms"]["rx_recover"] = round((pc() - t) * 1000, 4)
                    return res
            self.rx_sink.discontinuity("tx")
            self._to(S.RX_READY, "rx recovered")
            if self._streaming:
                self._to(S.RX_ACTIVE, "rx resumed")
        finally:
            ov["rx_recover"] = round((pc() - t) * 1000, 4)
        if not res["error"]:
            res["ok"] = True
            self.counters["tx_ok"] += 1
        res["state_trace"] = [r[2] for r in list(self.log)[start_len:]]
        return res

    def status(self) -> dict:
        return {"state": self.state.value, "streaming": self._streaming, "inhibit_reason": self.inhibit_reason,
                "armed": bool(getattr(self.radio, "armed", False)), "last_error": self.last_error,
                "counters": dict(self.counters), "illegal_transitions": len(self.illegal),
                "log": [{"t": round(t, 6), "from": a, "to": b, "why": w} for t, a, b, w in list(self.log)[-20:]],
                "note": "software overhead only; physical switching latency is not measured"}
