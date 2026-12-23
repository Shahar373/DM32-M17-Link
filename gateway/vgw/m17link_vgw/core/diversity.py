# SPDX-License-Identifier: MIT
"""A second, receive-only receiver (RSP1B) beside the DM32: ``[radio] rsp1b_monitor = true`` with ``backend = "dm32"``.

The DM32 stays the gateway's radio: transmitting, arming, listen-before-talk and receipts look at it alone, so nothing that happens to the SDR can
cause or allow a transmission, and an SDR that fails takes nothing down with it.

One transmission heard by both is one message:
* the SDR's copy waits ``dual.hold_s`` for the DM32's. When that comes, the SDR's copy is only counted. Otherwise it is delivered, marked ``path = rsp1b``;
* a voice call that the DM32 received with gaps waits for the SDR's copy, and the copy with fewer missing frames is kept. The choice is recorded;
* a DM32 copy that comes after the SDR's was delivered is not stored again, but its receipt is still answered (only the DM32 can);
* receipts and our own transmissions heard by the SDR are counted, never acted on.
Copies pair one to one, so the same text sent twice stays two messages."""
from __future__ import annotations

import asyncio
import collections
import dataclasses
import time

from ..radio.base import RxFrame

PRIMARY, MONITOR = "dm32", "rsp1b"
VOICE_GAP_S = 6.0                                    # both copies of a call end within this time of each other


def _key(f: RxFrame) -> tuple:
    src = f.src.upper()
    if f.kind == "text":
        return "text", src, f.text or ""
    if f.kind == "location":
        p = f.location or {}
        return "location", src, round(float(p.get("lat") or 0), 4), round(float(p.get("lon") or 0), 4)
    if f.kind == "voice":
        return "voice", src, f.voice_codec, f.voice_mode
    return f.kind, src, bytes(f.payload)


def _lost(f: RxFrame) -> int:
    """Frames that this copy lacks; an unknown end counts as one more."""
    r = f.voice_rx or {}
    return sum(int(r.get(k) or 0) for k in ("frames_missing", "frames_untrusted", "frames_lead_missing")) + bool(r.get("tail_unknown", True))


def _same_call(a: RxFrame, b: RxFrame) -> bool:
    """Do two codec streams share enough frames to be one call? Silence repeats, so the count is of different frames."""
    n = 11 if a.voice_codec == "imbe_4400" else 8
    x, y = ({f.voice_frames[i:i + n] for i in range(0, len(f.voice_frames), n)} for f in (a, b))
    return len(x & y) >= .25 * min(len(x), len(y))


@dataclasses.dataclass
class _Seen:
    path: str
    frame: RxFrame
    at: float
    paired: bool = False
    delivered: bool = False
    task: asyncio.Task | None = None


