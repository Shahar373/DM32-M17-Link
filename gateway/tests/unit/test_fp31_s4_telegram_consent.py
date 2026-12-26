# SPDX-License-Identifier: MIT
"""HOST (mock Telegram). Consent taken back also stops what already waits to be sent (S8-21)."""
from __future__ import annotations

from test_telegram_service import CHAT2, flush_all, outbox, pump, replies, tg_cfg
from vgw_fakes import location_rx_frame

from m17link_vgw.core.gateway import Gateway
from m17link_vgw.telegram.transport import MockTransport


async def queued(make_cfg, name):
    """A position, its text, the station list and a forwarded text of one station, all waiting (the line is down)."""
    api = MockTransport()
    g = Gateway(make_cfg(name, telegram=tg_cfg(), location={"sharing_enabled": True}), telegram_transport=api)
    g.location.ingest(location_rx_frame("4X5DEF", 31.95, 35.05))
    api.user_says(1001, "/location 4x5def", chat_id=CHAT2)
    api.user_says(1001, "/stations", chat_id=CHAT2)
    await pump(g)
    g.telegram.forward_message({"origin": "radio", "station_id": "4X5DEF", "simulated": False, "text": "secret words",
                                "id": "m1", "evidence": {}})
    assert any(r["kind"] == "location" for r in outbox(g))
    assert any("secret words" in r["body"] for r in outbox(g))
    return g, api


def said(api):
    return [s.get("text", "") for s in api.sent], [s for s in api.sent if s["method"] == "sendLocation"]


async def test_both_switches_off_nothing_of_the_station_goes(make_cfg):
    g, api = await queued(make_cfg, "both")
    g.stations.update("4X5DEF", {"allow_location": False, "allow_telegram": False})
    await flush_all(g)
    texts, positions = said(api)
    assert positions == [] and not any("secret words" in t or "4X5DEF" in t for t in texts), api.sent
    assert all(r["state"] in ("SENT", "EXPIRED") for r in outbox(g))
    g.db.close()


async def test_each_switch_stops_its_own(make_cfg):
    g, api = await queued(make_cfg, "location")
    g.stations.update("4X5DEF", {"allow_location": False})
    await flush_all(g)
    texts, positions = said(api)
    assert positions == [] and any("secret words" in t for t in texts) and not any("km" in t for t in texts)
    g.db.close()
    g, api = await queued(make_cfg, "telegram")
    g.stations.update("4X5DEF", {"allow_telegram": False})
    await flush_all(g)
    texts, positions = said(api)
    assert len(positions) == 1 and not any("secret words" in t for t in texts)
    g.db.close()


async def test_the_note_goes_with_its_entry(make_cfg):
    g, api = await queued(make_cfg, "purge")
    assert g.db.scalar("SELECT COUNT(*) FROM kv WHERE key LIKE 'tgabout:%'") >= 4
    await flush_all(g)
    g.db.execute("UPDATE tg_outbox SET updated_at=0")
    g.retention()
    assert g.db.scalar("SELECT COUNT(*) FROM kv WHERE key LIKE 'tgabout:%'") == 0
    g.db.close()


async def test_with_consent_it_all_goes(make_cfg):
    g, api = await queued(make_cfg, "kept")
    await flush_all(g)
    texts, positions = said(api)
    assert len(positions) == 1 and any("secret words" in t for t in texts) and len(replies(g, CHAT2)) >= 2
    g.db.close()
