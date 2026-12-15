# SPDX-License-Identifier: MIT
"""Runs a :class:`Simulator` against the engine inside the server's event loop."""
from __future__ import annotations

import asyncio
import time

from .. import timeutil
from .simulator import SCENARIOS, Simulator


class SimulationRunner:
    TICK_S = 0.25

    def __init__(self, engine):
        self.engine = engine
        self.sim: Simulator | None = None
        self.state = "stopped"  # stopped | running | paused
        self._task: asyncio.Task | None = None
        self.params = {"scenario": "demo", "seed": 1, "stations": None, "interval_s": None, "speed": 1.0}
        self.tick_ms_last = 0.0
        self.tick_ms_max = 0.0

    def status(self) -> dict:
        return {"state": self.state, "params": self.params, "scenarios": [s.info() for s in SCENARIOS.values()],
                "simulation": None if self.sim is None else self.sim.info(),
                "tick_ms_last": round(self.tick_ms_last, 2), "tick_ms_max": round(self.tick_ms_max, 2)}

    def _build(self) -> None:
        p = self.params
        self.sim = Simulator(p["scenario"], seed=int(p["seed"]), station_count=p["stations"],
                             interval_s=p["interval_s"], speed=float(p["speed"]))

    async def control(self, action: str, **params) -> dict:
        changed = {k: v for k, v in params.items() if k in self.params and v is not None}
        if "scenario" in changed and changed["scenario"] not in SCENARIOS:
            raise ValueError("unknown scenario")
        if action == "start":
            self.params.update(changed)
            if "scenario" in changed and "stations" not in changed:
                self.params["stations"] = None
            if "scenario" in changed and "interval_s" not in changed:
                self.params["interval_s"] = None
            self._build()
            self.state = "running"
            self._ensure_task()
        elif action == "pause":
            if self.state == "running":
                self.state = "paused"
        elif action == "resume":
            if self.sim is None:
                self._build()
            if self.sim is not None:
                self.sim.last_wall = timeutil.now()  # no jump after a pause
            self.state = "running"
            self._ensure_task()
        elif action == "speed":
            if "speed" in changed:
                self.params["speed"] = max(0.1, min(float(changed["speed"]), 100.0))
                if self.sim:
                    self.sim.speed = self.params["speed"]
        elif action in ("reset", "stop"):
            self.state = "stopped"
            self.sim = None
            await asyncio.to_thread(self.engine.clear_simulation)
            if action == "reset":
                self.params.update(changed)
                self._build()
                self.state = "running"
                self._ensure_task()
        else:
            raise ValueError("unknown action")
        return self.status()

    def _ensure_task(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._loop())

    async def _loop(self) -> None:
        while self.state != "stopped":
            await asyncio.sleep(self.TICK_S)
            if self.state != "running" or self.sim is None:
                continue
            t0 = time.perf_counter()
            events = self.sim.step(timeutil.now())
            if events:
                await asyncio.to_thread(self.engine.ingest_many, events, "simulator")
            self.tick_ms_last = (time.perf_counter() - t0) * 1000
            self.tick_ms_max = max(self.tick_ms_max, self.tick_ms_last)

    async def shutdown(self) -> None:
        self.state = "stopped"
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
