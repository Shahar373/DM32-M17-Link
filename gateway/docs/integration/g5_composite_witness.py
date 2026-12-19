import asyncio, pytest
from m17link_si.pathb_helpers import bring_up, gw_state, until
from m17link_si.world import FW_CALL

REL = {"reliable": {"enabled": True, "allow_physical": True, "send_acks": True, "ack_capable_stations": [FW_CALL]}}

async def test_g5_real_fw(tmp_path, need_fw):
    r, op = await bring_up(tmp_path, messaging=REL)
    try:
        ok = await until(lambda: r.be.capabilities().reliable_owner == "gateway", 20, 0.1)
        print("owner", r.be.capabilities().reliable_owner, r.be.reliable_requirements() if hasattr(r.be,"reliable_requirements") else None, "role", r.port.host_role())
        assert ok
        r.drop_air.append("to_field")
        m = r.gw.messages.create(FW_CALL, "lost once", origin="web")
        assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 40, 0.1), gw_state(r, m["id"])
        assert [t for t, _ in r.field.inbox()] == ["lost once"]
    finally:
        op.stop(); await r.stop()

from m17link_si.pathb_helpers import field_send

async def test_field_text_acked_by_gateway(tmp_path, need_fw):
    r, op = await bring_up(tmp_path, messaging=REL)
    try:
        assert await until(lambda: r.be.capabilities().reliable_owner == "gateway", 20, 0.1)
        tok = field_send(r, "hello gw")
        assert await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 25, 0.1), [x for x in r.field.sent()]
        assert [m["text"] for m in r.gw.messages.list(direction="in")] == ["hello gw"]
        assert r.field.counter("retries") == 0
    finally:
        op.stop(); await r.stop()
