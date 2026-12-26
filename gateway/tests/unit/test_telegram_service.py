# SPDX-License-Identifier: MIT
"""Telegram service (m17link_vgw.telegram.service) against the in-memory MockTransport; never the real Bot API.

Driven step by step: updates are fetched from the mock and handed to ``handle_update``; the outbox is flushed by the
test (the polling and outbox tasks are not running), so every assertion is deterministic.

Covers: unauthorized users refused once and counted; text from an allowed user is queued for the chat's route
station with origin telegram; /send CALL text; a reply to a forwarded radio message goes to that station; voice notes
(and the 30 s limit); radio -> Telegram forwarding with loop prevention, the station's allow_telegram switch and the
route's station filter; the outbox (network error -> retry later -> SENT; maybe_sent -> UNCERTAIN, never re-sent;
recover(): SENDING -> UNCERTAIN; send_attempts bound; 4xx -> FAILED); per-user rate limit; replayed update ids;
commands (/status /stations /battery /help /location /map) and /arm only for admins; no token in health/config and
redact() of bot tokens, bearer tokens and secret-named keys.
"""
from __future__ import annotations

import json
import os
import time

import pytest
from vgw_fakes import FakeRadio, location_rx_frame, text_rx_frame

from m17link_vgw.audio import Converter, speech_like_pcm
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.security import redact
from m17link_vgw.telegram.service import TelegramService
from m17link_vgw.telegram.transport import BotApiTransport, MockTransport

ADMIN, USER, STRANGER = 1000, 1001, 999
CHAT = 5001            # route: default station 4X1ABC
CHAT2 = 5002           # route: only 4X5DEF's traffic, no default station
FAKE_BOT_TOKEN = "123456789:AAHfakeFAKEfakeFAKEfakeFAKEfake_tok-en1"


def tg_cfg(**extra):
    t = {"enabled": True, "mode": "mock", "allowed_users": [USER], "admin_users": [ADMIN],
         "routes": [{"chat_id": CHAT, "station": "4X1ABC"}, {"chat_id": CHAT2, "stations": ["4X5DEF"]}]}
    t.update(extra)
    return t


@pytest.fixture
def gw(make_cfg):
    api = MockTransport()
    g = Gateway(make_cfg(telegram=tg_cfg()), telegram_transport=api)
    g.api = api
    yield g
    g.db.close()


async def pump(g) -> int:
    """One polling round, as TelegramService._poll does it."""
    tg = g.telegram
    ups = await tg.api.get_updates(tg.offset, 0)
    for u in ups:
        await tg.handle_update(u)
        tg.offset = max(tg.offset, int(u["update_id"]) + 1)
    return len(ups)


async def flush_all(g) -> None:
    for _ in range(5):
        if not await g.telegram.flush():
            break


def replies(g, chat: int) -> list[str]:
    # Hebrew replies isolate callsigns and commands (U+2066/2069); the assertions read the words
    return [s["text"].replace("\u2066", "").replace("\u2069", "") for s in g.telegram.api.to(chat, "sendMessage")]


def outbox(g, state: str | None = None) -> list[dict]:
    sql = "SELECT * FROM tg_outbox" + (" WHERE state=?" if state else "") + " ORDER BY created_at"
    return g.db.all(sql, (state,) if state else ())


# ---- inbound ----------------------------------------------------------------------------------------------------------
async def test_unauthorized_user_refused_once_and_counted(gw):
    for t in ("hello", "/status", "/arm"):
        gw.api.user_says(STRANGER, t)
    await pump(gw)
    await flush_all(gw)
    assert gw.telegram.counters["unauthorized"] == 3
    assert replies(gw, STRANGER) == ["אין הרשאה."]
    assert gw.db.scalar("SELECT COUNT(*) FROM messages") == 0
    assert gw.telegram.counters["cmd/status"] == 0


