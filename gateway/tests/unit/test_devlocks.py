# SPDX-License-Identifier: MIT
"""K17: the vehicle gateway takes the shared M17Link device locks, also in the Phase 10 gateway's lock directory, so
two gateways installed side by side never open the same radio. HOST tests with a fake Pluto (no hardware)."""
from __future__ import annotations

import os
import sys

import pytest

from m17link.devlock import DeviceLock, key_for
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio import devlocks
from vgw_fakes import fake_adi_module, wait_for


@pytest.fixture
def fake_adi(monkeypatch):
    monkeypatch.setitem(sys.modules, "adi", fake_adi_module())


def test_wanted_keys(make_cfg, tmp_path):
    p10 = tmp_path / "phase10-run"
    p10.mkdir()
    shared = os.environ["M17LINK_RUN_DIR"]
    cfg = make_cfg(radio={"backend": "pluto", "extra_lock_dirs": [str(p10), str(tmp_path / "missing")],
                          "pluto": {"uri": "usb:1.4.5"}})
    k = key_for("pluto", args="usb:1.4.5")
    assert devlocks.wanted(cfg) == [(shared, k), (str(p10), k)]         # a missing directory is skipped
    cfg = make_cfg(radio={"backend": "split_sdr", "extra_lock_dirs": [],
                          "split_sdr": {"rx_source": "sdrconnect", "rx_args": "ws://127.0.0.1:5454"}})
    assert [k for _, k in devlocks.wanted(cfg)] == [key_for("sdrconnect", host="127.0.0.1", port=5454),
                                                    key_for("pluto", args=cfg.radio.pluto.uri)]
    # the DM32 transport locks its port in the shared directory itself: only the Phase 10 directory is added here
    cfg = make_cfg(radio={"backend": "dm32", "extra_lock_dirs": [str(p10)], "dm32": {"port": "/dev/ttyACM7"}})
    assert devlocks.wanted(cfg) == [(str(p10), "ttyACM7")]
    assert devlocks.wanted(make_cfg(radio={"backend": "simulator"})) == []


def test_claim_is_all_or_nothing(make_cfg, tmp_path):
    p10 = tmp_path / "phase10-run"
    p10.mkdir()
    cfg = make_cfg(radio={"backend": "pluto", "extra_lock_dirs": [str(p10)]})
    key = key_for("pluto", args=cfg.radio.pluto.uri)
    other = DeviceLock(str(p10), key, "m17link-gateway").acquire()      # the Phase 10 gateway holds the radio
    try:
        c = devlocks.Claim(cfg)
        why = c.take()
        assert "m17link-gateway" in why and c.held == []                 # the shared-dir lock was given back
    finally:
        other.release()
    assert c.take() == "" and len(c.held) == 2
    c.release()
    assert c.held == []


async def test_gateway_waits_for_a_busy_radio_and_opens_it_when_free(make_cfg, tmp_path, fake_adi, monkeypatch):
    monkeypatch.setattr(Gateway, "CLAIM_RETRY_S", 0.05)
    cfg = make_cfg(radio={"backend": "pluto", "extra_lock_dirs": [],
                          "pluto": {"sample_rate": 1_000_000, "lo_offset_hz": 100_000}})
    other = DeviceLock(os.environ["M17LINK_RUN_DIR"], key_for("pluto", args=cfg.radio.pluto.uri),
                       "m17link_sdr run").acquire()
    gw = Gateway(cfg)
    await gw.start()
    try:
        assert gw.backend.state == "unavailable" and "m17link_sdr run" in gw.backend.last_error
        assert any("in use by another program" in r["message"]
                   for r in gw.db.all("SELECT message FROM events WHERE kind='radio'"))
        other.release()
        await wait_for(lambda: gw.backend.state == "connected", what="radio opened after the lock was released")
        assert len(gw.claim.held) == 1
    finally:
        await gw.stop()
    assert gw.claim.held == []
