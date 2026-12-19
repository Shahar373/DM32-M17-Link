# SPDX-License-Identifier: MIT
"""A SIMULATED DM32 for the Gateway's ``sim --dm32`` mode: the real Dm32SerialBackend (line discipline, session tracker, TX gate
rules, exclusive-lock code paths excluded) over the Phase 10 virtual radio (``m17link_gateway.simworld``, firmware-faithful
KISS peer). Used to exercise the whole DM32 management interface without hardware. The backend says ``simulated`` everywhere
(capability bit 15, ``device_simulated``); it exists only when explicitly built here and is never created from a configuration
file, so a production Gateway cannot show it online."""
from __future__ import annotations

import asyncio

from . import Dm32SerialBackend


class Dm32SimBackend(Dm32SerialBackend):
    def __init__(self, cfg, *, callsign: str | None = None, stations=("4X1ABC", "4X5DEF"), operator_auto: bool = True,
                 report_channel: bool = True, seed: int = 7, firmware: dict | None = None):
        """``firmware``: kwargs of ``simfixture.install`` (SIMULATION of PR #45's bits and the role echo); None = the plain Phase 10 radio."""
        from m17link.peer_sim import PeerTransport
        from m17link_gateway.simworld import SimWorld
        self.world = SimWorld(callsign or cfg.gateway.callsign, list(stations), seed=seed, gateway_operator_auto=operator_auto,
                              gateway_radio={"report_channel": report_channel})
        if firmware is not None:
            from .simfixture import install
            install(self.world.gateway_radio, **firmware)
        super().__init__(cfg, transport_factory=lambda: PeerTransport(self.world.gateway_radio),
                         describe="simulation:peer_sim", device_simulated=True)
        self._tick_task: asyncio.Task | None = None

    async def start(self) -> None:
        async def ticker():
            while True:
                self.world.tick()
                await asyncio.sleep(0.02)
        self._tick_task = asyncio.get_running_loop().create_task(ticker())
        await super().start()

    async def stop(self) -> None:
        if self._tick_task:
            self._tick_task.cancel()
        await super().stop()
        self.world.close()
