# SPDX-License-Identifier: MIT
"""Telegram channel with the OFFLINE mock: no network, no bot, no real users."""
import pytest

from .conftest import make_cfg
from m17link_gateway.app import Gateway
from m17link_gateway.core import wait_until
from m17link_gateway.telegram import MockTelegramApi

ADMIN, OPER, VIEW, STRANGER = 1001, 1002, 1003, 4242


@pytest.fixture
def tg(tmp_path):
    cfg = make_cfg(tmp_path, telegram={"enabled": True, "mode": "mock", "admins": [ADMIN], "allowed_users": [OPER],
                                       "readonly": [VIEW], "notify_users": [ADMIN], "rate_limit_per_min": 30})
    api = MockTelegramApi()
    gw = Gateway(cfg, telegram_api=api, start=False)
    yield gw, api
    gw.stop()


def pump(gw, fn, t=6):
    return wait_until(fn, t, step=gw.core.step, interval=0.002)


def test_main_flow_radio_to_telegram_and_reply_back(tg):
    gw, api = tg
    core = gw.core
    assert pump(gw, lambda: core.radio.connected)
    with core.lock:
        core.sim.station("4X1AAA").send("4X1GW", "שלום, מישהו שומע?", receipt=True)
    # radio -> gateway -> DB -> Telegram (admin notified, marked SIMULATION)
    assert pump(gw, lambda: any("שלום, מישהו שומע?" in t for t in api.to(ADMIN)))
    relayed = [m for m in api.sent if m["chat_id"] == ADMIN and "4X1AAA" in m["text"]][-1]
    assert relayed["text"].startswith("[SIMULATION]")
    tgm = core.list_messages(channel="telegram")[0]
    assert tgm["state"] == "SENT" and "no delivery receipt" in tgm["detail"]
    # the admin replies to the relayed message -> queue -> authorization -> radio A
    api.user_says(ADMIN, "קיבלתי, 73", username="shahar", reply_to=relayed["message_id"])
    assert pump(gw, lambda: any(m["dst_channel"] == "radio" and m["src_channel"] == "telegram"
                                for m in core.list_messages()))
    out = [m for m in core.list_messages() if m["src_channel"] == "telegram" and m["dst_channel"] == "radio"][0]
    assert out["dst_ref"] == "4X1AAA" and out["text"] == "GW/shahar: קיבלתי, 73"
    assert any("Queued for 4X1AAA" in t for t in api.to(ADMIN))
    pump(gw, lambda: core.get_message(out["id"])["state"] == "WAITING_FOR_AUTHORIZATION")
    api.user_says(ADMIN, f"/approve {out['id'][:8]}")
    assert pump(gw, lambda: core.get_message(out["id"])["authorized_by"] == f"telegram:{ADMIN}")
    with core.lock:
        core.request_arm("t")
    assert pump(gw, lambda: core.sim.gateway_radio.arm_pending)
    with core.lock:
        core.sim.confirm_gateway_tx()
    assert pump(gw, lambda: core.get_message(out["id"])["state"] == "DELIVERED", 10)
    assert any("קיבלתי, 73" in str(r) for r in core.sim.station("4X1AAA").log.received)
    # the writer hears the outcome
    assert pump(gw, lambda: any("delivered" in t and out["id"][:8] in t for t in api.to(ADMIN)))


def test_commands_and_roles(tg):
    gw, api = tg
    core = gw.core
    for uid, text in ((VIEW, "/help"), (VIEW, "/status"), (VIEW, "/radio"), (VIEW, "/queue"), (VIEW, "/health"),
                      (VIEW, "/contacts"), (VIEW, "/lastheard"), (VIEW, "/inbox"), (VIEW, "/history 4X1AAA"),
                      (VIEW, "/link 4X1AAA"), (VIEW, "/devices"), (VIEW, "/outbox"), (VIEW, "/start")):
        api.user_says(uid, text)
    pump(gw, lambda: len(api.to(VIEW)) >= 13)
    assert len(api.to(VIEW)) == 13
    api.user_says(VIEW, "/send 4X1AAA hi")
    pump(gw, lambda: len(api.to(VIEW)) >= 14)
    assert "read-only" in api.to(VIEW)[-1]
    api.user_says(OPER, "/approve all")
    pump(gw, lambda: len(api.to(OPER)) >= 1)
    assert "only admins" in api.to(OPER)[-1]
    api.user_says(OPER, "/send 4X1BBB שלום")
    pump(gw, lambda: core.db.scalar("SELECT COUNT(*) FROM messages WHERE dst_ref = '4X1BBB'") == 1)
    api.user_says(OPER, "/frobnicate")
    pump(gw, lambda: "Unknown command" in api.to(OPER)[-1])
    api.user_says(OPER, "עברית בלי פקודה")
    pump(gw, lambda: "‎/send" in api.to(OPER)[-1])