async def test_text_from_allowed_user_queued_for_route_station(gw):
    gw.api.user_says(USER, "שלום מהטלגרם", chat_id=CHAT, name="Dana")
    await pump(gw)
    ms = gw.messages.list()
    assert len(ms) == 1
    m = ms[0]
    assert (m["station_id"], m["text"], m["origin"], m["state"]) == ("4X1ABC", "שלום מהטלגרם", "telegram", "QUEUED")
    assert m["author"] == "tg:Dana" and m["tg_chat_id"] == CHAT and m["tg_message_id"]
    await flush_all(gw)
    assert any("בתור ל-4X1ABC" in r for r in replies(gw, CHAT))
    assert gw.api.to(CHAT, "sendMessage")[-1]["reply_to"] == m["tg_message_id"]


async def test_text_without_default_station_asks_for_send(gw):
    gw.api.user_says(USER, "hello", chat_id=CHAT2)
    await pump(gw)
    await flush_all(gw)
    assert gw.db.scalar("SELECT COUNT(*) FROM messages") == 0
    assert "/send CALL text" in replies(gw, CHAT2)[0]


async def test_send_command(gw):
    gw.api.user_says(USER, "/send 4x5def נפגשים ב-10", chat_id=CHAT2)
    gw.api.user_says(USER, "/send", chat_id=CHAT2)
    gw.api.user_says(USER, "/send bad!call hi", chat_id=CHAT2)
    await pump(gw)
    await flush_all(gw)
    ms = gw.messages.list()
    assert [(m["station_id"], m["text"]) for m in ms] == [("4X5DEF", "נפגשים ב-10")]
    r = replies(gw, CHAT2)
    assert any("שימוש: /send" in x for x in r)
    assert any(x.startswith("ההודעה לא נכנסה לתור:") for x in r)


async def test_reply_to_forwarded_radio_message_routes_to_that_station(gw):
    gw.messages.inbound(text_rx_frame("4X5DEF", "אני בנקודה 3"))     # radio -> forwarded to CHAT (all stations)
    await flush_all(gw)
    fwd = gw.api.to(CHAT, "sendMessage")
    assert len(fwd) == 1 and "4X5DEF" in fwd[0]["text"] and "אני בנקודה 3" in fwd[0]["text"]
    gw.api.user_says(USER, "קיבלתי", chat_id=CHAT, reply_to=fwd[0]["message_id"])
    await pump(gw)
    m = gw.messages.list(direction="out")[0]
    assert m["station_id"] == "4X5DEF"                                 # not the route default 4X1ABC
    assert m["text"] == "קיבלתי"


async def test_voice_note_queued(gw):
    ogg = Converter().to_ogg_opus(speech_like_pcm(2.0))
    gw.api.user_voice(USER, ogg, 2, chat_id=CHAT, name="Dana")
    await pump(gw)
    vs = gw.voice.list()
    assert len(vs) == 1
    v = vs[0]
    assert (v["station_id"], v["origin"], v["state"], v["author"]) == ("4X1ABC", "telegram", "QUEUED", "tg:Dana")
    assert v["duration_s"] == pytest.approx(2.0, abs=0.1)
    await flush_all(gw)
    assert any("ההקלטה בתור ל-4X1ABC" in r for r in replies(gw, CHAT))
    # the same update again (replayed after a restart) does not queue a second voice message
    gw.api.replay({"update_id": 1, "message": {"message_id": 1, "voice": {"file_id": list(gw.api.files)[0],
                                                                           "duration": 2},
                                                "from": {"id": USER}, "chat": {"id": CHAT}}})
    await gw.telegram.handle_update(gw.api._updates[-1])
    assert len(gw.voice.list()) == 1


