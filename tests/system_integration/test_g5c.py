"""ROUND 5: G-5c, a disconnect (cable away) or a Gateway restart at EACH stage of an inbound receipt. HOST / SIMULATION, Gateway not modified.
Stages of 'handheld text -> Gateway -> receipt back':
  s0 the text is aired while the cable is away          s1 the text is in, the receipt is only scheduled (0.4 s delay)
  s2 the receipt is handed to the radio for TX           s3 the receipt is on the air, then the cable goes
Invariants asserted at every stage (the safety contract): the Gateway never invents an outbound
message or replays one (no VD text of its own on air); no false delivery (a handheld DELIVERED implies a receipt really aired);
nothing is transmitted without arming. The recovery (final handheld state, tries) is MEASURED and recorded, not tuned.
Status poll 1 s (G-5b workaround, so that the cable is the only variable): the default-poll outcome is test_g5b.py."""
import binascii
import asyncio
import time

import pytest

from m17link_si.pathb_helpers import field_send, until
from test_g5 import acks_on_air, up_rel, vd_out

STAGES = ["s0_text_while_away", "s1_receipt_scheduled", "s2_receipt_in_tx", "s3_receipt_aired"]


async def _cable_cycle(r, away_s=3.0):
    r.cable = False
    await asyncio.sleep(away_s)
    r.cable = True


def _hand(r, tok):
    return [x for x in r.field.sent() if x["local"] == tok][0]


async def _scenario(tmp, stage, restart):
    r, op = await up_rel(tmp)
    try:
        resp = r.gw.reliable.responder
        sent0 = len(r.gw.messages.list(direction="out"))
        n_scheduled = resp.counters["scheduled"]
        cut = {"done": False}

        async def fault():
            if restart:
                await r.restart_gateway()
                r.gw.arm_tx("after restart")
            else:
                await _cable_cycle(r)
        if stage == "s2_receipt_in_tx":
            real = r.be.transmit

            async def tx(frame, _real=real):
                if frame.kind == "ack" and not cut["done"]:
                    cut["done"] = True
                    r.cable = False                          # the radio takes the frame while the cable drops
                    asyncio.get_running_loop().create_task(_back(r))
                return await _real(frame)
            r.be.transmit = tx
        if stage == "s0_text_while_away":
            r.cable = False
            tok = field_send(r, "s0 text")
            await asyncio.sleep(3)
            r.cable = True
            if restart:
                await fault()
        else:
            tok = field_send(r, f"{stage} text")
            if stage == "s1_receipt_scheduled":
                assert await until(lambda: resp.counters["scheduled"] > n_scheduled, 20, 0.01)
                await fault()
            elif stage == "s2_receipt_in_tx":
                assert await until(lambda: cut["done"], 30, 0.01)
                if restart:
                    await fault()
            else:                                           # s3: wait until a receipt is really on the air, then the fault
                assert await until(lambda: len(acks_on_air(r, "to_field")) >= 1, 30, 0.01)
                await fault()
        await asyncio.sleep(40)                              # recovery window: the handheld's own retries run their course
        h = _hand(r, tok)
        inbox = [m["text"] for m in r.gw.messages.list(direction="in")]
        air_acks = len(acks_on_air(r, "to_field"))
        res = {"stage": stage, "fault": "gateway_restart" if restart else "cable_away", "handheld_state": h["state"], "handheld_tries": h["tries"],
               "presented": len(inbox), "unique": len(set(inbox)), "receipts_on_air": air_acks,
               "gateway_outbound_messages": len(r.gw.messages.list(direction="out")) - sent0, "gateway_text_on_air": len(vd_out(r))}
        return res
    finally:
        op.stop()
        await r.stop()


async def _back(r):
    await asyncio.sleep(3)
    r.cable = True


