# SPDX-License-Identifier: MIT
"""A busy channel is not an on-air attempt (round 9, K32 follow-up). SIMULATION."""
from __future__ import annotations

import json
import time

import pytest
from test_reliable_air import PEER, AirBackend, cfg_for, msg, post, texts, until
from vgw_fakes import wait_for

from m17link_vgw.core.gateway import Gateway


@pytest.fixture(params=[True, False], ids=["reliable", "plain"])
async def gwb(make_cfg, request):
    cfg = cfg_for(make_cfg, "busy", voice={"engine": "builtin"}, reliable={"enabled": request.param})
    be = AirBackend(cfg)
    be.auto_traffic = False
    gw = Gateway(cfg, backend=be)
    gw.reliable.window_s = lambda tx: 0.4 * max(1, tx)
    await gw.start()
    gw.reliable.caps.set(PEER, "yes", "operator")
    try:
        yield gw, be
    finally:
        await gw.stop()
        for t in be._tasks:
            t.cancel()


async def test_busy_channel_uses_no_attempt_and_no_transmission(gwb):
    gw, be = gwb
    reliable = gw.reliable.enabled
    be.channel_fault = "busy"
    mid = post(gw)
    await wait_for(lambda: (msg(gw, mid)["evidence"] or {}).get("deferrals", 0) >= 3, timeout=30, what="3 deferrals")
    m = msg(gw, mid)
    assert m["attempts"] == 0 and m["state"] == "QUEUED" and not texts(be)                 # nothing keyed, nothing consumed
    assert (m["evidence"].get("reliable") or {}).get("tx", 0) == 0
    be.channel_fault = ""
    gw.messages.kick()
    await wait_for(lambda: msg(gw, mid)["state"] in ("TRANSMITTED", "ACKNOWLEDGED"), timeout=30, what="sent once clear")
    m = msg(gw, mid)
    assert m["attempts"] == 1 and len(texts(be)) == 1                                       # the first real attempt
    if reliable:
        await until(gw, mid, "ACKNOWLEDGED")


async def test_a_message_that_was_never_sent_expires_instead_of_failing(gwb):
    gw, be = gwb
    be.channel_fault = "busy"
    mid = post(gw)
    await wait_for(lambda: (msg(gw, mid)["evidence"] or {}).get("deferrals", 0) >= 1, timeout=30, what="a deferral")
    gw.db.update("messages", "id", mid, {"expires_at": time.time() - 1})
    await wait_for(lambda: msg(gw, mid)["state"] == "EXPIRED", timeout=15, what="EXPIRED")
    m = msg(gw, mid)
    assert m["attempts"] == 0 and "never transmitted" in json.dumps(gw.messages.history(mid))