async def test_voice_note_over_limit_refused(gw):
    ogg = Converter().to_ogg_opus(speech_like_pcm(1.0))
    gw.api.user_voice(USER, ogg, 31, chat_id=CHAT)                     # Telegram says 31 s
    long_ogg = Converter().to_ogg_opus(speech_like_pcm(31.0))
    gw.api.user_voice(USER, long_ogg, 5, chat_id=CHAT)                 # metadata lies: the decode still refuses
    await pump(gw)
    await flush_all(gw)
    assert gw.voice.list() == []
    r = replies(gw, CHAT)
    assert any("ארוכה מ-30 שניות" in x for x in r)
    assert any(x.startswith("ההקלטה לא נכנסה לתור") for x in r)


async def test_voice_in_chat_without_station(gw):
    gw.api.user_voice(USER, b"OggS....", 2, chat_id=CHAT2)
    await pump(gw)
    assert gw.voice.list() == []


# ---- outbound -----------------------------------------------------------------------------------------------------------
async def test_radio_message_forwarded_telegram_origin_never_back(gw):
    gw.messages.inbound(text_rx_frame("4X5DEF", "from the radio"))
    gw.messages.inbound(text_rx_frame("4X1ABC", "from another radio"))
    await flush_all(gw)
    assert len(gw.api.to(CHAT, "sendMessage")) == 2                     # route without filter: all stations
    assert [("4X5DEF" in s["text"]) for s in gw.api.to(CHAT2, "sendMessage")] == [True]   # filtered route
    n_before = len(gw.api.sent)
    m = gw.messages.create("4X1ABC", "from telegram", origin="telegram")
    gw.telegram.forward_message(m)                                     # even if called directly
    w = gw.messages.create("4X1ABC", "from the web", origin="web")
    gw.telegram.forward_message(w)
    await flush_all(gw)
    assert len(gw.api.sent) == n_before
    assert all("from telegram" not in s.get("text", "") for s in gw.api.sent)


async def test_station_with_allow_telegram_false_not_forwarded(gw):
    gw.stations.ensure("4X5DEF")
    gw.stations.update("4X5DEF", {"allow_telegram": False})
    gw.messages.inbound(text_rx_frame("4X5DEF", "private"))
    await flush_all(gw)
    assert gw.api.sent == []
    assert outbox(gw) == []


async def test_display_name_and_sim_label_in_forward(gw):
    gw.stations.ensure("4X5DEF")
    gw.stations.update("4X5DEF", {"display_name": "דנה"})
    gw.messages.inbound(text_rx_frame("4X5DEF", "hi", simulated=True))
    await flush_all(gw)
    t = gw.api.to(CHAT, "sendMessage")[0]["text"]
    assert "דנה (4X5DEF) [SIM]" in t


async def test_outbox_network_error_retried_later_then_sent(gw):
    gw.api.fail_next(1, kind="network")
    oid = gw.telegram.enqueue(CHAT, "text", "status update")
    assert await gw.telegram.flush() == 0
    r = gw.db.one("SELECT * FROM tg_outbox WHERE id=?", (oid,))
    assert r["state"] == "QUEUED" and r["attempts"] == 1 and r["next_attempt_at"] > time.time()
    assert gw.telegram.state == "offline"
    assert await gw.telegram.flush() == 0                              # back-off: not yet
    assert gw.api.sent == []
    gw.db.execute("UPDATE tg_outbox SET next_attempt_at=? WHERE id=?", (time.time() - 1, oid))   # time passes
    assert await gw.telegram.flush() == 1
    r = gw.db.one("SELECT * FROM tg_outbox WHERE id=?", (oid,))
    assert r["state"] == "SENT" and r["tg_message_id"] == gw.api.sent[0]["message_id"]
    assert gw.telegram.state == "online"
    assert [s["text"] for s in gw.api.sent] == ["status update"]       # exactly once


