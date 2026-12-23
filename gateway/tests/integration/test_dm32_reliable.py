# SPDX-License-Identifier: MIT
"""G-5: reliable messaging through the DM32 host path (SIMULATION).

The radio is the Phase 10 virtual radio with ``simfixture`` (capability bits 10 and 12, role echo). The field handheld is the SDK
Messenger station, extended in this file to re-acknowledge a repeat with result 1, as the PR #40/#45 firmware does. Nothing here is
hardware; the composite suite of PR #44 runs the same scenarios against the real firmware C code (HOST build)."""
from __future__ import annotations

import asyncio
import time

import pytest
from vgw_fakes import wait_for

from m17link import kiss as K
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend

FIELD = "4X1ABC"


def cfg_rel(make_cfg, sub, *, rel=None, tx=True, **extra):
    return make_cfg(sub, radio={"backend": "dm32", "tx_enabled": tx, "min_tx_gap_s": 0.1, "channel_clear_timeout_s": 3.0},
                    messaging={"ttl_s": 120, "retry_backoff_s": 1.0,
                               "reliable": {"enabled": True, "allow_physical": True, "ack_timeout_s": 2.0} | (rel or {})},
                    security={"auth_required": False}, voice={"engine": "builtin"}, field={"station": FIELD}, **extra)


class Field:
    """The field handheld: the world's SimStation plus the firmware's duplicate behaviour (acknowledge a repeat with result 1)."""

    def __init__(self, world, drop_acks_for_texts=0):
        from m17link_gateway.hostmsg import HostMessenger
        self.st = world.station(FIELD)
        old = self.st.m
        self.hm = old.__class__ is HostMessenger
        self.world = world
        self.seen: dict[tuple[str, int], int] = {}
        self.shown: list[str] = []
        self.acks_heard: list[dict] = []

    def attach(self):
        m = self.st.m
        # observe through the SDK listener hooks: the station's Messenger is a plain one, so wrap its VD handler the same way
        orig = m._handle_vd
        field = self

        def handle(src, lsf_dst, msg, dup, via):
            from m17link import vdata as V
            from m17link.bearer import decode_callsign
            peer = decode_callsign(src)
            if msg.type == V.TEXT and (msg.flags & V.F_ACKREQ) and dup:
                key = (peer, msg.id)
                field.seen[key] = field.seen.get(key, 0) + 1
                r = m._new("out", peer, f"receipt for #{msg.id}", "queued", kind="receipt")
                r.acked, r.wire_id = msg.id, (msg.id ^ 0x8000) or 1
                m._changed(r)
                m.submit(r.local)
            if msg.type == V.ACK:
                field.acks_heard.append({"acked": msg.as_ack()[0], "result": msg.as_ack()[1]})
            return orig(src, lsf_dst, msg, dup, via)
        m._handle_vd = handle
        return self


async def build(make_cfg, sub, *, fw=None, arm=True, **kw):
    cfg = cfg_rel(make_cfg, sub, **kw)
    fw = {} if fw is None else fw
    be = Dm32SimBackend(cfg, stations=(FIELD,), firmware=fw if fw is not False else None)
    gw = Gateway(cfg, backend=be)
    gw.reliable.window_s = lambda tx: 1.0 * max(1, tx)
    await gw.start()
    await wait_for(lambda: be.state == "connected", timeout=10, what="DM32 connected")
    if arm and cfg.radio.tx_enabled:
        assert gw.arm_tx("test").allowed
    field = Field(be.world).attach()
    be.sent, be.acks_sent = [], []
    m = be.adapter.m
    ch, ca = m.compose_host, m.compose_ack
    m.compose_host = lambda d, t, r, w: (be.sent.append((t, w, r)), ch(d, t, r, w))[1]
    m.compose_ack = lambda d, a, res: (be.acks_sent.append((a, res)), ca(d, a, res))[1]
    gw.reliable.caps.set(FIELD, "yes", "operator")
    return gw, be, field


async def owner_is(be, want, timeout=10):
    await wait_for(lambda: be.capabilities().reliable_owner == want, timeout=timeout,
                   what=f"owner {want} (is {be.capabilities().reliable_owner}: {be.capabilities().reliable_reason})")


def send(gw, text="hello field"):
    return gw.messages.create(FIELD, text, origin="web")["id"]


def state(gw, mid):
    return gw.messages.get(mid)["state"]


def drop(be, *, to, kind="packet", n=1, until=None):
    """Lose the next ``n`` packets heard by the radio named ``to`` (a lost PACKET: nothing arrives), or every packet while
    ``until()`` is false (so a handheld that sends its receipt twice cannot make the test depend on timing)."""
    med = be.world.medium
    orig = med._to
    left = {"n": n}

    def to_(r, k, now, kw):
        if r.cfg.callsign == to and k == kind and (left["n"] > 0 if until is None else not until()):
            left["n"] -= 1
            med.log.append((round(now, 4), "test-drop", to, None))
            return
        return orig(r, k, now, kw)
    med._to = to_
    return left


