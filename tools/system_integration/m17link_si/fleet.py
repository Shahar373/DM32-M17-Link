# SPDX-License-Identifier: MIT
"""Several simulated DM32 stations (REAL firmware messenger each, host shim) around ONE real Gateway over the real modem path.
Adds to ReliableRig: N stations, node-to-node traffic, delayed acknowledgements, Gateway restart on the same data directory.
Doubles are the same as in world.py (D1 scripted radios, D2 simulator backend + spy, D4 channel, D6 virtual firmware clock,
D7 `glue_vd_ack` for the VD ack the SDR does not hand over yet). SIMULATION / SYNTHETIC. No RF, no Telegram."""
from __future__ import annotations

import asyncio
import time

from . import fw
from .world import GW_CALL, Air, addr

CALLS = ["4X5DEF", "4X6GHI", "4X7JKL", "4X8MNO"]


class Fleet:
    def __init__(self, tmp, calls=None, *, K=4.0, gw_window_s=0.35, fw_reliable=True, host_owner=False, air=None,
                 glue_vd_ack=False, retry_backoff_s=1.0, radio=None):
        from m17link_vgw.config import load
        self.calls = list(calls or CALLS)
        self.cfg = load(None, {"gateway": {"data_dir": str(tmp), "callsign": GW_CALL, "latitude": 31.9, "longitude": 35.0},
                               "messaging": {"reliable": {"enabled": True, "ack_capable_stations": self.calls, "send_acks": True},
                                             "retry_backoff_s": retry_backoff_s},
                               "simulation": {"time_scale": 100.0, "ack_probability": 1.0, "message_interval_s": 1e6,
                                              "position_interval_s": 1e6, "stations": [{"callsign": "4X9ZZZ"}]},
                               "radio": {"min_tx_gap_s": 0.1} | (radio or {}), "telegram": {"enabled": False},
                               "voice": {"engine": "dv", "codec_mode": 3200}})
        self.K, self.gw_window_s, self.glue_vd_ack = K, gw_window_s, glue_vd_ack
        self.air = air or Air()
        self.nodes = {c: fw.Node(addr(c), reliable=fw_reliable) for c in self.calls}
        self.host_owner = host_owner
        if host_owner:
            for n in self.nodes.values():
                n.set_host_owner(True)
        self.gw = None
        self.gw_tx: list = []
        self.gw_tx_total = 0
        self.fw_tx: list = []
        self.delay_gw_ack_s = 0.0        # GW -> node acks arrive late (model of a slow acknowledger)
        self.delay_node_ack_s = 0.0      # node -> GW acks arrive late
        self.t0 = time.monotonic()
        self._pump = None
        self._tasks: set = set()
        self.generation = 0

    def vnow(self) -> int:
        return 10_000 + int((time.monotonic() - self.t0) * 1000 * self.K)

    def _make_gw(self):
        from m17link_vgw.core.gateway import Gateway
        g = Gateway(self.cfg)
        g.backend.auto_traffic = False
        g.reliable.window_s = lambda tx: self.gw_window_s * max(1, tx)
        return g

    async def _attach(self):
        orig = self.gw.backend.transmit
        gen = self.generation

        async def spy(frame):
            res = await orig(frame)
            self.gw_tx.append(frame)
            self.gw_tx_total += 1
            self._spawn(self._gw_to_nodes(frame, gen))
            return res
        self.gw.backend.transmit = spy

    def _spawn(self, coro):
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def start(self):
        self.gw = self._make_gw()
        await self.gw.start()
        await self._attach()
        if self._pump is None:
            self._pump = asyncio.create_task(self._run())

    async def restart_gateway(self):
        """Gateway process restart on the same data directory (pending deliveries survive in the database, or they do not)."""
        await self.gw.stop()
        self.generation += 1
        self.gw = self._make_gw()
        await self.gw.start()
        await self._attach()

    async def stop(self):
        if self._pump:
            self._pump.cancel()
            try:
                await self._pump
            except asyncio.CancelledError:
                pass
        for t in list(self._tasks):
            t.cancel()
        await self.gw.stop()
        for n in self.nodes.values():
            n.close()

    # ---- Gateway -> air -> station(s) ----------------------------------------------------------------------------------
    async def _gw_to_nodes(self, f, gen):
        from m17link import vdata
        if f.kind not in ("text", "ack") or f.vd_id is None:
            return
        kind = "ack" if f.kind == "ack" else "data"
        if self.air.drop_next[:1] == [kind]:
            self.air.drop_next.pop(0)
            self.air.lost += 1
            return
        r = self.air.frame(f)
        if r is None:
            raise RuntimeError("Gateway tree without the R-TX-1 adapter")
        _frames, bodies = r
        if f.kind == "ack" and self.delay_gw_ack_s:
            await asyncio.sleep(self.delay_gw_ack_s)
        node = self.nodes.get(f.dst)
        for body in bodies:
            if node is not None and body[:1] == b"\x00":
                node.set_now(self.vnow())
                node.rx_packet(addr(GW_CALL), addr(f.dst), body[1:])

    # ---- stations -> air -> Gateway / other stations ---------------------------------------------------------------------
    async def _run(self):
        from m17link import vdata
        from m17link_vgw.radio.base import RxFrame
        while True:
            await asyncio.sleep(0.02)
            for call, n in self.nodes.items():
                n.set_now(self.vnow())
                n.poll()
                while (p := n.pop_tx()) is not None:
                    dst, typ, data, tok = p
                    n.tx_result(tok, True)
                    self.fw_tx.append((call, dst, typ, data))
                    dst_call = "@ALL" if dst == 0xFFFFFFFFFFFF else self._call(dst)
                    is_ack = typ == 0 and len(data) > 2 and data[1] == vdata.ACK
                    frames, bodies = self.air.packet(call, dst_call, bytes([typ]) + data, "ack" if is_ack else "data")
                    if dst_call in self.nodes and dst_call != call:            # station to station
                        for body in bodies:
                            if body[:1] == b"\x00":
                                self.nodes[dst_call].set_now(self.vnow())
                                self.nodes[dst_call].rx_packet(addr(call), addr(dst_call), body[1:])
                        continue
                    if is_ack and self.delay_node_ack_s:
                        self._spawn(self._late(self.delay_node_ack_s, call, dst_call, frames, bodies))
                        continue
                    await self._to_gateway(call, dst_call, frames, bodies)

    async def _late(self, d, call, dst_call, frames, bodies):
        await asyncio.sleep(d)
        await self._to_gateway(call, dst_call, frames, bodies)

    async def _to_gateway(self, call, dst_call, frames, bodies):
        from m17link import vdata
        from m17link_vgw.radio.base import RxFrame
        for fr in frames:
            await self.gw._dispatch(fr)
        if self.glue_vd_ack:
            for body in bodies:
                if body[:1] == b"\x00" and len(body) > 2 and body[2] == vdata.ACK:
                    a_id, res = vdata.decode(body[1:]).as_ack()
                    await self.gw._dispatch(RxFrame("ack", call, dst_call, ack_for=a_id, ack_result=res, vd_id=a_id, simulated=True))

    def _call(self, a: int) -> str:
        for c in self.calls:
            if addr(c) == a:
                return c
        return GW_CALL if a == addr(GW_CALL) else "@ALL"