async def test_outbox_keeps_order_during_outage(gw):
    gw.api.online = False
    for i in range(3):
        gw.telegram.enqueue(CHAT, "text", f"m{i}")
    assert await gw.telegram.flush() == 0
    assert [r["attempts"] for r in outbox(gw)] == [1, 0, 0]            # stops at the first failure
    gw.api.online = True
    gw.db.execute("UPDATE tg_outbox SET next_attempt_at=NULL")
    await flush_all(gw)
    assert replies(gw, CHAT) == ["m0", "m1", "m2"]


async def test_outbox_send_attempts_bound(make_cfg):
    api = MockTransport()
    g = Gateway(make_cfg("bound", telegram=tg_cfg(send_attempts=2)), telegram_transport=api)
    api.fail_next(4, kind="429")       # an error Telegram answers; a line that is down is not bounded by this (S8-20)
    oid = g.telegram.enqueue(CHAT, "text", "x")
    for _ in range(4):
        await g.telegram.flush()
        g.db.execute("UPDATE tg_outbox SET next_attempt_at=NULL")
    r = g.db.one("SELECT * FROM tg_outbox WHERE id=?", (oid,))
    assert r["state"] == "FAILED" and r["attempts"] == 2
    assert api.calls == 2
    g.db.close()


async def test_outbox_bad_request_fails_without_retry(gw):
    gw.api.fail_next(1, kind="400")
    oid = gw.telegram.enqueue(CHAT, "text", "x")
    assert await gw.telegram.flush() == 1
    assert gw.db.one("SELECT state FROM tg_outbox WHERE id=?", (oid,))["state"] == "FAILED"


async def test_outbox_maybe_sent_is_uncertain_and_never_resent(gw):
    gw.api.fail_next(1, kind="maybe_sent")
    oid = gw.telegram.enqueue(CHAT, "text", "did it arrive?")
    assert await gw.telegram.flush() == 0
    r = gw.db.one("SELECT * FROM tg_outbox WHERE id=?", (oid,))
    assert r["state"] == "UNCERTAIN"
    calls = gw.api.calls
    for _ in range(3):
        await gw.telegram.flush()
    assert gw.api.calls == calls and gw.api.sent == []                 # never re-sent automatically
    assert any(a["code"] == "telegram_uncertain" for a in gw.alerts())
    assert gw.telegram.requeue(oid) is True                            # an operator can
    await gw.telegram.flush()
    assert [s["text"] for s in gw.api.sent] == ["did it arrive?"]


async def test_recover_sending_becomes_uncertain(gw):
    oid = gw.telegram.enqueue(CHAT, "text", "in flight")
    gw.db.execute("UPDATE tg_outbox SET state='SENDING' WHERE id=?", (oid,))
    assert gw.telegram.recover() == 1
    assert gw.db.one("SELECT state FROM tg_outbox WHERE id=?", (oid,))["state"] == "UNCERTAIN"
    await gw.telegram.flush()
    assert gw.api.sent == []


async def test_outbox_expired_entries(gw):
    oid = gw.telegram.enqueue(CHAT, "text", "stale")
    gw.db.execute("UPDATE tg_outbox SET expires_at=1 WHERE id=?", (oid,))
    await gw.telegram.flush()
    assert gw.db.one("SELECT state FROM tg_outbox WHERE id=?", (oid,))["state"] == "EXPIRED"
    assert gw.api.sent == []


async def test_no_internet_no_flush(gw):
    class Net:
        internet_ok = False
    gw.network = Net()
    gw.telegram.enqueue(CHAT, "text", "later")
    assert await gw.telegram.flush() == 0
    assert gw.api.calls == 0


# ---- limits ---------------------------------------------------------------------------------------------------------------
async def test_per_user_rate_limit(make_cfg):
    api = MockTransport()
    g = Gateway(make_cfg("rl", telegram=tg_cfg(rate_limit_per_min=3)), telegram_transport=api)
    for i in range(5):
        api.user_says(USER, f"msg {i}", chat_id=CHAT)
    api.user_says(ADMIN, "admin is separate", chat_id=CHAT)
    await pump(g)
    assert g.db.scalar("SELECT COUNT(*) FROM messages") == 4
    assert g.telegram.counters["rate_limited"] == 2
    g.db.close()