class Diversity:
    def __init__(self, cfg, deliver, *, late_primary=None, monitor_ok=lambda: False, clock=time.monotonic):
        self.cfg, self.deliver, self.late_primary, self.monitor_ok, self.clock = cfg, deliver, late_primary, monitor_ok, clock
        self.window_s, self.hold_s = cfg.radio.dual.window_s, cfg.radio.dual.hold_s
        self.seen: dict[tuple, collections.deque] = {}
        self.stats = {p: {"heard": 0, "delivered": 0, "duplicates": 0, "only_here": 0} for p in (PRIMARY, MONITOR)}
        self.stats["both"] = 0
        self.stats["voice_choice"] = {PRIMARY: 0, MONITOR: 0}
        self.stats["monitor_own_transmissions"] = self.stats["monitor_receipts_ignored"] = 0
        self.last: dict | None = None

    def _expire(self) -> None:
        now = self.clock()
        for k in list(self.seen):
            q = self.seen[k]
            while q and now - q[0].at > self.window_s and q[0].delivered:
                r = q.popleft()
                self.stats[r.path]["only_here"] += not r.paired
            if not q:
                del self.seen[k]

    def _partner(self, k, path, f) -> _Seen | None:
        for r in self.seen.get(k, ()):
            if r.path != path and not r.paired:
                if f.kind != "voice":
                    return r
                if self.clock() - r.at <= VOICE_GAP_S + self.hold_s and _same_call(r.frame, f):
                    return r
        return None

    async def on(self, f: RxFrame, path: str) -> None:
        f.path = path
        self._expire()
        self.stats[path]["heard"] += 1
        if path == MONITOR:
            if f.src.upper() == self.cfg.gateway.callsign.upper():
                self.stats["monitor_own_transmissions"] += 1            # our own transmitter, heard from outside
                return
            if f.kind == "ack":
                self.stats["monitor_receipts_ignored"] += 1
                return
            f.ackreq = False                                              # an SDR cannot answer
        if f.kind == "ack":
            await self.deliver(f)
            return
        k = _key(f)
        other = self._partner(k, path, f)
        if other is None:
            r = _Seen(path, f, self.clock())
            self.seen.setdefault(k, collections.deque(maxlen=64)).append(r)
            wait = path == MONITOR or (f.kind == "voice" and _lost(f) > 0 and self.monitor_ok())
            if wait:
                r.task = asyncio.create_task(self._later(r, VOICE_GAP_S if f.kind == "voice" else self.hold_s), name="diversity-hold")
            else:
                await self._out(r)
            return
        other.paired = True
        self.stats["both"] += 1
        self.last = {"kind": f.kind, "src": f.src, "at": time.time(), "first": other.path}
        if not other.delivered:
            pick, loser = (f, other.frame) if path == PRIMARY else (other.frame, f)
            if f.kind == "voice":
                if _lost(loser) < _lost(pick):
                    pick, loser = loser, pick
                self.stats["voice_choice"][pick.path] += 1
                pick.voice_rx = dict(pick.voice_rx or {}) | {"also_heard_by": loser.path, "other_copy_lost": _lost(loser)}
            self.stats[loser.path]["duplicates"] += 1
            self.last["kept"] = pick.path
            other.frame, other.path = pick, pick.path
            await self._out(other)
            return
        self.stats[path]["duplicates"] += 1
        self.last["kept"] = other.path
        if path == PRIMARY and f.ackreq and self.late_primary:
            self.late_primary(f)

    async def _later(self, r: _Seen, delay: float) -> None:
        await asyncio.sleep(delay)
        await self._out(r)

    async def _out(self, r: _Seen) -> None:
        if r.delivered:
            return
        r.delivered = True
        self.stats[r.path]["delivered"] += 1
        await self.deliver(r.frame)

    async def stop(self) -> None:
        """Deliver what still waits: it was received."""
        for r in [r for q in self.seen.values() for r in q]:
            if r.task and not r.delivered:
                r.task.cancel()
                await self._out(r)

    def to_dict(self) -> dict:
        self._expire()
        return {**self.stats, "waiting": sum(not r.delivered for q in self.seen.values() for r in q), "last": self.last, "window_s": self.window_s,
                "hold_s": self.hold_s}


class Monitor:
    """The SDR's own life: its lock, its start, its failures. The gateway only asks how it is."""
    RETRY_S = 15.0

    def __init__(self, cfg, sink, backend=None):
        from ..radio.devlocks import Claim
        from ..radio.rsp1b import Rsp1bRxBackend
        self.backend = backend or Rsp1bRxBackend(cfg)
        self.claim = Claim(cfg, "m17link-vgw monitor", monitor=True)
        self.backend.on_rx(lambda f: sink(f, MONITOR))
        self._task: asyncio.Task | None = None
        self.released = False                        # an operator lent the receiver to another program

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="rsp1b-monitor")

    async def _run(self) -> None:
        while not self.released:
            why = self.claim.take()
            if not why:
                try:
                    await self.backend.start()
                    return
                except Exception as e:  # noqa: BLE001 - the second receiver never stops the gateway
                    why = f"{type(e).__name__}: {e}"
                    self.claim.release()
            self.backend.set_state("unavailable", why[:300])
            await asyncio.sleep(self.RETRY_S)

    async def stop(self) -> None:
        t, self._task = self._task, None
        if t:
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)
        try:
            await self.backend.stop()
        except Exception:  # noqa: BLE001
            pass
        self.claim.release()

    async def release(self) -> None:
        self.released = True
        await self.stop()
        self.backend.set_state("stopped", "released for another program")

    def reclaim(self) -> None:
        if self.released:
            self.released = False
            self.start()

    @property
    def ok(self) -> bool:
        return self.backend.state in ("connected", "rx")

    def health(self) -> dict:
        return {"state": self.backend.state, "released": self.released, "path": MONITOR, "receive_only": True, "last_error": self.backend.last_error,
                "data_path": self.backend.data_path(), "health": self.backend.health()}
