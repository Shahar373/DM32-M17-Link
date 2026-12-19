"""Helpers shared by the PATH B / roles / acceptance tests. SIMULATION: the operator is a task that presses "allow Host TX" on the
simulated keypad. Nothing here transmits, nothing here talks to a network."""
from __future__ import annotations

import asyncio
import time

from .port import PathB
from .world import FW_CALL, GW_CALL, addr

CHAT, USER, ADMIN = 5001, 1001, 1000
TELEGRAM = {"enabled": True, "mode": "mock", "allowed_users": [USER], "admin_users": [ADMIN],
            "routes": [{"chat_id": CHAT, "station": FW_CALL}]}


# the SUPPORTED reliable DM32 configuration (Gateway PR #23 a915a5b, G-5): the operator turns reliable messaging on, allows it on a physical
# backend and names the handheld as acknowledging (one handheld is the mandatory topology; "probe" would send the first text once).
REL = {"reliable": {"enabled": True, "allow_physical": True, "ack_capable_stations": [FW_CALL]}}


async def until(pred, timeout=12.0, step=0.05):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if pred():
            return True
        await asyncio.sleep(step)
    return pred()


class Operator:
    """Presses "allow Host TX" on the vehicle radio's keypad while `present` is True."""

    def __init__(self, rig: PathB, present: bool = True):
        self.rig, self.present, self.confirms, self.prompts_seen = rig, present, 0, 0
        self.task = asyncio.create_task(self._run())

    async def _run(self):
        while True:
            await asyncio.sleep(0.1)
            if self.rig.port.confirm_pending():
                self.prompts_seen += 1
                if self.present:
                    self.rig.port.operator_confirm(True)
                    self.confirms += 1

    def stop(self):
        self.task.cancel()


async def bring_up(tmp, *, arm=True, operator=True, telegram=False, **kw):
    """PATH B: Gateway (real) + Dm32SerialBackend (real) + firmware KISS port (real, host build) + field handheld (firmware
    messenger, host build) + the vehicle radio's own messenger (firmware, host build)."""
    r = PathB(tmp, telegram=TELEGRAM if telegram else None, **kw)
    await r.start()
    ok = await until(lambda: r.be.state == "connected", 15)
    assert ok, "the Dm32 backend never connected to the firmware port"
    op = Operator(r, present=operator)
    if arm:
        r.gw.arm_tx("acceptance")
    return r, op


def field_send(r: PathB, text: str) -> int:
    r.field.set_now(r.vnow())
    return r.field.send_text(addr(GW_CALL), text)


def gw_state(r: PathB, mid):
    return r.gw.messages.get(mid)["state"]