async def test_replayed_update_does_not_queue_twice(gw):
    uid = gw.api.user_says(USER, "only once", chat_id=CHAT)
    await pump(gw)
    upd = next(u for u in gw.api._updates if u["update_id"] == uid)
    await gw.telegram.handle_update(json.loads(json.dumps(upd)))      # the same update after a restart
    assert gw.db.scalar("SELECT COUNT(*) FROM messages") == 1


# ---- commands -------------------------------------------------------------------------------------------------------------
async def test_commands_reply(gw):
    gw.messages.inbound(text_rx_frame("4X5DEF", "hi"))
    gw.stations.touch("4X5DEF", battery_pct=42.0)
    gw.location.ingest(location_rx_frame("4X5DEF", 31.95, 35.05))
    gw.telegram.outbox_counts()
    for c in ("/status", "/stations", "/battery", "/help", "/map", "/location 4X5DEF", "/nonsense"):
        gw.api.user_says(USER, c, chat_id=CHAT2)
    await pump(gw)
    await flush_all(gw)
    r = replies(gw, CHAT2)
    r = [x for x in r if not x.startswith("📻")]                       # forwarded radio traffic
    assert r[0].startswith("M17Link Gateway (GW1TST)") and "רדיו:" in r[0] and "[סימולציה]" in r[0]
    assert "4X5DEF: נשמעה" in r[1] and "מיקום לא משותף" in r[1] and "km" not in r[1]     # sharing is off (review finding GW-07)
    assert r[2] == "4X5DEF: 42%"
    assert "/send" in r[3] and "שער M17Link" in r[3]
    assert "/map" in r[4]
    assert "שיתוף מיקום כבוי" in r[5]                               # location sharing off by default
    assert r[6] == "פקודה לא מוכרת. /help"
    assert gw.api.to(CHAT2, "sendLocation") == []


async def test_help_in_hebrew():
    from m17link_vgw.telegram.service import HELP
    assert "שער M17Link" in HELP


async def test_location_command_when_sharing_enabled(make_cfg):
    api = MockTransport()
    g = Gateway(make_cfg("loc", telegram=tg_cfg(), location={"sharing_enabled": True}), telegram_transport=api)
    g.location.ingest(location_rx_frame("4X5DEF", 31.95, 35.05))
    api.user_says(USER, "/location 4x5def", chat_id=CHAT2)
    api.user_says(USER, "/stations", chat_id=CHAT2)
    await pump(g)
    await flush_all(g)
    assert "4X5DEF: מיקום עדכני" in replies(g, CHAT2)[0] and "מיקום עדכני" in replies(g, CHAT2)[-1] and "km" in replies(g, CHAT2)[-1]
    locs = api.to(CHAT2, "sendLocation")
    assert len(locs) == 1 and (locs[0]["lat"], locs[0]["lon"]) == (31.95, 35.05) and not locs[0]["live_period"]
    g.db.close()


async def test_arm_only_for_admins(make_cfg):
    api = MockTransport()
    g = Gateway(make_cfg("arm", telegram=tg_cfg(), radio={"tx_enabled": True}), backend=FakeRadio(physical=True),
                telegram_transport=api)
    api.user_says(USER, "/arm", chat_id=CHAT)
    await pump(g)
    assert g.gate.armed is False
    api.user_says(ADMIN, "/arm", chat_id=CHAT)
    await pump(g)
    assert g.gate.armed is True and g.gate.armed_by.startswith("tg:")
    api.user_says(USER, "/disarm", chat_id=CHAT)
    await pump(g)
    assert g.gate.armed is True
    api.user_says(ADMIN, "/disarm", chat_id=CHAT)
    await pump(g)
    assert g.gate.armed is False
    await flush_all(g)
    r = replies(g, CHAT)
    assert r == ["פקודה לא מוכרת. /help", "השידור דרוך.", "פקודה לא מוכרת. /help", "השידור לא דרוך."]
    g.db.close()