def test_no_bulk_approve(tg):
    """Phase 11 gateway decision 1: an admin authorizes one transmission at a time; '/approve all' authorizes nothing"""
    gw, api = tg
    core = gw.core
    assert pump(gw, lambda: core.radio.connected)
    api.user_says(OPER, "/send 4X1AAA one")
    api.user_says(OPER, "/send 4X1BBB two")
    assert pump(gw, lambda: sum(1 for m in core.list_messages() if m["state"] == "WAITING_FOR_AUTHORIZATION") == 2)
    for word in ("/approve all", "/approve ALL"):
        n = len(api.to(ADMIN))
        api.user_says(ADMIN, word)
        assert pump(gw, lambda: len(api.to(ADMIN)) > n)
        assert "one message id" in api.to(ADMIN)[-1]
    assert all(m["authorized_by"] is None for m in core.list_messages() if m["dst_channel"] == "radio")
    assert not hasattr(core, "authorize_all")


def test_stranger_refused_once_and_audited(tg):
    gw, api = tg
    for _ in range(3):
        api.user_says(STRANGER, "/send 4X1AAA let me in")
    pump(gw, lambda: gw.telegram.stats["refused"] == 3)
    assert len(api.to(STRANGER)) == 1 and "private" in api.to(STRANGER)[0]
    assert gw.core.db.scalar("SELECT COUNT(*) FROM messages") == 0
    assert gw.core.db.scalar("SELECT COUNT(*) FROM audit_events WHERE action = 'telegram.refused'") == 3


def test_duplicate_update_ignored(tg):
    gw, api = tg
    upd = api.user_says(OPER, "/send 4X1AAA once")
    pump(gw, lambda: gw.telegram.stats["updates"] == 1)
    api.replay(upd)
    pump(gw, lambda: gw.telegram.stats["duplicates"] == 1)
    assert gw.core.db.scalar("SELECT COUNT(*) FROM messages WHERE dst_ref = '4X1AAA'") == 1
    # also after a restart: the offset is stored
    assert gw.core.db.get_setting("telegram.offset") == upd["update_id"]


def test_rate_limit(tg):
    gw, api = tg
    gw.telegram.limiter.per_min = 6
    for i in range(10):
        api.user_says(OPER, "/status")
    pump(gw, lambda: gw.telegram.stats["updates"] == 10)
    assert gw.telegram.stats["rate_limited"] == 4 and len(api.to(OPER)) == 6


def test_outage_store_and_forward(tg):
    gw, api = tg
    core = gw.core
    assert pump(gw, lambda: core.radio.connected)
    api.outage = True
    with core.lock:
        core.sim.station("4X1BBB").send("4X1GW", "during the outage")
    assert pump(gw, lambda: core.db.scalar("SELECT COUNT(*) FROM messages WHERE dst_channel = 'telegram'") == 1)
    pump(gw, lambda: gw.telegram.outage_since is not None)
    m = core.list_messages(channel="telegram")[0]
    assert m["state"] == "QUEUED" and "unreachable" in (m["detail"] or "")
    assert "telegram" in " ".join(core.health()["problems"])
    api.outage = False
    core.db.execute("UPDATE message_queue SET not_before = NULL")
    gw.telegram._next_send = 0
    assert pump(gw, lambda: core.get_message(m["id"])["state"] == "SENT")
    assert any("during the outage" in t for t in api.to(ADMIN))
    assert gw.telegram.outage_since is None


def test_concurrent_users(tg):
    gw, api = tg
    for i in range(5):
        api.user_says(ADMIN, f"/send 4X1AAA a{i}")
        api.user_says(OPER, f"/send 4X1BBB b{i}")
    assert pump(gw, lambda: gw.core.db.scalar("SELECT COUNT(*) FROM messages WHERE src_channel = 'telegram'") == 10)
    ids = gw.core.db.query("SELECT idempotency_key FROM messages")
    assert len({r["idempotency_key"] for r in ids}) == 10