# ---- capability discovery and the role ----------------------------------------------------------------------------
async def test_bit_12_and_the_gateway_role_give_the_gateway_ownership(make_cfg):
    gw, be, _ = await build(make_cfg, "own")
    try:
        await owner_is(be, "gateway")
        assert be.world.gateway_radio.host_role == 1 and be.world.gateway_radio.role_log[0] == 1
        c = be.capabilities()
        assert "echoed the gateway role" in c.reliable_reason
    finally:
        await gw.stop()


@pytest.mark.parametrize("why,kw,expect", [
    ("default_off", {"rel": {"enabled": False}}, "off"),
    ("not_allowed", {"rel": {"allow_physical": False}}, "allow_physical"),
    ("no_acks", {"rel": {"send_acks": False}}, "send_acks"),
    ("tx_disabled", {"tx": False}, "tx_enabled"),
])
async def test_without_every_requirement_the_gateway_never_declares_the_role(make_cfg, why, kw, expect):
    gw, be, _ = await build(make_cfg, f"no_{why}", **kw)
    try:
        await asyncio.sleep(1.5)
        c = be.capabilities()
        assert c.reliable_owner == "none" and expect in c.reliable_reason
        assert be.world.gateway_radio.host_role == 0 and be.world.gateway_radio.role_log == []     # the radio keeps acknowledging
    finally:
        await gw.stop()


async def test_older_firmware_is_an_explicit_unsupported_state_with_one_plain_attempt(make_cfg):
    gw, be, field = await build(make_cfg, "old", fw={"reliable": False, "gateway_meta": False})
    try:
        await asyncio.sleep(1.2)
        c = be.capabilities()
        assert c.reliable_owner == "none" and "capability bit 12" in c.reliable_reason
        assert be.world.gateway_radio.role_log == []
        mid = send(gw)
        await wait_for(lambda: state(gw, mid) in ("TRANSMITTED", "ACKNOWLEDGED", "DELIVERY_UNKNOWN"), timeout=20, what="sent once")
        m = gw.messages.get(mid)
        assert (m["evidence"] or {}).get("delivery") in ("unsupported", None) and m["attempts"] == 1
    finally:
        await gw.stop()


async def test_a_radio_with_the_bits_that_never_echoes_the_role_is_not_claimed(make_cfg):
    gw, be, _ = await build(make_cfg, "noecho", fw={"role_echo": False})
    try:
        await asyncio.sleep(2.0)
        assert be.capabilities().reliable_owner == "none"
        assert be.adapter.m.send_receipts is True                    # nothing was taken away from the radio
    finally:
        await gw.stop()


# ---- delivery, lost packets, lost ACKs ----------------------------------------------------------------------------
async def test_a_text_is_acknowledged_after_one_transmission(make_cfg):
    gw, be, field = await build(make_cfg, "one")
    try:
        await owner_is(be, "gateway")
        mid = send(gw)
        await wait_for(lambda: state(gw, mid) == "ACKNOWLEDGED", timeout=20, what="ACKNOWLEDGED")
        m = gw.messages.get(mid)
        assert m["attempts"] == 1 and [t["text"] for t in field.st.log.received] == ["hello field"]
        assert (m["evidence"]["reliable"] or {}).get("wire_id")
    finally:
        await gw.stop()


async def test_a_lost_packet_is_repeated_with_the_same_identity_and_shown_once(make_cfg):
    gw, be, field = await build(make_cfg, "lostpkt")
    try:
        await owner_is(be, "gateway")
        drop(be, to=FIELD, n=1)                                      # the first on-air packet never reaches the handheld
        mid = send(gw, "lost once")
        await wait_for(lambda: state(gw, mid) == "ACKNOWLEDGED", timeout=40, what="ACKNOWLEDGED after a repeat")
        m = gw.messages.get(mid)
        rel = m["evidence"]["reliable"]
        assert rel["tx"] == 2                                        # two real on-air transmissions of ONE message
        assert len(be.sent) == 2 and be.sent[0] == be.sent[1] and be.sent[0][1] == rel["wire_id"]   # same text, same wire id
        assert [t["text"] for t in field.st.log.received] == ["lost once"]        # shown once
        assert field.seen == {}                                      # the handheld never saw a duplicate: the first copy was lost
    finally:
        await gw.stop()