async def test_arm_refused_when_tx_disabled(make_cfg):
    api = MockTransport()
    g = Gateway(make_cfg("arm2", telegram=tg_cfg()), backend=FakeRadio(physical=True), telegram_transport=api)
    api.user_says(ADMIN, "/arm", chat_id=CHAT)
    await pump(g)
    await flush_all(g)
    assert g.gate.armed is False
    assert replies(g, CHAT)[0].startswith("לא נדרך:")
    g.db.close()


# ---- secrets --------------------------------------------------------------------------------------------------------------
def test_health_and_config_never_contain_the_token(make_cfg, tmp_path):
    tok_file = tmp_path / "tg_token"
    tok_file.write_text(FAKE_BOT_TOKEN + "\n")
    os.chmod(tok_file, 0o600)
    cfg = make_cfg("tok", telegram=tg_cfg(mode="live", token_file=str(tok_file)))
    transport = BotApiTransport(str(tok_file))                 # constructed only; no request is made
    g = Gateway(cfg, backend=FakeRadio(), telegram_transport=transport)
    assert isinstance(g.telegram, TelegramService)
    blob = json.dumps([g.telegram.health(), cfg.public_dict(), g.status()], default=str)
    assert FAKE_BOT_TOKEN not in blob and FAKE_BOT_TOKEN.split(":")[1] not in blob
    assert str(tok_file) not in json.dumps(cfg.public_dict())
    g.db.close()


def test_token_file_permissions_enforced(tmp_path):
    from m17link_vgw.telegram.transport import read_token
    p = tmp_path / "tok"
    p.write_text(FAKE_BOT_TOKEN)
    os.chmod(p, 0o644)
    with pytest.raises(PermissionError):
        read_token(str(p))
    os.chmod(p, 0o600)
    assert read_token(str(p)) == FAKE_BOT_TOKEN
    p.write_text("not-a-token")
    with pytest.raises(ValueError):
        read_token(str(p))


def test_redact():
    obj = {"message": f"GET https://api.telegram.org/bot{FAKE_BOT_TOKEN}/getMe failed",
           "header": "Authorization: Bearer abcDEF123456789xyz",
           "nested": [{"api_key": "k-123", "password": "hunter2", "token_file": True, "secret": None,
                       "note": f"token {FAKE_BOT_TOKEN} leaked"}],
           "csrf": "abc", "cookie": "m17gw_session=xyz", "plain": "שלום 123"}
    r = redact(obj)
    s = json.dumps(r, ensure_ascii=False)
    assert FAKE_BOT_TOKEN not in s
    assert "abcDEF123456789xyz" not in s and "hunter2" not in s and "k-123" not in s and "xyz\"" not in s
    assert r["nested"][0]["token_file"] is True and r["nested"][0]["secret"] is None   # booleans / None kept
    assert r["plain"] == "שלום 123"
    assert r["nested"][0]["api_key"] == "[redacted]" and r["csrf"] == "[redacted]"
    assert "Bearer [redacted]" in r["header"]
    assert obj["nested"][0]["password"] == "hunter2"                                  # a copy, not in place


def test_location_telegram_sources_restrict_every_backend(make_cfg):
    from types import SimpleNamespace
    for name, over, allowed in (("none", {}, {"4X1ABC", "4X5DEF"}), ("one", {"telegram_sources": ["4x1abc"]}, {"4X1ABC"})):
        cfg = make_cfg(name, location={"sharing_enabled": True, **over}, telegram=tg_cfg())
        fake = SimpleNamespace(cfg=cfg)
        assert {s for s in ("4X1ABC", "4X5DEF") if TelegramService.location_allowed(fake, s)} == allowed
