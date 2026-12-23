# SPDX-License-Identifier: MIT
"""Serial-line discipline for a DM32 on the programming cable (gateway side, no firmware change needed).

Why (firmware session, PR #26 ``docs/post-rc1/VOICE_OVER_CABLE.md`` §5–6, SOURCE REVIEW, untested on a DM32):

* the cable's host data line is also the radio's PTT line;
* on another radio with the same jack, traffic in both directions at once latched that line until a power cycle,
  and a latched line reads as a held PTT;
* the radio forwards a received M17 stream to the host (a frame every 40 ms) only while the host keeps a session
  open, and the session lapses 30 s after the host's last valid KISS frame (``M17L_SESSION_MS``).

So polling GET_STATUS every 0.25 s during a received call (the gateway contract's first plan, F4) sends in both
directions at once. It is **not** assumed safe. The rules here:

1. **Never write while the radio is sending to us.** Bytes that arrive outside the answer window of our own last
   request (``answer_window_s``) are the radio talking on its own: a forwarded stream, an inbound message. From then
   on the gateway writes nothing until the line has been silent for ``quiet_resume_s`` (a stream frame comes every
   40 ms, so 0.3 s of silence means the stream ended or stopped being forwarded) plus ``guard_s``.
2. **Poll slowly when nothing needs a fresh reading** (``idle_interval_s``, default 5 s, still well inside the 30 s
   session), **faster only while a transmission waits** for a fresh channel report (``pre_tx_interval_s``), and
   never faster than ``answer_window_s`` + margin, so a stream that starts is seen before the next request.
3. **While the radio reports an M17 call** (``rx_active``, firmware F1) but is not forwarding it, poll at
   ``rx_active_interval_s`` only.

Without firmware session retention (proposal R2, not implemented in firmware): a forwarded call longer than the
30 s session loses its session while the gateway stays silent, the radio stops forwarding, the gateway sees the
silence and sends one request, which reopens the session. A request sent while the session is closed cannot overlap
forwarding, because the radio forwards only after it has received that complete frame. The cost: the forwarded audio
has a gap at each 30 s boundary. Today this costs nothing, because the DM32 backend does not take voice from the
cable.

With R2 (the radio keeps the session while it forwards a stream, and restarts the 30 s count at the stream's end):
the same rules apply unchanged. The stream is no longer cut. ``session_retention`` only changes what the health
report says and whether the gateway expects gaps. The firmware has not yet said how a radio would announce R2. A
proposal is in FIRMWARE_HANDOFF.md (F6).

What this cannot do: prevent a latch the radio causes on its own, or prove anything about the DM32's electrical
behaviour. That is hardware check H3 (dummy load, operator).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

QUIET, PRE_TX, RX_ACTIVE, IDLE, POST_CALL, HD_CALL = "quiet", "pre_tx", "rx_active", "idle", "post_call", "hd_call"


@dataclass
class LineConfig:
    idle_interval_s: float = 10.0
    pre_tx_interval_s: float = 0.5
    rx_active_interval_s: float = 2.0
    answer_window_s: float = 0.15
    quiet_resume_s: float = 0.3
    guard_s: float = 0.1
    session_s: float = 30.0
    session_retention: bool = False


@dataclass
class LineDecision:
    mode: str
    may_write: bool
    interval_s: float
    detail: str = ""


def decide(now: float, cfg: LineConfig, *, last_unsolicited: float | None, want_fresh_until: float,
           rx_active: bool | None, last_write: float | None, keepalive_pending: bool = False) -> LineDecision:
    """The line rule at ``now`` (monotonic seconds). Pure: the same inputs give the same answer."""
    if last_unsolicited is not None and now - last_unsolicited < cfg.quiet_resume_s + cfg.guard_s:
        return LineDecision(QUIET, False, float("inf"),
                            f"the radio sent on its own {now - last_unsolicited:.2f} s ago; silent until the line "
                            f"has been quiet {cfg.quiet_resume_s + cfg.guard_s:g} s")
    if keepalive_pending:
        # a call just ended: one keepalive inside the radio's 2 s window keeps the session and the role (firmware
        # handoff §5); the line has been quiet for quiet_resume + guard already
        return LineDecision(POST_CALL, True, cfg.answer_window_s + 0.1, "one keepalive after the call (2 s window)")
    if rx_active:
        return LineDecision(RX_ACTIVE, True, max(cfg.rx_active_interval_s, cfg.answer_window_s + 0.1),
                            "the radio reports an M17 call; polling slowly")
    if now < want_fresh_until:
        return LineDecision(PRE_TX, True, max(cfg.pre_tx_interval_s, cfg.answer_window_s + 0.1),
                            "a transmission waits for a fresh channel report")
    interval = min(cfg.idle_interval_s, max(1.0, cfg.session_s / 3))
    return LineDecision(IDLE, True, interval, "")


class LineWatch:
    """A transport proxy that records when bytes go each way. It changes nothing on the wire: the backend uses what it
    records to decide when the SDK may write (``decide``), and its counters are the evidence that it held."""

    def __init__(self, inner, cfg: LineConfig, clock=time.monotonic):
        self.inner, self.cfg, self.clock = inner, cfg, clock
        self._lock = threading.Lock()
        self.last_write: float | None = None
        self.last_read: float | None = None
        self.last_unsolicited: float | None = None
        self.counters = {"writes": 0, "bytes_out": 0, "reads": 0, "bytes_in": 0, "unsolicited_reads": 0,
                         "writes_while_radio_sending": 0}

    # Transport interface ------------------------------------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return bool(getattr(self.inner, "is_open", False))

    @is_open.setter
    def is_open(self, v: bool) -> None:
        try:
            self.inner.is_open = v
        except AttributeError:
            pass

    def open(self) -> None:
        self.inner.open()

    def close(self) -> None:
        self.inner.close()

    def describe(self) -> str:
        d = getattr(self.inner, "describe", None)
        return d() if callable(d) else type(self.inner).__name__

    def write(self, data: bytes) -> None:
        now = self.clock()
        with self._lock:
            if self.last_unsolicited is not None and now - self.last_unsolicited < self.cfg.quiet_resume_s:
                self.counters["writes_while_radio_sending"] += 1
            self.counters["writes"] += 1
            self.counters["bytes_out"] += len(data)
            self.last_write = now
        self.inner.write(data)

    def read(self, timeout: float) -> bytes:
        b = self.inner.read(timeout)
        if b:
            now = self.clock()
            with self._lock:
                self.counters["reads"] += 1
                self.counters["bytes_in"] += len(b)
                self.last_read = now
                if self.last_write is None or now - self.last_write > self.cfg.answer_window_s:
                    self.last_unsolicited = now
                    self.counters["unsolicited_reads"] += 1
        return b

    def __getattr__(self, name):          # anything else the SDK may look at (port, baudrate, ...)
        return getattr(self.inner, name)

    def snapshot(self) -> dict:
        now = self.clock()
        with self._lock:
            return {"counters": dict(self.counters),
                    "since_write_s": None if self.last_write is None else round(now - self.last_write, 3),
                    "since_unsolicited_s": None if self.last_unsolicited is None
                    else round(now - self.last_unsolicited, 3)}


@dataclass
class LineState:
    cfg: LineConfig = field(default_factory=LineConfig)
    want_fresh_until: float = 0.0
    last: LineDecision | None = None
    mode_changes: int = 0
    quiet_periods: int = 0
    quiet_s: float = 0.0
    _quiet_since: float | None = None

    def note(self, d: LineDecision, now: float) -> None:
        if self.last is None or d.mode != self.last.mode:
            self.mode_changes += 1
            if d.mode == QUIET:
                self.quiet_periods += 1
                self._quiet_since = now
            elif self._quiet_since is not None:
                self.quiet_s += now - self._quiet_since
                self._quiet_since = None
        self.last = d

    def to_dict(self) -> dict:
        d = self.last
        return {"mode": d.mode if d else None, "may_write": d.may_write if d else None,
                "interval_s": None if d is None or d.interval_s == float("inf") else d.interval_s,
                "detail": d.detail if d else "", "mode_changes": self.mode_changes,
                "quiet_periods": self.quiet_periods, "quiet_s": round(self.quiet_s, 2),
                "session_retention": self.cfg.session_retention,
                "rules": {"idle_interval_s": self.cfg.idle_interval_s, "pre_tx_interval_s": self.cfg.pre_tx_interval_s,
                          "rx_active_interval_s": self.cfg.rx_active_interval_s,
                          "answer_window_s": self.cfg.answer_window_s, "quiet_resume_s": self.cfg.quiet_resume_s,
                          "guard_s": self.cfg.guard_s, "session_s": self.cfg.session_s}}
