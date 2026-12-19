# SPDX-License-Identifier: MIT
"""DM32 management view (radio/dm32/mgmt.py, GET /api/v1/radio/dm32) against the SIMULATED DM32 (Phase 10 virtual radio) and with no
radio at all. SIMULATION: no serial port is opened, nothing is transmitted."""
from __future__ import annotations

import pytest
from vgw_fakes import wait_for

from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.dm32 import Dm32SerialBackend, mgmt
from m17link_vgw.radio.dm32.simulated import Dm32SimBackend


def cfg_dm32(make_cfg, sub, **kw):
    return make_cfg(sub, radio={"backend": "dm32", "tx_enabled": True}, **kw)


async def test_the_snapshot_of_a_connected_simulated_dm32(make_cfg):
    cfg = cfg_dm32(make_cfg, "m1")
    be = Dm32SimBackend(cfg)
    gw = Gateway(cfg, backend=be)
    await gw.start()
    try:
        await wait_for(lambda: be.state == "connected", timeout=10, what="connected")
        await wait_for(lambda: be.channel_state().busy is not None, timeout=10, what="channel report")
        s = mgmt.snapshot(be)
        assert s["simulated"] is True and s["serial"]["connected"] and s["serial"]["baudrate"] == 115200
        assert s["identity"]["supported"] and s["identity"]["firmware"] and s["kiss"]["protocol_version"]
        caps = {c["name"]: c["reported"] for c in s["capabilities"]}
        assert caps["TX_PACKET"] and caps["SIMULATION"] and not caps["VOICE_3200"]
        f = {x["key"]: x for x in s["features"]}
        assert f["channel"]["supported"] and f["channel"]["used"]
        for k in ("voice", "gps_position", "signal_quality", "inbound_metadata"):
            assert not f[k]["supported"] and f[k]["reason"], k                       # unsupported is explicit, with a reason
        assert not f["reliable_ownership"]["used"]
        assert s["channel"]["reported"] and s["last_communication"]["age_s"] is not None
        assert s["authorization"]["tx_enabled_in_config"] and s["role"]["declared"] == "none"
    finally:
        await gw.stop()


async def test_rc1_firmware_without_a_channel_report_is_shown_as_such(make_cfg):
    cfg = cfg_dm32(make_cfg, "m2")
    be = Dm32SimBackend(cfg, report_channel=False)
    gw = Gateway(cfg, backend=be)
    await gw.start()
    try:
        await wait_for(lambda: be.state == "connected", timeout=10, what="connected")
        s = mgmt.snapshot(be)
        f = {x["key"]: x for x in s["features"]}
        assert not s["channel"]["reported"] and not f["channel"]["supported"] and "G1" in f["channel"]["reason"]
    finally:
        await gw.stop()


def test_a_radio_that_is_not_connected_is_never_shown_online(make_cfg):
    cfg = cfg_dm32(make_cfg, "m3")
    be = Dm32SerialBackend(cfg)                               # never started: no adapter, no port opened
    s = mgmt.snapshot(be)
    assert s["serial"]["connected"] is False and s["identity"]["model"] is None and s["simulated"] is False
    assert all(x["reason"] == "the DM32 is not connected" for x in s["features"] if not x["supported"])
    assert s["connection"]["disconnect_reason"] is None or isinstance(s["connection"]["disconnect_reason"], str)
    assert s["last_communication"]["at"] is None


def test_the_reliable_bit_is_named_and_does_not_change_ownership():
    caps = 1 << 12 | 1 << 8 | 1 << 3 | 1 << 1
    f = {x["key"]: x for x in mgmt.features(caps, {"channel_busy": False}, True, role_declared=False)}
    assert f["reliable_ownership"]["supported"] and not f["reliable_ownership"]["used"]
    assert next(c for c in mgmt.capability_list(caps) if c["bit"] == 12) == {"bit": 12, "name": "RELIABLE", "reported": True}


def test_validation_is_static_and_refuses_unsafe_values(tmp_path):
    v = mgmt.validate_config("/dev/does-not-exist", 9600, str(tmp_path))
    names = {c["check"]: c for c in v["checks"]}
    assert not v["ok"] and not names["baudrate"]["ok"] and not names["port_exists"]["ok"] and names["lock_dir"]["ok"]
    assert "not opened" in v["note"]
    assert mgmt.validate_config("ttyUSB0", 115200)["checks"][1]["ok"] is False
