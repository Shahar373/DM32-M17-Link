# SPDX-License-Identifier: MIT
"""GET_DEVICE integration and device roles in the DM32 management view (SIMULATION; the record layout is the contract's)."""
from __future__ import annotations

import asyncio

import pytest
from test_dm32_reliable import FIELD, build, owner_is, send, state
from vgw_fakes import wait_for

from m17link_vgw.radio.dm32 import mgmt


def snap(be):
    return mgmt.snapshot(be)


async def device_ready(be, timeout=10):
    await wait_for(lambda: be.device["rec"] is not None, timeout=timeout, what=f"a device record ({be.device['error']})")


async def fast(be):
    be.DEVICE_POLL_S = 0.3
    be.device["next"] = 0.0


async def test_a_gateway_role_radio_is_healthy_and_the_view_shows_what_the_radio_reported(make_cfg):
    gw, be, _ = await build(make_cfg, "dev_ok", fw={"device_status": True, "device_role": 1})
    try:
        await fast(be)
        await owner_is(be, "gateway")
        await device_ready(be)
        await wait_for(lambda: be.device["rec"].ack_owner == 1, timeout=10, what="the radio reports the hand-over")
        s = snap(be)
        assert s["state"]["link"] == "healthy" and s["state"]["role"] == "GATEWAY"
        v = s["device"]["record"]
        assert v["role"] == "GATEWAY" and v["ack_owner"] == "host" and v["host_role_declared"] == 1 and v["link"] == "connected"
        assert s["device"]["fresh"] is True and s["simulated"] is True            # never presented as a physical device
        assert s["reliable"]["owner"] == "gateway"
    finally:
        await gw.stop()


@pytest.mark.parametrize("role,name", [(0, "HANDHELD"), (2, "PC / TERMINAL")])
async def test_a_radio_the_operator_set_to_another_role_is_never_declared_a_gateway(make_cfg, role, name):
    gw, be, _ = await build(make_cfg, f"dev_role{role}", fw={"device_status": True, "device_role": role})
    try:
        await fast(be)
        await device_ready(be)
        await asyncio.sleep(1.5)
        s = snap(be)
        assert s["state"]["role"] == name
        assert be.world.gateway_radio.role_log == []                              # the Gateway never claimed the gateway role
        assert be.capabilities().reliable_owner == "none" and "not GATEWAY" in be.capabilities().reliable_reason
        assert be.adapter.m.send_receipts is True                                 # the radio keeps acknowledging
    finally:
        await gw.stop()


async def test_the_operator_changing_the_role_takes_the_ownership_back_at_once(make_cfg):
    gw, be, _ = await build(make_cfg, "dev_switch", fw={"device_status": True, "device_role": 1})
    try:
        await fast(be)
        await owner_is(be, "gateway")
        be.sim_action("role", 0)                                                  # the operator turns the radio back to Handheld
        await wait_for(lambda: be.capabilities().reliable_owner == "none", timeout=10, what="ownership returned")
        await wait_for(lambda: be.world.gateway_radio.host_role == 0, timeout=10, what="the role was withdrawn")
        assert snap(be)["state"]["role"] == "HANDHELD"
    finally:
        await gw.stop()


async def test_older_firmware_without_the_device_record_is_limited_not_healthy_and_role_unknown(make_cfg):
    gw, be, _ = await build(make_cfg, "dev_old", fw={})                          # bits 10 + 12, no bit 13
    try:
        await asyncio.sleep(1.5)
        s = snap(be)
        assert s["state"]["link"] == "limited" and "DEVICE_STATUS" in s["state"]["why"] and s["state"]["role"] == "UNKNOWN"
        assert s["device"]["supported"] is False and s["device"]["record"] is None and be.device["polls"] == 0
        feats = {f["key"]: f for f in s["features"]}
        assert feats["device_status"]["supported"] is False and feats["device_status"]["reason"]
    finally:
        await gw.stop()


async def test_a_short_record_leaves_the_ownership_block_unknown(make_cfg):
    gw, be, _ = await build(make_cfg, "dev_short", fw={"device_status": True})
    try:
        be.world.gateway_radio.dev_mode = "short"
        await fast(be)
        await wait_for(lambda: be.device["rec"] is not None and be.device["rec"].length == 69, timeout=10, what="a 69-byte record")
        v = snap(be)["device"]["record"]
        assert v["record_bytes"] == 69 and v["ack_owner"] is None and v["link"] is None and v["link_why"] is None
        assert v["role"] == "GATEWAY"                                             # the core fields are known
    finally:
        await gw.stop()


@pytest.mark.parametrize("mode,why", [("incomplete", "incomplete record"), ("badversion", "unknown record version")])
async def test_an_incomplete_or_foreign_record_is_refused_and_shown_as_unknown(make_cfg, mode, why):
    gw, be, _ = await build(make_cfg, f"dev_{mode}", fw={"device_status": True})
    try:
        be.world.gateway_radio.dev_mode = mode
        await fast(be)
        await wait_for(lambda: be.device["refused"] >= 1, timeout=10, what="the record was refused")
        s = snap(be)
        assert s["device"]["record"] is None and why in s["device"]["error"]
        assert s["state"]["link"] == "unknown" and s["state"]["role"] == "UNKNOWN"
        assert be.capabilities().reliable_owner == "none"                         # no claim on a record that cannot be read
    finally:
        await gw.stop()


