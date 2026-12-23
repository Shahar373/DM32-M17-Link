# SPDX-License-Identifier: MIT
"""Central radio scheduler: the only path to ``backend.transmit``.

* one transmission at a time (half duplex; the backend blanks its receiver while it transmits);
* the TX gate is asked immediately before each key-up, not when the job was queued;
* listen before talk: transmits only on a fresh, consistent "clear" from the backend (``channel_state`` and
  ``base.channel_verdict``). Busy, unknown, stale and inconsistent reports all block; the job waits up to
  ``channel_clear_timeout_s`` and is then refused with the verdict's code (``channel_busy``, ``channel_unknown``,
  ``channel_stale``, ``channel_inconsistent``). The verdict is taken again right before key-up;
* a minimum gap between transmissions and an airtime limit per transmission;
* duplicate jobs (same ``ref``) are refused while one is queued or on air;
* priorities: lower number first (0 = operator test, 3 = receipts, 4 = voice, 5 = messages, 9 = return
  telemetry);
* a frame may carry ``prepare``: called once, after the gate and right before the backend, to rebuild its payload from
  current measurements or to refuse (return telemetry: destination changed, stale, higher-priority traffic waits);
* no retries here: a failed or refused job returns to its owner (messaging / voice), whose bounded retry policy
  decides. The scheduler never re-sends anything on its own;
* a TX watchdog: a transmission that has not returned ``TX_WATCHDOG_MARGIN_S`` after its own airtime is reported
  failed, TX is disarmed, and nothing else is keyed (``tx_stuck``) until the backend call really returns. The
  backend's own thread cannot be killed from here; the alert tells the operator, and the systemd watchdog still
  restarts the service if the event loop itself stops.
"""
from __future__ import annotations

import asyncio
import itertools
import time
from dataclasses import dataclass, field

from ..aio import stop_task, wait_within
from ..events import EventBus
from .base import CHANNEL_MAX_AGE_S, RadioBackend, TxFrame, TxResult, channel_verdict
from .timing import TimelineLog, TxTimeline
from .txgate import GateDecision, TxGate

FRAME_S = 0.040          # one M17 frame: 192 symbols at 4800 Bd
TX_WATCHDOG_MARGIN_S = 10.0


def packet_airtime(nbytes: int) -> float:
    """Preamble + LSF + packet frames (25 bytes each incl. type and CRC) + EoT."""
    frames = (nbytes + 2 + 24) // 25
    return (frames + 3) * FRAME_S


def voice_airtime(nframes: int) -> float:
    return (nframes + 3) * FRAME_S


class TxRefused(Exception):
    def __init__(self, decision: GateDecision):
        super().__init__(f"{decision.reason}: {decision.detail}")
        self.decision = decision


