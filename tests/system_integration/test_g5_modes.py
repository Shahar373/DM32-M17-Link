"""ROUND 4b: G-5 in BOTH explicit modes, with the Gateway session's own witness (gateway/docs/integration/g5_composite_witness.py)
reproduced first. Isolated simulation only: real Gateway + SDK + firmware KISS port / messenger (host build), simulated air and keypad.
  disabled = the shipped default (messaging.reliable.enabled = false): compatibility behaviour, honest states, the radio acknowledges.
  enabled  = the supported configuration (REL): the Gateway owns receipts and repeats; the radio is silent for the Gateway's texts.
No xfail marker was removed to get here: the old strict xfails were replaced by the enabled-mode tests below AFTER the original
expectations (lost packet repeated; field text acknowledged exactly once) were reproduced unchanged by the Gateway's witness."""
import asyncio
import importlib.util
import os
import pathlib

import pytest

from m17link_si.pathb_helpers import REL, bring_up, field_send, gw_state, until
from m17link_si.world import FW_CALL
from test_g5 import acks_on_air, vd_out

_W = pathlib.Path(os.environ.get("SI_TREE", ".")) / "gateway/docs/integration/g5_composite_witness.py"
if _W.exists():
    _spec = importlib.util.spec_from_file_location("g5_composite_witness", _W)
    _w = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_w)
    # the Gateway session's own tests, unmodified, run here as system tests (their original conditions)
    test_gateway_witness_lost_packet_is_repeated_and_presented_once = _w.test_g5_real_fw
    test_gateway_witness_field_text_acked_by_the_gateway = _w.test_field_text_acked_by_gateway
else:  # pragma: no cover
    @pytest.mark.skip(reason="the Gateway witness file is not in this tree")
    def test_gateway_witness_missing():
        pass

B = [("Gateway", "REAL"), ("Dm32SerialBackend", "REAL"), ("SDK messenger", "REAL"), ("firmware KISS port", "FW-HOST"), ("firmware messenger", "FW-HOST")]


@pytest.mark.parametrize("mode", ["disabled", "enabled"])
async def test_g5_both_modes_explicitly(tmp_path, need_fw, matrix, mode):
    kw = {"messaging": REL, "radio": {"dm32": {"idle_status_interval_s": 1.0}}} if mode == "enabled" else {}   # 1 s poll: G-5b mitigation
    r, op = await bring_up(tmp_path, **kw)
    try:
        if mode == "enabled":
            assert await until(lambda: r.be.capabilities().reliable_owner == "gateway", 20, 0.1)
            assert r.port.host_role() == 1
        else:
            await asyncio.sleep(3)
            req = {x["key"]: x for x in r.be.reliable_requirements()}
            assert not req["config_enabled"]["ok"]                                   # the default says why it does not own receipts
            assert r.be.capabilities().reliable_owner == "none" and r.port.host_role() == 0
        # --- Gateway -> handheld, the first air packet is lost
        r.drop_air.append("to_field")
        m = r.gw.messages.create(FW_CALL, "lost once", origin="web")
        if mode == "enabled":
            assert await until(lambda: gw_state(r, m["id"]) == "ACKNOWLEDGED", 40, 0.1)
            assert [t for t, _ in r.field.inbox()] == ["lost once"] and len(vd_out(r)) == 2
        else:
            assert await until(lambda: gw_state(r, m["id"]) == "TRANSMITTED", 15, 0.1)
            await asyncio.sleep(4)
            assert gw_state(r, m["id"]) == "TRANSMITTED" and r.field.inbox() == [] and len(vd_out(r)) == 1
        # --- handheld -> Gateway: who acknowledges, exactly once
        n0 = len(acks_on_air(r, "to_field"))
        tok = field_send(r, "שלום")
        # the enabled mode is still subject to G-5b (the receipt gate refuses a stale channel report): DELIVERED is therefore recorded, not
        # required here (test_handheld_texts_at_a_normal_pace... is the strict witness); what is ALWAYS required is exactly-once.
        got = await until(lambda: [x for x in r.field.sent() if x["local"] == tok][0]["state"] == "DELIVERED", 40, 0.1)
        await asyncio.sleep(1.5)
        assert len(acks_on_air(r, "to_field")) <= n0 + 1                             # never two receipts
        assert got or mode == "enabled"                                              # default mode: the radio's own receipt always delivers
        assert [m_["text"] for m_ in r.gw.messages.list(direction="in")] == ["שלום"]
        matrix("G5", f"two modes: {mode}", "lost packet " + ("repeated by the Gateway -> ACKNOWLEDGED" if mode == "enabled" else "NOT repeated (compat): TRANSMITTED") + "; handheld text: " + ("DELIVERED" if got else "UNKNOWN (G-5b)") + ", presented once, never two receipts", "PASS (HOST)" if got else "PASS (safety) / OPEN G-5b", B)
    finally:
        op.stop()
        await r.stop()