async def test_a_radio_that_stops_answering_goes_stale_and_the_gateway_withdraws(make_cfg):
    gw, be, _ = await build(make_cfg, "dev_stale", fw={"device_status": True})
    try:
        await fast(be)
        await owner_is(be, "gateway")
        be.DEVICE_POLL_S = 0.2
        be.world.gateway_radio.dev_mode = "silent"
        await wait_for(lambda: snap(be)["state"]["link"] == "stale", timeout=15, what="stale")
        assert snap(be)["device"]["record"] is not None or snap(be)["device"]["fresh"] is False
        await wait_for(lambda: be.capabilities().reliable_owner == "none", timeout=10, what="no ownership on a stale record")
    finally:
        await gw.stop()


async def test_unknown_opcode_is_not_retried_in_a_loop(make_cfg):
    gw, be, _ = await build(make_cfg, "dev_unk", fw={"device_status": True})
    try:
        be.world.gateway_radio.dev_mode = "unknown_opcode"
        await fast(be)
        await wait_for(lambda: be.device["supported"] is False, timeout=10, what="marked unsupported")
        n = be.world.gateway_radio.dev_polls
        await asyncio.sleep(1.5)
        assert be.world.gateway_radio.dev_polls == n
    finally:
        await gw.stop()


# ---- connection states ----------------------------------------------------------------------------------------------------
async def test_cable_disconnect_reconnect_and_host_restart(make_cfg):
    gw, be, _ = await build(make_cfg, "dev_conn", fw={"device_status": True})
    try:
        await fast(be)
        await owner_is(be, "gateway")
        be.sim_action("unplug", True)
        await wait_for(lambda: snap(be)["state"]["link"] == "disconnected", timeout=15, what="disconnected")
        s = snap(be)
        assert s["serial"]["connected"] is False and s["state"]["role"] == "UNKNOWN" and be.capabilities().reliable_owner == "none"
        be.sim_action("unplug", False)
        await wait_for(lambda: be.state == "connected", timeout=20, what="reconnected")
        await wait_for(lambda: snap(be)["state"]["link"] == "healthy", timeout=20, what="healthy again")
        await owner_is(be, "gateway", timeout=20)                                 # the role is declared again by itself
        before = len(be.world.gateway_radio.role_log)
        await be.restart_host_link()                                              # the Gateway host restarted
        await wait_for(lambda: be.state == "connected", timeout=20, what="connected after the host restart")
        await owner_is(be, "gateway", timeout=20)
        assert len(be.world.gateway_radio.role_log) > before                      # a new session declared it again
    finally:
        await gw.stop()


async def test_firmware_that_is_not_m17link_is_unsupported_not_online(make_cfg):
    from m17link_vgw.core.gateway import Gateway
    from m17link_vgw.radio.dm32.simulated import Dm32SimBackend
    from test_dm32_reliable import cfg_rel
    cfg = cfg_rel(make_cfg, "dev_plain_tnc")
    be = Dm32SimBackend(cfg, stations=(FIELD,))
    be.world.gateway_radio.cfg.control_ext = False                               # a plain KISS TNC: no M17Link control answers
    gw = Gateway(cfg, backend=be)
    await gw.start()
    try:
        await wait_for(lambda: snap(be)["state"]["link"] == "unsupported_firmware", timeout=15, what="unsupported firmware")
        s = snap(be)
        assert s["serial"]["connected"] is False and s["identity"]["supported"] is False and s["identity"]["problem"]
    finally:
        await gw.stop()


# ---- PR #53: message identity and receipt evidence (93-byte record) --------------------------------------------------------
async def test_the_93_byte_record_shows_the_message_identity_the_radio_was_handed_never_aired_or_delivered(make_cfg):
    gw, be, field = await build(make_cfg, "ident", fw={"device_status": True, "device_role": 1, "identity": True})
    try:
        await fast(be)
        await owner_is(be, "gateway")
        mid = send(gw)
        await wait_for(lambda: state(gw, mid) == "ACKNOWLEDGED", timeout=20, what="ACKNOWLEDGED")
        wire = gw.messages.get(mid)["evidence"]["reliable"]["wire_id"]
        await wait_for(lambda: be.device["rec"] is not None and be.device["rec"].length == 93
                       and be.device["rec"].to_view()["last_receipt"] not in (None, {"heard": False}), timeout=15, what="a 93-byte record with a receipt")
        s = snap(be)
        rec = s["device"]["record"]
        assert rec["record_bytes"] == 93
        hp = rec["last_host_packet"]
        assert hp["vd_id"] == wire and hp["queued"] is True and hp["aired"] is None and hp["delivered"] is None
        assert rec["last_receipt"]["acked_id"] == wire and rec["last_receipt"]["result"] == "ok"
        chk = s["device"]["identity_check"]
        assert chk["agree"] is True and chk["gateway_last"]["vd_id"] == wire
        assert "not transmitted" in chk["meaning"]
        assert gw.messages.get(mid)["state"] == "ACKNOWLEDGED"                    # only the receipt, never the queued flag, decides this
    finally:
        await gw.stop()


async def test_an_older_74_byte_radio_leaves_identity_unknown_and_the_check_unknown(make_cfg):
    gw, be, field = await build(make_cfg, "ident74", fw={"device_status": True, "device_role": 1})
    try:
        await fast(be)
        await owner_is(be, "gateway")
        mid = send(gw)
        await wait_for(lambda: state(gw, mid) == "ACKNOWLEDGED", timeout=20, what="ACKNOWLEDGED")
        await wait_for(lambda: be.device["rec"] is not None, timeout=10, what="a record")
        s = snap(be)
        assert s["device"]["record"]["record_bytes"] == 74 and s["device"]["record"]["last_host_packet"] is None
        assert s["device"]["identity_check"]["agree"] is None
    finally:
        await gw.stop()