async def test_a_lost_ack_makes_a_repeat_that_the_handheld_acknowledges_as_a_duplicate(make_cfg):
    gw, be, field = await build(make_cfg, "lostack")
    try:
        await owner_is(be, "gateway")
        drop(be, to=gw.cfg.gateway.callsign, until=lambda: len(be.sent) >= 2)   # no receipt reaches the Gateway before its repeat
        mid = send(gw, "ack lost")
        await wait_for(lambda: state(gw, mid) == "ACKNOWLEDGED", timeout=40, what="ACKNOWLEDGED after a repeat")
        await asyncio.sleep(2.0)                                     # the radio's TX result is polled: the bookkeeping may trail the receipt
        m = gw.messages.get(mid)
        assert m["state"] == "ACKNOWLEDGED" and m["evidence"]["reliable"]["tx"] == 2, (be.world.medium.log[-14:], be.sent, be.acks_sent, field.seen, [h for h in gw.messages.history(mid)][-6:])
        assert [t["text"] for t in field.st.log.received] == ["ack lost"]          # still shown once
        assert sum(field.seen.values()) == 1                         # it did receive the repeat and re-acknowledged it
        assert len(be.sent) == 2 and be.sent[0][1] == be.sent[1][1]  # the repeat kept the original identity
    finally:
        await gw.stop()


# ---- the receiver role: the radio is silent, the Gateway acknowledges -------------------------------------------------
def field_send(field, gw, text):
    field.st.radio.armed = True                                      # the simulated operator confirmed Host TX on the handheld
    local = field.st.send(gw.cfg.gateway.callsign, text, receipt=True)
    field.st.m.submit(local)
    return local


def inbound(gw):
    return gw.db.all("SELECT * FROM messages WHERE direction='in'")


async def test_the_gateway_acknowledges_a_field_text_and_the_handheld_sees_the_receipt(make_cfg):
    gw, be, field = await build(make_cfg, "rx")
    try:
        await owner_is(be, "gateway")
        local = field_send(field, gw, "from the field")
        await wait_for(lambda: field.st.state_of(local) == "delivered", timeout=20, what="the handheld got the Gateway's receipt")
        assert be.acks_sent == [(be.acks_sent[0][0], 0)]             # result 0 (ok), preserved on the wire
        rows = gw.db.all("SELECT * FROM messages WHERE direction='in'")
        assert [r["text"] for r in rows] == ["from the field"]
    finally:
        await gw.stop()


async def test_a_repeat_is_acknowledged_again_as_a_duplicate_and_delivered_once(make_cfg):
    gw, be, field = await build(make_cfg, "dup")
    try:
        await owner_is(be, "gateway")
        lost = drop(be, to=FIELD, n=1)                               # the Gateway's first receipt is lost: the handheld repeats
        local = field_send(field, gw, "once only")
        await wait_for(lambda: len(be.acks_sent) >= 1 and lost["n"] == 0, timeout=20,
                       what="the first receipt was aired (and lost): the radio is half duplex, a repeat sent earlier would be lost too")
        await wait_for(lambda: gw.reliable.responder.info()["pending"] == 0, timeout=20,
                       what="the first answer left (a repeat that arrives earlier is coalesced into it, by design)")
        # the lost-receipt handheld repeats the same wire id (firmware behaviour); here the same SDK message again
        m = field.st.m.find(local)
        for _ in range(4):                                           # firmware behaviour: repeat until a receipt arrives
            again = field.st.m.compose(gw.cfg.gateway.callsign, "once only", receipt=True)
            field.st.m.find(again).wire_id = m.wire_id
            field.st.m.submit(again)
            try:
                await wait_for(lambda: len(be.acks_sent) >= 2, timeout=6, what="the repeat was acknowledged again")
                break
            except AssertionError:
                continue                                             # the repeat was lost or queued behind the first: repeat again
        assert len(be.acks_sent) >= 2, "no repeat was ever acknowledged again"
        assert be.acks_sent[0][1] == 0 and all(r == 1 for _, r in be.acks_sent[1:])    # ok, then duplicate: the result is preserved
        rows = gw.db.all("SELECT * FROM messages WHERE direction='in' AND text='once only'")
        assert len(rows) == 1                                        # delivered once
    finally:
        await gw.stop()


# ---- the dangerous state: never a silent radio with an unable Gateway ----------------------------------------------------
async def test_when_the_gateway_can_no_longer_acknowledge_the_role_is_withdrawn(make_cfg):
    gw, be, field = await build(make_cfg, "withdraw")
    try:
        await owner_is(be, "gateway")
        gw.disarm_tx("test")                                         # the Gateway can no longer transmit an acknowledgement
        await wait_for(lambda: be.world.gateway_radio.host_role == 0, timeout=10, what="the role is withdrawn")
        c = be.capabilities()
        assert c.reliable_owner == "none" and be.adapter.m.send_receipts is True       # the radio acknowledges again
        assert be.world.gateway_radio.role_log[-2:] == [1, 0]
        assert gw.arm_tx("test").allowed                             # armed again: the role comes back by itself
        await owner_is(be, "gateway", timeout=15)
        assert be.world.gateway_radio.host_role == 1 and be.adapter.m.send_receipts is False
    finally:
        await gw.stop()


