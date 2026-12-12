# SPDX-License-Identifier: MIT
"""DM32 UI design simulator: navigation, safety rules, screenshot regression (SIMULATION)."""
import pathlib
import sys

import numpy as np
import pytest
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ui_mock"))
import dm32ui as U  # noqa: E402
import gallery  # noqa: E402


def press(s, *keys):
    for k in keys:
        U.key(s, k)
    return s


def test_airband_never_transmits():
    s = press(U.RadioState(), "MENU", "OK", "DOWN", "DOWN", "DOWN", "OK")
    assert s.screen == "airband" and U.AIRBAND[0] <= s.vfo.hz < U.AIRBAND[1]
    for hz in (108_000_000, 118_100_000, 135_975_000):
        s.vfo.hz = hz
        U.key(s, "PTT")
        assert not s.transmitting and "AIRBAND" in s.banner
    # even with the mode set to FM, an airband frequency is refused
    s.vfo.mode = "FM"
    s.vfo.hz = 121_500_000
    U.key(s, "PTT")
    assert not s.transmitting


def test_broadcast_and_rx_only_build_never_transmit():
    s = press(U.RadioState(), "MENU", "OK", "DOWN", "DOWN", "DOWN", "DOWN", "OK")
    assert s.screen == "bcast"
    U.key(s, "PTT")
    assert not s.transmitting and "BROADCAST" in s.banner
    s = U.RadioState(tx_inhibit=True)
    U.key(s, "PTT")
    assert not s.transmitting and "INHIBITED" in s.banner


def test_fm_ptt_and_release():
    s = U.RadioState()
    U.key(s, "PTT")
    assert s.transmitting
    U.key(s, "PTT", down=False)
    assert not s.transmitting


def test_m17_needs_callsign():
    s = U.RadioState(callsign="", active="B")
    U.key(s, "PTT")
    assert not s.transmitting and "CALLSIGN" in s.banner


def test_host_tx_needs_local_confirmation():
    s = U.RadioState()
    U.host_arm_request(s)
    assert s.screen == "host_confirm" and not s.host_tx_armed
    U.key(s, "BACK")
    assert not s.host_tx_armed and not s.host_arm_pending
    U.host_arm_request(s)
    U.key(s, "OK")
    assert s.host_tx_armed
    # disarm is one key on the Host Link screen
    press(s, "MENU", *["DOWN"] * U.MENU.index("Host Link"), "OK", "OK")
    assert not s.host_tx_armed
    # RX-only build: the request does not even open the dialog
    r = U.RadioState(tx_inhibit=True)
    U.host_arm_request(r)
    assert r.screen == "home" and not r.host_arm_pending


def test_navigation_reaches_every_menu_entry_and_back():
    for i, name in enumerate(U.MENU):
        s = press(U.RadioState(), "MENU", *["DOWN"] * i, "OK")
        assert s.screen == U.MENU_TARGET[name]
        U.key(s, "BACK")
        assert s.screen == "menu" and s.cursor == i
        U.key(s, "BACK")
        assert s.screen == "home"
    s = press(U.RadioState(), "MENU", "UP")
    assert s.cursor == len(U.MENU) - 1  # wraps


def test_vfo_tuning_and_swap():
    s = U.RadioState()
    f = s.vfo_a.hz
    press(s, "UP", "UP", "DOWN")
    assert s.vfo_a.hz == f + 12_500
    press(s, "P1")
    assert s.active == "B"


@pytest.mark.parametrize("name,state", gallery.scenarios(), ids=[n for n, _ in gallery.scenarios()])
@pytest.mark.parametrize("theme", ["dark", "light"])
def test_screenshot_regression(name, state, theme):
    state.theme = theme
    got = np.asarray(U.render(state).convert("RGB"), dtype=np.int16)
    gold = np.asarray(Image.open(ROOT / f"tests/golden/ui/{name}_{theme}.png").convert("RGB"), dtype=np.int16)
    assert got.shape == gold.shape == (U.H, U.W, 3)
    diff = np.abs(got - gold).max(axis=2) > 40
    # tolerance for font rasteriser differences between FreeType versions; layout changes exceed it
    assert diff.mean() < 0.01, f"{name}_{theme}: {diff.mean():.3%} of pixels differ"
