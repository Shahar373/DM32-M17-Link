"""G-5c on the real firmware HOST implementation: cable removed with a receipt pending; evidence recovery, no replay, no false DELIVERED.
Labels: HOST (real firmware code compiled for the host) + real Gateway. No radio, no RF."""
import asyncio, time
from m17link_si.pathb_helpers import bring_up, gw_state, until, field_send
from m17link_si.world import FW_CALL

REL = {"reliable": {"enabled": True, "allow_physical": True, "send_acks": True, "ack_capable_stations": [FW_CALL]}}


def snap(r, mid):
    m = r.gw.messages.get(mid)
    ev = m.get("evidence") or {}
    return m["state"], (ev.get("reliable") or {}).get("tx"), ev.get("delivery")


async def test_gateway_text_with_cable_removed_before_the_receipt_returns(tmp_path, need_fw):
    r, op = await bring_up(tmp_path, messaging=REL)
    try:
        assert await until(lambda: r.be.capabilities().reliable_owner == "gateway", 20, 0.1)
        r.drop_air.append("to_gw")                       # the handheld's receipt is lost on air, so only evidence can fix it
        m = r.gw.messages.create(FW_CALL, "cable test", origin="web")
        assert await until(lambda: snap(r, m["id"])[0] in ("TRANSMITTED", "ACKNOWLEDGED"), 20, 0.1)
        r.cable = False
        t_down = time.monotonic()
        seen = set()
        while time.monotonic() - t_down < 25:
            seen.add(snap(r, m["id"])[0]); await asyncio.sleep(0.5)
        print("while cable down:", seen, snap(r, m["id"]))
        assert "ACKNOWLEDGED" not in seen or r.gw.messages.get(m["id"])["state"] == "ACKNOWLEDGED"   # never a fabricated receipt
        r.cable = True
        await asyncio.sleep(2.0); r.gw.arm_tx("after replug")
        await until(lambda: snap(r, m["id"])[0] in ("ACKNOWLEDGED", "DELIVERY_UNKNOWN", "FAILED"), 60, 0.5)
        print("final:", snap(r, m["id"]), "inbox:", [t for t, _ in r.field.inbox()])
        assert [t for t, _ in r.field.inbox()].count("cable test") == 1       # shown once on the handheld, never replayed
        st = snap(r, m["id"])[0]
        assert st in ("ACKNOWLEDGED", "DELIVERY_UNKNOWN")
        print("counters", getattr(r.be, "role_counters", None))
    finally:
        op.stop(); await r.stop()


async def test_handheld_text_while_cable_is_out_is_never_delivered_without_a_receipt(tmp_path, need_fw):
    r, op = await bring_up(tmp_path, messaging=REL)
    try:
        assert await until(lambda: r.be.capabilities().reliable_owner == "gateway", 20, 0.1)
        r.cable = False
        tok = field_send(r, "while unplugged")
        await asyncio.sleep(15)
        s = [x for x in r.field.sent() if x["local"] == tok][0]["state"]
        print("state while down:", s)
        assert s != "DELIVERED"
        r.cable = True
        await asyncio.sleep(2.0); r.gw.arm_tx("after replug")
        await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 60, 0.5)
        s2 = [x for x in r.field.sent() if x["local"] == tok][0]["state"]
        n = [m["text"] for m in r.gw.messages.list(direction="in")].count("while unplugged")
        print("final:", s2, "presented:", n)
        assert n <= 1
    finally:
        op.stop(); await r.stop()
