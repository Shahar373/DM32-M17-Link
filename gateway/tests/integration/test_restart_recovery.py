# SPDX-License-Identifier: MIT
"""Restart recovery with a physical (fake) radio and tx_enabled = true: a rebooted gateway never transmits on its own.

Scenario: gateway 1 queues messages while not armed and stops; one message is left TRANSMITTING in the database (as
after a crash mid-transmission). Gateway 2 on the same data directory: TX starts disarmed (arming is not persisted),
queued messages are held, the in-flight one is DELIVERY_UNKNOWN; even after an administrator arms TX nothing goes out
until the held messages are released, and the DELIVERY_UNKNOWN message is never transmitted automatically.
Also: an unclean stop is reported (previous_clean_stop and an "unclean_stop" alert; none after a clean stop), and a
Telegram outbox entry left SENDING becomes UNCERTAIN and is not re-sent.
"""
from __future__ import annotations

import asyncio

from vgw_fakes import FakeRadio, wait_for

from m17link_vgw.core.gateway import Gateway
from m17link_vgw.storage import Database
from m17link_vgw.telegram.transport import MockTransport


async def _crash(gw: Gateway) -> None:
    """Stop the tasks without what stop() records (clean_stop), like a power cut."""
    for t in gw._tasks:
        t.cancel()
    if gw.telegram:
        await gw.telegram.stop()
        await gw.live.stop()
    for svc in (gw.messages, gw.voice, gw.network, gw.scheduler):
        await svc.stop()
    await gw.backend.stop()
    gw.db.close()


async def test_restart_holds_everything(make_cfg):
    cfg = make_cfg("restart", radio={"tx_enabled": True})
    be1 = FakeRadio(physical=True)
    gw1 = Gateway(cfg, backend=be1)
    await gw1.start()
    a = gw1.messages.create("4X1ABC", "queued before the reboot", origin="web")
    b = gw1.messages.create("4X5DEF", "second one", origin="web")
    c = gw1.messages.create("4X5DEF", "this one was on air", origin="web")
    await wait_for(lambda: gw1.messages.get(a["id"])["error"] == "waiting: not_armed", what="waiting: not_armed")
    assert be1.transmissions == []
    await gw1.stop()

    db = Database(cfg.gateway.data_dir + "/gateway.sqlite3")
    db.execute("UPDATE messages SET state='TRANSMITTING', attempts=1 WHERE id=?", (c["id"],))
    db.close()

    be2 = FakeRadio(physical=True)
    gw2 = Gateway(cfg, backend=be2)
    await gw2.start()
    try:
        assert gw2.gate.armed is False                                 # arming never survives a restart
        assert gw2.recovery["messages"] == {"delivery_unknown": 1, "held": 2}
        assert gw2.recovery["previous_clean_stop"] is True
        codes = {x["code"] for x in gw2.alerts()}
        assert {"held", "delivery_unknown"} <= codes
        assert "unclean_stop" not in codes
        assert gw2.messages.get(a["id"])["held"] is True and gw2.messages.get(b["id"])["held"] is True
        assert gw2.messages.get(c["id"])["state"] == "DELIVERY_UNKNOWN"
        assert gw2.arm_tx("admin").allowed
        await asyncio.sleep(1.5)                                         # the pump runs at least once
        assert be2.transmissions == []                                   # armed, but held
        assert gw2.messages.release(by="admin") == 2
        await wait_for(lambda: all(gw2.messages.get(x["id"])["state"] == "TRANSMITTED" for x in (a, b)),
                       what="released messages transmitted")
        await asyncio.sleep(0.5)
        assert sorted(be2.refs) == sorted([a["id"], b["id"]])           # c never
        assert gw2.messages.get(c["id"])["state"] == "DELIVERY_UNKNOWN"
    finally:
        await gw2.stop()


async def test_unclean_stop_and_telegram_sending(make_cfg):
    cfg = make_cfg("crash", telegram={"enabled": True, "mode": "mock", "routes": [{"chat_id": 5001}]})
    gw1 = Gateway(cfg, backend=FakeRadio(), telegram_transport=MockTransport())
    await gw1.start()
    oid = gw1.telegram.enqueue(5001, "text", "in flight")
    gw1.db.execute("UPDATE tg_outbox SET state='SENDING' WHERE id=?", (oid,))
    await _crash(gw1)
    api = MockTransport()
    gw2 = Gateway(cfg, backend=FakeRadio(), telegram_transport=api)
    await gw2.start()
    try:
        assert gw2.recovery["previous_clean_stop"] is False
        al = [x for x in gw2.alerts() if x["code"] == "unclean_stop"]
        assert len(al) == 1 and al[0]["level"] == "warning"
        assert gw2.recovery["telegram_uncertain"] == 1
        assert gw2.db.one("SELECT state FROM tg_outbox WHERE id=?", (oid,))["state"] == "UNCERTAIN"
        await asyncio.sleep(1.2)
        assert all(s.get("text") != "in flight" for s in api.sent)
    finally:
        await gw2.stop()


async def test_started_twice_without_stop_alerts_unclean(make_cfg):
    cfg = make_cfg("twice")
    gw1 = Gateway(cfg, backend=FakeRadio())
    await gw1.start()
    assert "unclean_stop" not in {x["code"] for x in gw1.alerts()}     # a fresh data directory counts as clean
    gw2 = Gateway(cfg, backend=FakeRadio())                           # a second start; the first never stopped
    await gw2.start()
    try:
        assert gw2.recovery["previous_clean_stop"] is False
        assert "unclean_stop" in {x["code"] for x in gw2.alerts()}
    finally:
        await gw2.stop()
        await _crash(gw1)
