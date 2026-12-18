# SPDX-License-Identifier: MIT
"""The opt-in oldsdr laboratory profile (HOST): it loads, matches the operator's reference configuration, keeps every
safety default, and changes no global default."""
from __future__ import annotations

import os
import sys

import pytest

from m17link_vgw.config import Config, load
from m17link_vgw.radio.modem import M17Demodulator, sdr_modem_parts

PROFILE = os.path.join(os.path.dirname(__file__), "..", "..", "deployment", "raspberry-pi", "profiles", "oldsdr-lab.toml")


@pytest.fixture(scope="module")
def prof() -> Config:
    return load(PROFILE)


def test_profile_matches_the_operators_reference(prof):
    r, p = prof.radio, prof.radio.pluto
    assert (r.backend, r.receiver, r.frequency_hz, r.can) == ("pluto", "modem", 431_850_000, 0)
    assert (p.rx_gain_mode, p.rx_gain_db) == ("manual", 40.0)
    assert (p.rx_rf_bandwidth_hz, p.tx_rf_bandwidth_hz) == (200_000, 200_000)
    assert (p.lo_offset_hz, p.rx_freq_correction_hz, p.tx_freq_correction_hz) == (50_000, 0, 3600)
    assert p.sample_rate == 1_000_000
    assert prof.gateway.callsign == "SHAHAR-2"


def test_profile_lo_convention_equals_the_lab_scripts_lo(prof):
    # lab script: p.rx_lo = FREQ - 50000 (readback 431799998 Hz); gateway: rx_lo = frequency - lo_offset + rx_correction
    r, p = prof.radio, prof.radio.pluto
    assert r.frequency_hz - p.lo_offset_hz + p.rx_freq_correction_hz == 431_800_000
    # the receiver is constructed with offset = FREQ - actual_lo: here the nominal one, within the 2 Hz readback error
    assert abs((r.frequency_hz - 431_799_998) - p.lo_offset_hz) <= 2


def test_profile_keeps_every_safety_default(prof):
    assert prof.radio.tx_enabled is False
    assert prof.autonomy.enabled is False
    assert prof.telegram.mode == "mock"
    assert prof.location.sharing_enabled is False
    assert prof.security.auth_required is True
    assert prof.simulation.enforce_arming is False and prof.physical is True


def test_profile_changes_no_global_default(make_cfg):
    d = make_cfg()
    assert d.radio.receiver == "baseline" and d.radio.tx_enabled is False
    p = d.radio.pluto
    assert (p.rx_gain_mode, p.lo_offset_hz, p.tx_freq_correction_hz, p.rx_freq_correction_hz) == \
        ("slow_attack", 100_000, 0, 0)
    assert (p.rx_rf_bandwidth_hz, p.tx_rf_bandwidth_hz, p.sample_rate) == (200_000, 200_000, 1_000_000)


@pytest.mark.skipif(sdr_modem_parts() is None, reason="m17link_sdr without ModemReceiver")
def test_profile_receiver_is_the_modem_with_afc_and_8_khz(prof):
    dem = M17Demodulator(prof.radio.pluto.sample_rate, prof.radio.pluto.lo_offset_hz, lambda f: None,
                         receiver=prof.radio.receiver)
    try:
        assert dem.receiver_active == "modem"
        assert dem.rx.afc_enabled is True and dem.rx.max_cfo == 8000.0       # the lab's ModemReceiver(afc=True, max_cfo_hz=8000)
    finally:
        dem.close()


def test_profile_opens_the_pluto_as_configured(prof, monkeypatch):
    from vgw_fakes import fake_adi_module
    from m17link_vgw.radio import pluto
    monkeypatch.setitem(sys.modules, "adi", fake_adi_module())
    dev = pluto.PlutoDevice(prof, rx=True)
    dev.open()
    s = dev.sdr
    assert s.rx_lo == 431_800_000 and s.tx_lo == 431_853_600
    assert s.gain_control_mode_chan0 == "manual" and s.rx_hardwaregain_chan0 == 40.0
    assert s.rx_rf_bandwidth == 200_000 and s.tx_rf_bandwidth == 200_000 and s.sample_rate == 1_000_000


# ---- the clean hardware profile and the simulation profile (install.sh --profile) ----------------------------------
import pathlib as _pl

import pytest as _pytest

from m17link_vgw.config import load as _load

_PROF = _pl.Path(__file__).resolve().parents[2] / "deployment" / "raspberry-pi" / "profiles"


@_pytest.mark.parametrize("name", ["oldsdr-sim", "oldsdr-hardware", "oldsdr-lab"])
def test_every_profile_loads_and_keeps_the_safety_defaults(name):
    c = _load(str(_PROF / f"{name}.toml"), {})
    assert c.location.sharing_enabled is False
    assert c.autonomy.enabled is False
    assert c.telegram.mode == "mock"
    assert c.messaging.reliable.enabled is False
    if name != "oldsdr-sim":
        assert c.radio.backend == "pluto" and c.radio.tx_enabled is False


def test_hardware_profile_is_clean_and_sim_profile_is_not_physical():
    hw = _load(str(_PROF / "oldsdr-hardware.toml"), {})
    assert hw.radio.receiver == "baseline" and hw.radio.pluto.tx_freq_correction_hz == 0
    lab = _load(str(_PROF / "oldsdr-lab.toml"), {})
    assert lab.radio.pluto.tx_freq_correction_hz == 3600 and lab.radio.receiver == "modem"
    sim = _load(str(_PROF / "oldsdr-sim.toml"), {})
    assert sim.radio.backend == "simulator"