async def test_a_reliable_frame_is_refused_while_the_role_is_not_active(make_cfg):
    from m17link_vgw.radio.base import TxFrame
    gw, be, field = await build(make_cfg, "refuse", rel={"enabled": False})
    try:
        before = len(be.world.gateway_radio.role_log)
        res = await be.transmit(TxFrame("text", gw.cfg.gateway.callsign, FIELD, text="x", vd_id=77, ackreq=True))
        assert res.ok is False and "not active" in res.detail and be.world.gateway_radio.role_log == []
        res = await be.transmit(TxFrame("ack", gw.cfg.gateway.callsign, FIELD, payload=bytes([0]), vd_id=5))
        assert res.ok is False
    finally:
        await gw.stop()


# ---- a late receipt after a Gateway restart -----------------------------------------------------------------------------
async def test_a_late_receipt_after_a_restart_is_applied_and_nothing_is_sent_again(make_cfg):
    gw, be, field = await build(make_cfg, "late")
    cfg = gw.cfg
    try:
        await owner_is(be, "gateway")
        drop(be, to=gw.cfg.gateway.callsign, until=lambda: len(be.sent) >= 99)      # the handheld's receipts never arrive
        mid = send(gw, "answered late")
        await wait_for(lambda: state(gw, mid) == "TRANSMITTED", timeout=20, what="TRANSMITTED, receipt missing")
        wire = gw.messages.get(mid)["evidence"]["reliable"]["wire_id"]
    finally:
        await gw.stop()                                              # the Pi restarts here (the old radio object is closed too)
    be2 = Dm32SimBackend(cfg, stations=(FIELD,), firmware={})
    gw2 = Gateway(cfg, backend=be2)
    await gw2.start()
    try:
        await wait_for(lambda: be2.state == "connected", timeout=10, what="connected again")
        assert gw2.messages.get(mid)["state"] in ("TRANSMITTED", "DELIVERY_UNKNOWN")      # honest after the restart
        assert gw2.messages.get(mid)["held"] in (True, False)
        assert gw2.arm_tx("test").allowed
        await owner_is(be2, "gateway")
        st = be2.world.station(FIELD)
        st.radio.armed = True
        # the handheld's receipt for the old message finally reaches the Gateway
        from m17link_gateway.hostmsg import HostMessenger  # noqa: F401
        r = st.m._new("out", gw2.cfg.gateway.callsign, "receipt", "queued", kind="receipt")
        r.acked, r.wire_id = wire, (wire ^ 0x8000) or 1
        st.m._changed(r)
        st.m.submit(r.local)
        await wait_for(lambda: gw2.messages.get(mid)["state"] == "ACKNOWLEDGED", timeout=20, what="late receipt applied")
        gw_packets = [e for e in be2.world.medium.log if e[1] == "packet" and e[2] == gw2.cfg.gateway.callsign]
        assert gw_packets == []                                      # the restarted Gateway re-sent nothing by itself
        assert (gw2.messages.get(mid)["evidence"].get("delivery")) == "receipt_received"
        assert be2.world.gateway_radio.role_log[:1] == [1]
    finally:
        await gw2.stop()


@pytest.mark.parametrize("lost", [0, 1])
async def test_one_lost_question_does_not_make_the_radio_acknowledge_for_itself(make_cfg, lost):
    """Host contract revision 4: after 12 s without a word from the computer that has the role the radio acknowledges for itself. The idle poll stays slow all
    the same: the channel report is fresh for about a fifth of the time, not for half of it (tests/system_integration/test_g5b.py measures that too)."""
    gw, be, _ = await build(make_cfg, f"silence{lost}")
    try:
        await owner_is(be, "gateway")
        await asyncio.sleep(3)                                     # what belongs to the start is over
        radio, words, asked, lose = be.world.gateway_radio, [], [], [0]
        inner = radio._on_control

        def control(req, now):  # noqa: ANN001
            if lose[0]:
                lose[0] -= 1
                return None
            words.append(time.monotonic())
            if req.opcode == K.OP_GET_STATUS:
                asked.append(time.monotonic())
            return inner(req, now)
        radio._on_control = control
        await wait_for(lambda: asked, timeout=12, what="an idle question")
        lose[0], n = lost, len(asked)
        await wait_for(lambda: len(asked) >= n + 2, timeout=30, what="two more")
        gap = max(y - x for x, y in zip(words, words[1:]))
        assert gap < 11.8, gap
        assert lost or min(y - x for x, y in zip(asked, asked[1:])) > 6.0, asked
    finally:
        await gw.stop()
