# SPDX-License-Identifier: MIT
"""The single field handheld (config [field] station): the default destination of Telegram text and voice and of the web
composer, and radio traffic from other callsigns never treated as that handheld. MockTransport only; no real Telegram."""
from __future__ import annotations

import pytest
from test_telegram_service import ADMIN, USER, flush_all, pump
from vgw_fakes import text_rx_frame

from m17link_vgw.core.gateway import Gateway
from m17link_vgw.telegram.transport import MockTransport

CHAT = 7001
FIELD, OTHER = "4X1FLD", "4X9OTH"


def make(make_cfg, name, **field):
    api = MockTransport()
    cfg = make_cfg(name, telegram={"enabled": True, "mode": "mock", "allowed_users": [USER], "admin_users": [ADMIN],
                                   "routes": [{"chat_id": CHAT}]},       # a route with NO station of its own
                   field={"station": FIELD, **field})
    g = Gateway(cfg, telegram_transport=api)
    g.api = api
    return g


async def test_telegram_text_goes_to_the_field_handheld_without_choosing(make_cfg):
    g = make(make_cfg, "f1")
    g.api.user_says(USER, "בוקר טוב", chat_id=CHAT)
    await pump(g)
    m = g.messages.list()[0]
    assert (m["station_id"], m["text"], m["origin"]) == (FIELD, "בוקר טוב", "telegram")
    g.db.close()


async def test_a_route_station_still_wins_and_no_field_means_the_old_behaviour(make_cfg):
    api = MockTransport()
    g = Gateway(make_cfg("f2", telegram={"enabled": True, "mode": "mock", "allowed_users": [USER],
                                         "routes": [{"chat_id": CHAT, "station": "4X1ABC"}]}, field={"station": FIELD}),
                telegram_transport=api)
    api.user_says(USER, "x", chat_id=CHAT)
    await pump(g)
    assert g.messages.list()[0]["station_id"] == "4X1ABC"
    g.db.close()
    api = MockTransport()
    g = Gateway(make_cfg("f3", telegram={"enabled": True, "mode": "mock", "allowed_users": [USER], "routes": [{"chat_id": CHAT}]}),
                telegram_transport=api)
    api.user_says(USER, "x", chat_id=CHAT)
    await pump(g)
    await flush_all(g)
    assert g.messages.list() == [] and "/send CALL text" in api.to(CHAT, "sendMessage")[0]["text"]
    g.db.close()


async def test_other_stations_are_stored_but_not_forwarded_as_the_handheld(make_cfg):
    g = make(make_cfg, "f4")
    g.messages.inbound(text_rx_frame(OTHER, "מי שם?"))
    g.messages.inbound(text_rx_frame(FIELD, "אני כאן"))
    await flush_all(g)
    sent = [s["text"] for s in g.api.to(CHAT, "sendMessage")]
    assert len(sent) == 1 and FIELD in sent[0] and OTHER not in sent[0]
    assert {m["station_id"] for m in g.messages.list(direction="in")} == {FIELD, OTHER}      # still recorded, attributed to its own callsign
    assert g.telegram.counters["other_station_not_forwarded"] == 1
    g.db.close()


async def test_forward_others_is_an_explicit_opt_in(make_cfg):
    g = make(make_cfg, "f5", forward_others=True)
    g.messages.inbound(text_rx_frame(OTHER, "מי שם?"))
    await flush_all(g)
    assert len(g.api.to(CHAT, "sendMessage")) == 1
    g.db.close()


def test_the_field_station_is_validated_and_empty_by_default(make_cfg):
    assert make_cfg("f6").field.station == ""
    with pytest.raises(Exception):
        make_cfg("f7", field={"station": "bad call!"})