class TxRejected(Exception):
    """The job itself is not acceptable (too long, duplicate, scheduler stopped)."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


@dataclass(order=True)
class _Job:
    prio: int
    seq: int
    frame: TxFrame = field(compare=False)
    fut: asyncio.Future = field(compare=False)
    queued_at: float = field(compare=False, default_factory=time.time)
    cancelled: bool = field(compare=False, default=False)


class RadioScheduler:
    def __init__(self, backend: RadioBackend, gate: TxGate, bus: EventBus, *, max_tx_seconds: float,
                 max_voice_seconds: float, min_gap_s: float, channel_clear_timeout_s: float):
        self.backend = backend
        self.timing = TimelineLog()
        self.gate = gate
        self.bus = bus
        self.max_tx_seconds = max_tx_seconds
        self.max_voice_seconds = max_voice_seconds
        self.min_gap_s = min_gap_s
        self.channel_clear_timeout_s = channel_clear_timeout_s
        self._q: asyncio.PriorityQueue[_Job] = asyncio.PriorityQueue()
        self._seq = itertools.count()
        self._refs: dict[str, _Job] = {}
        self._task: asyncio.Task | None = None
        self.tx_active: TxFrame | None = None
        self._last_tx_end = 0.0
        self.stats = {"submitted": 0, "transmitted": 0, "failed": 0, "refused": 0, "busy_waits": 0,
                      "busy_timeouts": 0, "airtime_s": 0.0, "cancelled": 0}
        self.last_result: dict | None = None
        self.tx_hooks: list = []     # fn(frame, result, airtime_s) after every key-up (the gateway stores them)
        self.stuck: dict | None = None   # set while a transmission overran its watchdog and has not returned
        self.channel_max_age_s = CHANNEL_MAX_AGE_S
        # extra per-frame checks (G16: the autonomous session's limits); each fn(frame) -> GateDecision
        self.frame_checks: list = []
        self.holds: list = []            # more of the same (live voice from the browser)
        self.hold = lambda: ""           # why the channel is taken by something the backend does not report (an HD DATA burst)

    # ---- life cycle -----------------------------------------------------------------------------------------
    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="radio-scheduler")

    async def stop(self) -> None:
        t, self._task = self._task, None
        await stop_task(t)
        while not self._q.empty():
            j = self._q.get_nowait()
            if not j.fut.done():
                j.fut.set_exception(TxRejected("stopped", "the scheduler stopped"))
        self._refs.clear()

    # ---- API ------------------------------------------------------------------------------------------------
    def estimate(self, frame: TxFrame) -> float:
        if frame.kind == "voice":
            # one M17 stream frame carries 16 bytes of Codec 2 at 3200 (two 20 ms frames), 8 bytes at 1600
            per = {3200: 16, 4400: 22}.get(frame.voice_mode, 8)
            return voice_airtime(-(-len(frame.voice_frames) // per))
        n = len((frame.text or "").encode("utf-8")) + 2 if frame.text is not None else len(frame.payload) + 1
        return packet_airtime(n)

    READY_STATES = ("connected", "rx", "tx")

    def check(self, channel: bool = False) -> GateDecision:
        """Whether a transmission could start now. ``channel=True`` (the services, before they submit) also asks for
        a channel report and waits on one that is unknown, stale or inconsistent; a busy channel is waited for in
        the worker instead (up to ``channel_clear_timeout_s``)."""
        if self.stuck is not None:
            return GateDecision(False, "tx_stuck", f"the transmission {self.stuck['ref']} has not returned")
        # a radio that is down, reconnecting or missing is a reason to wait, not a failed attempt
        d = self.gate.check(self.backend.device_inhibited(), self.backend.device_tx_ready())
        if d.allowed and self.backend.state not in self.READY_STATES:
            return GateDecision(False, "radio_unavailable", f"the radio is {self.backend.state}")
        if d.allowed and channel:
            self.backend.want_channel_report()
            clear, code, why = self.channel()
            if not clear and code != "channel_busy":
                return GateDecision(False, code, why)
        return d

    def _frame_check(self, f: TxFrame) -> GateDecision:
        for fn in self.frame_checks:
            try:
                d = fn(f)
            except Exception as e:  # noqa: BLE001
                d = GateDecision(False, "gate_error", f"{type(e).__name__}: {e}")
            if not d.allowed:
                return d
        return GateDecision(True)

    def submit(self, frame: TxFrame, prio: int = 5) -> asyncio.Future:
        """Queue one transmission; the future resolves to a TxResult or raises TxRefused / TxRejected."""
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        frame.airtime_s = self.estimate(frame)
        limit = self.max_voice_seconds if frame.kind == "voice" else self.max_tx_seconds
        if frame.airtime_s > limit + 1e-6:
            fut.set_exception(TxRejected("too_long", f"{frame.airtime_s:.2f} s on air, limit {limit} s"))
            return fut
        if frame.ref and frame.ref in self._refs:
            fut.set_exception(TxRejected("duplicate", f"{frame.ref} is already queued or on air"))
            return fut
        if self._task is None:
            fut.set_exception(TxRejected("stopped", "the scheduler is not running"))
            return fut
        job = _Job(prio, next(self._seq), frame, fut)
        tl = TxTimeline(frame.ref, frame.kind, simulated=not self.backend.physical)
        tl.mark_wall("accepted", frame.accepted_at)
        tl.mark("submitted")
        frame.timeline = tl
        if frame.ref:
            self._refs[frame.ref] = job
        self._q.put_nowait(job)
        self.stats["submitted"] += 1
        return fut

    def cancel(self, ref: str) -> bool:
        """Cancel a queued job. A job already on air cannot be cancelled (it is a few seconds at most)."""
        j = self._refs.get(ref)
        if j is None or (self.tx_active is not None and self.tx_active.ref == ref):
            return False
        j.cancelled = True
        if not j.fut.done():
            j.fut.set_exception(TxRejected("cancelled", "cancelled before transmission"))
        self._refs.pop(ref, None)
        self.stats["cancelled"] += 1
        return True

    def stop_active(self, ref: str, by: str = "") -> bool:
        """The operator cancels what the backend has now. False: it does not have it, or the backend cannot take anything back."""
        f = self.tx_active
        if f is None or not ref or f.ref != ref or self.backend.request_stop("cancelled", kind="abort", by=by) is None:
            return False
        f.stopped = True
        self.stats["cancelled"] += 1
        return True

    def waiting_before(self, prio: int) -> int:
        """Queued jobs that go before ``prio`` (not the one the worker holds now)."""
        return sum(1 for j in self._q._queue if j.prio < prio and not j.cancelled and not j.fut.done())

    @property
    def depth(self) -> int:
        return len(self._refs)

    def queue_view(self) -> list[dict]:
        out = [{"ref": j.frame.ref, "kind": j.frame.kind, "dst": j.frame.dst, "prio": j.prio,
                "airtime_s": round(j.frame.airtime_s, 2), "queued_at": j.queued_at,
                "on_air": self.tx_active is j.frame}
               for j in sorted(self._refs.values())]
        return out

    # ---- worker ---------------------------------------------------------------------------------------------
    async def _run(self) -> None:
        while True:
            job = await self._q.get()
            if job.cancelled or job.fut.done():
                continue
            try:
                res = await self._one(job)
                if not job.fut.done():
                    job.fut.set_result(res)
            except Exception as e:  # noqa: BLE001
                if not job.fut.done():
                    job.fut.set_exception(e)
            finally:
                if job.frame.ref and self._refs.get(job.frame.ref) is job:
                    self._refs.pop(job.frame.ref, None)

    def channel(self) -> tuple[bool, str, str]:
        """The listen-before-talk verdict now. Any failure to get one is an unknown channel."""
        try:
            for h in (self.hold, *self.holds):
                if why := h():
                    return False, "channel_busy", why
            return channel_verdict(self.backend.channel_state(), self.channel_max_age_s)
        except Exception as e:  # noqa: BLE001
            return False, "channel_unknown", f"channel report failed: {type(e).__name__}: {e}"

    async def _wait_clear(self) -> None:
        t0 = time.monotonic()
        waited = False
        while True:
            clear, code, why = self.channel()
            if clear:
                break
            waited = True
            if time.monotonic() - t0 >= self.channel_clear_timeout_s:
                if code != "channel_busy":
                    # nothing was sent and nothing is known: a reason to wait (like a radio that is down), not a
                    # failed attempt
                    self.stats["channel_unknown_refusals"] = self.stats.get("channel_unknown_refusals", 0) + 1
                    raise TxRefused(GateDecision(False, code, why))
                self.stats["busy_timeouts"] += 1
                raise TxRejected(code, f"{why} (waited {self.channel_clear_timeout_s:g} s)")
            self.backend.want_channel_report()
            await asyncio.sleep(0.1)
        if waited:
            self.stats["busy_waits"] += 1

    async def _one(self, job: _Job) -> TxResult:
        f = job.frame
        tl = f.timeline
        if tl is not None:
            tl.mark("dequeued")
            self.timing.add(tl)
        # listen before talk: a fresh, consistent "clear"; then the minimum gap; then the same verdict again right
        # before key-up (the channel may have changed while we waited for the gap)
        if tl is not None:
            tl.mark("clear_wait_start")
        for _ in range(3):
            await self._wait_clear()
            gap = self.min_gap_s - (time.monotonic() - self._last_tx_end)
            if gap > 0:
                await asyncio.sleep(gap)
            if self.channel()[0]:
                break
        else:
            clear, code, why = self.channel()
            if not clear:
                if code != "channel_busy":
                    raise TxRefused(GateDecision(False, code, why))
                self.stats["busy_timeouts"] += 1
                raise TxRejected(code, why)
        if tl is not None:
            tl.mark("clear_granted")
        if job.cancelled:
            raise TxRejected("cancelled", "cancelled before transmission")
        # the gate, immediately before key-up
        try:
            d = self.check()
        except Exception as e:  # noqa: BLE001  - fail safe: a gate that cannot answer refuses
            d = GateDecision(False, "gate_error", f"{type(e).__name__}: {e}")
        if d.allowed:
            d = self._frame_check(f)
        if d.allowed and f.prepare is not None:
            try:
                d = f.prepare(f)
                if d.allowed:
                    f.airtime_s = self.estimate(f)
                    if f.airtime_s > self.max_tx_seconds + 1e-6:
                        d = GateDecision(False, "too_long", f"{f.airtime_s:.2f} s on air")
            except Exception as e:  # noqa: BLE001  - a report that cannot be built is not sent
                d = GateDecision(False, "prepare_error", f"{type(e).__name__}: {e}")
        if not d.allowed:
            self.stats["refused"] += 1
            raise TxRefused(d)
        self.tx_active = f
        self.bus.publish("radio.tx", {"phase": "start", "ref": f.ref, "kind": f.kind, "dst": f.dst,
                                      "airtime_s": round(f.airtime_s, 2), "simulated": not self.backend.physical})
        t_key = time.time()
        task = asyncio.ensure_future(self.backend.transmit(f))
        try:
            # never cancelled on timeout: the driver call is left to finish (and key down) by itself
            res = await wait_within(task, f.airtime_s + TX_WATCHDOG_MARGIN_S, cancel_on_timeout=False)
        except asyncio.TimeoutError:
            self._stuck(f, task, t_key)
            res = TxResult(False, t_key, time.time(), 0.0,
                           f"TX watchdog: no return after {f.airtime_s + TX_WATCHDOG_MARGIN_S:.0f} s",
                           simulated=not self.backend.physical, ambiguous=True)
        except Exception as e:  # noqa: BLE001
            res = TxResult(False, time.time(), time.time(), 0.0, f"backend error: {e}",
                           simulated=not self.backend.physical)
        finally:
            self.tx_active = None
            self._last_tx_end = time.monotonic()
            if tl is not None:
                tl.mark("returned")
        if res.withheld and not res.ok:              # certain that nothing went out: neither an attempt nor airtime
            self.stats["refused"] += 1
            self.last_result = {"ref": f.ref, "ok": False, "detail": res.detail, "at": res.ended_at, "airtime_s": 0.0, "evidence": ""}
            self.bus.publish("radio.tx", {"phase": "end", **self.last_result, "kind": f.kind, "dst": f.dst, "simulated": res.simulated})
            if res.withheld in ("cancelled", "channel_busy"):
                raise TxRejected(res.withheld, res.detail)
            raise TxRefused(GateDecision(False, res.withheld, res.detail))
        # what counts against the budgets: the measured airtime, or the estimate when the backend reported none
        # (a failed transmission may still have put RF out, so it counts too)
        if tl is not None:
            tl.ok = res.ok
        counted = res.airtime_s if res.airtime_s > 0 else f.airtime_s
        self.gate.note_tx(counted, activity=f.kind != "telemetry")
        for fn in self.tx_hooks:
            try:
                fn(f, res, counted)
            except Exception:  # noqa: BLE001
                pass
        if res.ok:
            self.stats["transmitted"] += 1
            self.stats["airtime_s"] = round(self.stats["airtime_s"] + res.airtime_s, 3)
            self.backend.counters["tx_frames"] += 1
        else:
            self.stats["failed"] += 1
            self.backend.counters["tx_failed"] += 1
        self.last_result = {"ref": f.ref, "ok": res.ok, "detail": res.detail, "at": res.ended_at,
                            "airtime_s": round(res.airtime_s, 3), "evidence": res.evidence}
        self.bus.publish("radio.tx", {"phase": "end", **self.last_result, "kind": f.kind, "dst": f.dst,
                                      "simulated": res.simulated})
        return res

    def _stuck(self, f: TxFrame, task: asyncio.Future, t_key: float) -> None:
        self.stuck = {"ref": f.ref, "kind": f.kind, "since": t_key}
        self.stats["watchdog"] = self.stats.get("watchdog", 0) + 1
        self.gate.disarm("tx_stuck")
        self.bus.publish("radio.tx", {"phase": "stuck", "ref": f.ref, "kind": f.kind, "since": t_key,
                                      "simulated": not self.backend.physical})

        def _done(_t) -> None:
            if not _t.cancelled():
                _t.exception()           # retrieved: the late result is only logged by the watchdog event
            self.stuck = None
            self.bus.publish("radio.tx", {"phase": "unstuck", "ref": f.ref, "kind": f.kind,
                                          "simulated": not self.backend.physical})
        task.add_done_callback(_done)

    def to_dict(self) -> dict:
        return {"depth": self.depth, "stuck": self.stuck, "on_air": self.tx_active.ref if self.tx_active else None,
                "stats": dict(self.stats), "last_result": self.last_result, "queue": self.queue_view(),
                "timing": self.timing.to_dict(),
                "limits": {"max_tx_seconds": self.max_tx_seconds, "max_voice_seconds": self.max_voice_seconds,
                           "min_gap_s": self.min_gap_s}}
