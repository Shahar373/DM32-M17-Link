# SPDX-License-Identifier: MIT
"""HOST (mock Telegram). Four small points of S8-24."""
from __future__ import annotations

import time

from fastapi.testclient import TestClient
from test_telegram_service import CHAT, flush_all, outbox, tg_cfg
from vgw_fakes import location_rx_frame, text_rx_frame

from m17link_vgw.api import create_app
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.telegram.transport import MockTransport, TelegramError


def make(make_cfg, name, **k):
    api = MockTransport()
    return Gateway(make_cfg(name, telegram=tg_cfg(), **k), telegram_transport=api), api


async def test_a_stop_refused_with_429_is_not_a_stop(make_cfg):
    g, api = make(make_cfg, "stop", location={"sharing_enabled": True})
    g.location.ingest(location_rx_frame("4X1ABC", 31.95, 35.05))
    await g.live.reconcile()
    assert [e["state"] for e in g.live.entries()] == ["live"]
    api.fail_next(1, kind="429")
    await g.live._stop(g.live.entries()[0], "sharing disabled")
    assert [e["state"] for e in g.live.entries()] == ["live"]              # Telegram still shows it
    await g.live._stop(g.live.entries()[0], "sharing disabled")
    assert [e["state"] for e in g.live.entries()] == ["stopped"]
    g.db.close()


def test_retry_of_an_expired_entry_says_no(make_cfg):
    g, api = make(make_cfg, "retry", security={"auth_required": False})
    oid = g.telegram.enqueue(CHAT, "text", "old")
    g.db.execute("UPDATE tg_outbox SET state='UNCERTAIN', expires_at=?", (time.time() - 1,))
    assert g.telegram.requeue(oid) is False and outbox(g)[0]["state"] == "UNCERTAIN"
    with TestClient(create_app(g)) as c:
        r = c.post(f"/api/v1/telegram/outbox/{oid}/retry")
        assert r.status_code == 409 and r.json()["error"] == "expired", r.text


def test_uncertain_entries_are_purged_like_the_others(make_cfg):
    g, api = make(make_cfg, "purge")
    for state in ("UNCERTAIN", "SENT", "QUEUED"):
        g.telegram.enqueue(CHAT, "text", state)
        g.db.execute("UPDATE tg_outbox SET state=?, updated_at=? WHERE body=?", (state, time.time() - 30 * 86400, state))
    g.retention()
    assert [r["state"] for r in outbox(g)] == ["QUEUED"]
    g.db.close()


async def test_an_error_in_a_forwarding_hook_leaves_a_trace(make_cfg):
    g, api = make(make_cfg, "hook")
    said = []
    g.bus.listen(lambda ev: said.append(ev.data) if ev.type == "log" else None)

    def broken(m):
        raise RuntimeError("secret words of the message")

    g.messages.inbound_hooks.insert(0, broken)
    g.messages.inbound(text_rx_frame("4X1ABC", "x"))
    assert any(d.get("level") == "error" and "RuntimeError" in d.get("message", "") for d in said), said
    assert not any("secret words" in d.get("message", "") for d in said)
    await flush_all(g)
    assert api.sent                                      # the other hooks still ran
    g.db.close()