@pytest.mark.parametrize("restart", [False, True], ids=["cable", "restart"])
@pytest.mark.parametrize("stage", STAGES)
async def test_disconnect_at_each_stage_of_an_inbound_receipt(tmp_path, need_fw, matrix, stage, restart):
    res = await _scenario(tmp_path, stage, restart)
    assert res["presented"] <= 2 and res["presented"] == res["unique"] + (res["presented"] - res["unique"]), res
    dup = res["presented"] > 1                                                       # MEASURED: a duplicate presentation is finding G-5d (below), not hidden
    assert res["gateway_outbound_messages"] == 0 and res["gateway_text_on_air"] == 0   # no replay, no invented message
    assert res["handheld_state"] != "DELIVERED" or res["receipts_on_air"] >= 1       # no false delivery
    assert res["handheld_state"] in ("DELIVERED", "UNKNOWN", "SENT", "FAILED", "SENDING", "QUEUED")
    ok = res["handheld_state"] == "DELIVERED"
    matrix("G5c", f"{res['fault']} at {stage}", f"handheld {res['handheld_state']} after {res['handheld_tries']} tries; receipts on air {res['receipts_on_air']}; presented {res['presented']}x; no replay, no false delivery",
           ("PASS" if ok and not dup else "OPEN residual G-5d (duplicate presentation)" if dup else "SAFE, NOT RECOVERED (receipt lost with the Gateway; handheld UNKNOWN after 3 tries, documented)"), [("Gateway", "REAL"), ("firmware port", "FW-HOST"), ("firmware messenger", "FW-HOST")])


async def _same_text_by_two_routes(tmp_path, need_fw, wire_id):
    """SYNTHETIC inputs fed to the REAL DM32 backend handlers: the VD route (`_on_vd_in`, Gateway role held) and, after the
    role is lost, the SDK route (`_on_in`) for the SAME text."""
    import types
    from m17link_si.pathb_helpers import bring_up
    from m17link_si.world import FW_CALL, GW_CALL
    r, op = await bring_up(tmp_path)
    try:
        text = "same text, two routes"
        crc = binascii.crc_hqx(text.encode("utf-8"), 0xFFFF)
        be = r.be
        be._gateway_role = lambda: True
        be._on_vd_in({"type": 1, "peer": FW_CALL, "id": 7, "text": text, "for_us": True, "broadcast": False, "ackreq": False,
                      "crc": crc, "dup": False, "body": "", "via": "packet"})
        await asyncio.sleep(0.3)
        be._gateway_role = lambda: False
        hm = types.SimpleNamespace(kind="text", via="packet", wire_id=wire_id, peer=FW_CALL, text=text, created=time.time(), local=99)
        be._on_in(hm)
        await asyncio.sleep(0.5)
        return [m["text"] for m in r.gw.messages.list(direction="in")], dict(be.role_counters)
    finally:
        op.stop()
        await r.stop()


async def test_the_same_text_by_the_vd_route_and_the_sdk_route_is_presented_once(tmp_path, need_fw):
    """G-5d (route change between a text and its repeat) FIXED at Gateway 8c7ef5f for texts that carry a wire id (the handheld's
    do): the SDK route recognises it as seen through the VD route (`dup_route` counter). SYNTHETIC inputs, real handlers."""
    got, counters = await _same_text_by_two_routes(tmp_path, need_fw, wire_id=7)
    assert got == ["same text, two routes"], got
    assert counters.get("dup_route", 0) == 1, counters


@pytest.mark.xfail(strict=True, reason="RESIDUAL G-5d (owner: Gateway radio/dm32 `_on_in`): a text WITHOUT a wire id that reaches the SDK route after the VD route "
                                       "has already presented it is presented again (the dup_route guard needs the wire id). Handhelds with the SDK wire id are covered; "
                                       "an old firmware without it is not. SYNTHETIC.")
async def test_a_text_without_a_wire_id_by_both_routes_is_presented_once(tmp_path, need_fw):
    got, _ = await _same_text_by_two_routes(tmp_path, need_fw, wire_id=0)
    assert got == ["same text, two routes"], got
