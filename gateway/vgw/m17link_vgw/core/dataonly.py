# SPDX-License-Identifier: MIT
"""DATA ONLY transfer status (Session 4, PR #39) as the gateway shows it. **Simulation stage: no transport exists.**

There is no DATA ONLY path to a radio yet: ``datavoice`` is host-side reference code, the firmware side
(``m17l_aplmin``) is an integration request to the firmware session (IR-S4-3) and the shared reliability layer is the
reliable-messaging session's (IR-S4-2). So this service does exactly two things:

* it keeps the *status model* the UI needs (states and delivery levels, same words as ``m17link_dv.dataonly.reliability``,
  copied here so the gateway does not depend on an unmerged package), a bounded RAM-only list, nothing persisted;
* on the **simulator backend only** it can run a scripted transfer (``simulate``) so the web UI, the API and the events
  can be exercised. On any physical backend ``simulate`` is refused. Nothing here keys a transmitter.

Delivery levels never include "played on the handheld": nothing can observe it.
"""
from __future__ import annotations

import asyncio
import collections
import time

from ..config import Config
from ..events import EventBus
from .messages import MessageError

STATES = ("queued", "sending", "waiting_ack", "delivered", "sent_unconfirmed", "failed", "rejected", "cancelled", "expired")
FINAL = {"delivered", "sent_unconfirmed", "failed", "rejected", "cancelled", "expired"}
LEVELS = ("gateway_received", "submitted_to_radio", "transmitted", "app_delivered")   # never "played_on_handheld"
MAX_BYTES = 4096
KEEP = 100


class DataOnlyService:
    def __init__(self, cfg: Config, bus: EventBus):
        self.cfg, self.bus = cfg, bus
        self.items: collections.OrderedDict[str, dict] = collections.OrderedDict()
        self._n = 0
        self._tasks: dict[str, asyncio.Task] = {}

    # ---- what the UI shows ---------------------------------------------------------------------------------
    def info(self) -> dict:
        return {"stage": "simulation", "transport": False,
                "note": "No DATA ONLY transport to a radio exists yet (PR #39 reference code, firmware IR-S4-3, "
                        "reliability IR-S4-2). Transfers below come from the simulator only.",
                "can_simulate": self.cfg.simulated, "max_bytes": MAX_BYTES,
                "states": list(STATES), "levels": list(LEVELS)}

    def list(self) -> list[dict]:
        return [dict(v) for v in reversed(self.items.values())]

    def get(self, ref: str) -> dict | None:
        v = self.items.get(ref)
        return dict(v) if v else None

    # ---- simulation ----------------------------------------------------------------------------------------
    def simulate(self, peer: str, size: int, *, direction: str = "out", confirmed: bool = True, outcome: str = "delivered",
                 frame_loss: float = 0.02, step_s: float = 0.2) -> dict:
        if not self.cfg.simulated:
            raise MessageError("not_simulated", "DATA ONLY transfers can only be simulated on the simulator backend", 409)
        if direction not in ("in", "out"):
            raise MessageError("bad_request", "direction must be in or out", 422)
        if not 1 <= size <= MAX_BYTES:
            raise MessageError("bad_request", f"size must be 1..{MAX_BYTES} bytes", 422)
        if outcome not in ("delivered", "failed", "rejected", "expired", "sent_unconfirmed"):
            raise MessageError("bad_request", "unknown outcome", 422)
        route = self._route(size, confirmed, frame_loss)
        self._n += 1
        ref = f"sim{self._n:04d}"
        item = {"ref": ref, "direction": direction, "peer": peer.upper(), "bytes": size, "confirmed": bool(confirmed),
                "state": "queued", "level": "gateway_received" if direction == "out" else None, "fragments": route["fragments"],
                "done": 0, "attempts": 0, "route": route, "reason": "", "created_at": time.time(), "updated_at": time.time(),
                "simulated": True, "ack": "pending" if confirmed and direction == "out" else "none"}
        self.items[ref] = item
        while len(self.items) > KEEP:
            self.items.popitem(last=False)
        self._emit(item)
        try:
            self._tasks[ref] = asyncio.get_running_loop().create_task(self._run(ref, outcome, step_s))
        except RuntimeError:
            pass
        return dict(item)

    def cancel(self, ref: str) -> dict:
        it = self.items.get(ref)
        if it is None:
            raise MessageError("not_found", "no such transfer", 404)
        if it["state"] in FINAL:
            raise MessageError("conflict", f"cannot cancel in state {it['state']}", 409)
        t = self._tasks.pop(ref, None)
        if t:
            t.cancel()
        self._set(it, state="cancelled", reason="cancelled by operator")
        return dict(it)

    async def stop(self) -> None:
        for t in list(self._tasks.values()):
            t.cancel()
        self._tasks.clear()

    # ---- internals -----------------------------------------------------------------------------------------
    @staticmethod
    def _route(size: int, confirmed: bool, loss: float) -> dict:
        """The router of m17link_dv when it is importable, else a plain size rule. Labelled MODEL either way."""
        try:
            from m17link_dv.dataonly import router
            r = router.route(router.Kind.SMALL_DATA, size, confirm=confirmed, frame_loss=loss)
            return {"channel": r.channel.value, "wire": r.wire, "fragments": r.fragments,
                    "air_s": None if r.air_s is None else round(r.air_s, 2), "source": "m17link_dv.router (model)"}
        except Exception:  # noqa: BLE001
            frags = max(1, -(-size // 800))
            return {"channel": "m17_packet" if size <= 800 else "m17_data_only", "wire": "simulated",
                    "fragments": frags, "air_s": None, "source": "gateway size rule (model)"}

    def _set(self, it: dict, **kw) -> None:
        it.update(kw, updated_at=time.time())
        self._emit(it)

    def _emit(self, it: dict) -> None:
        self.bus.publish("dataonly.update", dict(it))

    async def _run(self, ref: str, outcome: str, step_s: float) -> None:
        it = self.items[ref]
        n = max(1, it["fragments"])
        try:
            await asyncio.sleep(step_s)
            self._set(it, state="sending", level="submitted_to_radio", attempts=1)
            for i in range(1, n + 1):
                await asyncio.sleep(step_s)
                self._set(it, done=i)
            if it["direction"] == "in":
                self._set(it, state="delivered", level=None)
                return
            self._set(it, level="transmitted")
            if not it["confirmed"] or outcome == "sent_unconfirmed":
                self._set(it, state="sent_unconfirmed", ack="none", reason="no acknowledgement requested or available")
                return
            self._set(it, state="waiting_ack")
            await asyncio.sleep(step_s)
            if outcome == "delivered":
                self._set(it, state="delivered", level="app_delivered", ack="received")
            else:
                self._set(it, state=outcome, ack="missing" if outcome != "rejected" else "rejected",
                          reason={"failed": "no acknowledgement after the retry limit", "rejected": "the peer rejected it",
                                  "expired": "expired before an acknowledgement"}[outcome])
        except asyncio.CancelledError:
            raise
        finally:
            self._tasks.pop(ref, None)
