# SPDX-License-Identifier: MIT
"""Half-duplex timing: where the time goes between "message accepted" and "the receiver is back" (operator request,
2026-12-17). Measurement only: nothing here changes a delay, a gate or a TX decision.

One :class:`TxTimeline` per transmission. Marks are monotonic-clock readings (``time.monotonic``), recorded by the
scheduler (queue, listen before talk) and by the backend (encode, receiver suspension, transmitter configuration, IQ
submission, cleanup) and, after the burst, by the receive thread (first valid buffer, receiver ready, first decoded
packet). A mark never recorded is simply absent (a backend that has no such step, or a step that has not happened yet);
``phases()`` then leaves out what needs it. Nothing is ever estimated silently: ``tx_done_est`` is named an estimate
because the Pluto driver gives no "burst finished" signal.

The marks, in order::

    accepted          the message was accepted (wall time converted; absent for frames without one)
    submitted         the frame was queued in the scheduler
    dequeued          the scheduler took it
    clear_wait_start  listen before talk began
    clear_granted     a fresh, consistent idle verdict (G1) and the minimum gap are satisfied
    encode_start      the modulator started (baseband, then IQ)
    encode_done       the IQ buffer is ready
    rx_suspended      the receive path is blanked: the transmitter is about to be configured
    tx_configured     LO powered, attenuation set (nothing sent yet)
    iq_submitted      the driver accepted the whole buffer
    tx_done_est       the buffer's duration (plus the gateway's 50 ms margin) has elapsed: an ESTIMATE
    tx_cleanup_done   attenuation back to idle, LO powered down
    rx_configured     the receive path was configured again (the Pluto backend does not reconfigure RX: same mark
                      as cleanup, flagged ``rx_reconfigured = False``)
    first_rx_buffer   the first valid buffer reached the receiver after the guard
    receiver_ready    the receiver reports a known, fresh channel state again
    first_decoded     the first frame decoded after the burst (depends on traffic, not a latency of ours)
    returned          the scheduler's transmit call returned

Phases (seconds), each only when its marks exist:

    queue_wait_s        accepted -> dequeued (or submitted -> dequeued without an accepted mark)
    channel_wait_s      clear_wait_start -> clear_granted (includes the minimum gap)
    encoding_s          encode_start -> encode_done
    radio_config_s      (rx_suspended -> tx_configured) + (tx_done_est -> tx_cleanup_done)
    waveform_s          the buffer's duration (samples / rate), including its 50 ms of silence either side
    receiver_blind_s    rx_suspended -> first_rx_buffer
    rx_recovery_s       tx_done_est -> receiver_ready
    full_rx_recovery_s  rx_suspended -> receiver_ready
    tx_function_s       encode_done -> tx_cleanup_done (what the lab's "TX function" time compares to, minus encoding)
    end_to_end_s        accepted (or submitted) -> tx_cleanup_done
    to_first_decoded_s  tx_done_est -> first_decoded (traffic dependent)
"""
from __future__ import annotations

import statistics
import time
from collections import deque

MARKS = ("accepted", "submitted", "dequeued", "clear_wait_start", "clear_granted", "encode_start", "encode_done",
         "rx_suspended", "tx_configured", "iq_submitted", "tx_done_est", "tx_cleanup_done", "rx_configured",
         "first_rx_buffer", "receiver_ready", "first_decoded", "returned")


class TxTimeline:
    def __init__(self, ref: str = "", kind: str = "", *, simulated: bool = False):
        self.ref, self.kind, self.simulated = ref, kind, simulated
        self.marks: dict[str, float] = {}
        self.wall0 = time.time()
        self.mono0 = time.monotonic()
        self.waveform_s: float | None = None        # the buffer's duration
        self.samples: int | None = None
        self.sample_rate: float | None = None
        self.rx_reconfigured = False
        self.ok: bool | None = None
        self.awaiting_recovery = False              # set by the backend after the burst until receiver_ready

    def mark(self, name: str, t: float | None = None, *, once: bool = True) -> None:
        if name not in MARKS:
            raise ValueError(f"unknown timing mark {name!r}")
        if once and name in self.marks:
            return
        self.marks[name] = time.monotonic() if t is None else t

    def mark_wall(self, name: str, wall: float) -> None:
        """A mark from a wall-clock time (the message's accepted time), placed on the monotonic scale."""
        if wall and wall <= self.wall0:
            self.mark(name, self.mono0 - (self.wall0 - wall))

    def _d(self, a: str, b: str) -> float | None:
        if a in self.marks and b in self.marks:
            return round(max(0.0, self.marks[b] - self.marks[a]), 4)
        return None

    def phases(self) -> dict[str, float | None]:
        m = self.marks
        start = "accepted" if "accepted" in m else "submitted"
        cfg = None
        a, b = self._d("rx_suspended", "tx_configured"), self._d("tx_done_est", "tx_cleanup_done")
        if a is not None and b is not None:
            cfg = round(a + b, 4)
        return {"queue_wait_s": self._d(start, "dequeued"),
                "channel_wait_s": self._d("clear_wait_start", "clear_granted"),
                "encoding_s": self._d("encode_start", "encode_done"),
                "radio_config_s": cfg,
                "waveform_s": None if self.waveform_s is None else round(self.waveform_s, 4),
                "receiver_blind_s": self._d("rx_suspended", "first_rx_buffer"),
                "rx_recovery_s": self._d("tx_done_est", "receiver_ready"),
                "full_rx_recovery_s": self._d("rx_suspended", "receiver_ready"),
                "tx_function_s": self._d("encode_done", "tx_cleanup_done"),
                "end_to_end_s": self._d(start, "tx_cleanup_done"),
                "to_first_decoded_s": self._d("tx_done_est", "first_decoded")}

    def to_dict(self) -> dict:
        return {"ref": self.ref, "kind": self.kind, "simulated": self.simulated, "ok": self.ok,
                "started_at": round(self.wall0, 3), "samples": self.samples, "sample_rate": self.sample_rate,
                "rx_reconfigured": self.rx_reconfigured, "recovered": "receiver_ready" in self.marks,
                "marks_s": {k: round(v - self.mono0, 4) for k, v in sorted(self.marks.items(), key=lambda kv: kv[1])},
                "phases": self.phases()}


class TimelineLog:
    """The last ``keep`` timelines and per-phase statistics over them."""

    def __init__(self, keep: int = 50):
        self.items: deque[TxTimeline] = deque(maxlen=keep)

    def add(self, t: TxTimeline) -> None:
        self.items.append(t)

    def summary(self) -> dict:
        out: dict[str, dict] = {}
        names = ("queue_wait_s", "channel_wait_s", "encoding_s", "radio_config_s", "waveform_s", "receiver_blind_s",
                 "rx_recovery_s", "full_rx_recovery_s", "tx_function_s", "end_to_end_s", "to_first_decoded_s")
        ph = [t.phases() for t in self.items]
        for n in names:
            v = [p[n] for p in ph if p.get(n) is not None]
            out[n] = {"n": len(v)} if not v else {"n": len(v), "min": round(min(v), 4), "mean": round(statistics.fmean(v), 4),
                                                  "max": round(max(v), 4)}
        return out

    def to_dict(self, recent: int = 10) -> dict:
        return {"count": len(self.items), "summary": self.summary(),
                "recent": [t.to_dict() for t in list(self.items)[-recent:]],
                "note": "measurement only; tx_done_est is an estimate (no burst-finished signal from the driver); "
                        "definitions: radio/timing.py"}
