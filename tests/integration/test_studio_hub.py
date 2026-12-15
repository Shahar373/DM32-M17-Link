# SPDX-License-Identifier: MIT
"""Phase 16.2 (K11): Studio's start page (offscreen Qt). The service lifecycle itself is tested without Qt in
tests/system/test_studio_services.py; here: the page, its states, navigation, Hebrew right-to-left, and that the main
window keeps every existing tab."""
import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6 import QtCore  # noqa: E402

from m17link_studio import services as SV  # noqa: E402

TABS = ["Dashboard", "Timeline", "Packets", "Frame inspector", "Signal", "SDR research", "SDR monitor (RX)",
        "Communication", "Networking", "CPS", "Radio health", "Messenger", "Link test"]


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setenv("M17LINK_STUDIO_DATA", str(tmp_path))
    return str(tmp_path)


def test_main_window_has_home_first_and_keeps_every_tab(app, base):
    from m17link_studio import app as A
    w = A.MainWindow("dark", services_dir=base)
    try:
        titles = [w.tabs.tabText(i) for i in range(w.tabs.count())]
        assert titles[0] == "Home" and titles[1:] == TABS
        assert w.tabs.currentIndex() == 0
        assert w.go_to("Messenger") and w.tabs.tabText(w.tabs.currentIndex()) == "Messenger"
        w.toggle_language()
        assert w.layoutDirection() == QtCore.Qt.RightToLeft and w.tabs.tabText(0) == "בית"
        assert w.go_to("Messenger")                     # navigation does not depend on the translated title
        w.toggle_language()
        assert w.tabs.tabText(0) == "Home" and w.layoutDirection() == QtCore.Qt.LeftToRight
    finally:
        w.close()


def test_hub_states_banner_and_navigation(app, base):
    from m17link_studio import hub_view as HV
    went = []
    hub = HV.HubView(HV.DARK if hasattr(HV, "DARK") else {"warn": "#fb0", "ok": "#0b0", "bad": "#b00", "dim": "#888"},
                     navigate=went.append, base_dir=base)
    try:
        hub.nav_buttons["messages"].click()
        hub.nav_buttons["receiver"].click()
        assert went == ["Messenger", "SDR monitor (RX)"]
        assert hub.banner.isVisibleTo(hub) and "SIMULATION" in hub.banner.text()
        m = hub.manager.services["map"]
        m._set(SV.RUNNING, "answering health checks", version="1.2.3")
        hub.refresh()
        card = hub.cards["map"]
        assert "Running" in card.state.text() and "SIMULATION" in card.state.text()
        assert card.b_open.isEnabled() and not card.b_start.isEnabled()
        m._set(SV.ERROR, "exited unexpectedly (code 1)")
        hub.refresh()
        assert "Error" in card.state.text() and card.b_start.isEnabled() and not card.b_open.isEnabled()
        hub.set_language("he")
        assert hub.layoutDirection() == QtCore.Qt.RightToLeft
        assert hub.b_sim.text() == "הפעלת סימולציה משולבת" and hub.cards["map"].name.text() == "מפת תחנות"
        assert card.url.layoutDirection() == QtCore.Qt.LeftToRight         # addresses stay left to right
        hub.apply_addresses("192.168.1.20:8020", "", 8418)
        assert hub.manager.services["home"].remote_url == "http://192.168.1.20:8020"
        assert HV.load_settings(base)["map"]["port"] == 8418
        hub.check_components()
        assert "Station Map" in hub.last_message
    finally:
        hub.shutdown()


def test_hub_real_mode_without_address_needs_configuration(app, base):
    from m17link_studio import hub_view as HV
    HV.save_settings(base, {"mode": "real", "home": {"port": SV.free_port()}, "gateway": {"port": SV.free_port()},
                            "map": {"port": SV.free_port()}})
    hub = HV.HubView({"warn": "#fb0", "ok": "#0b0", "bad": "#b00", "dim": "#888"}, base_dir=base)
    try:
        assert hub.manager.mode == "real" and not hub.banner.isVisibleTo(hub)
        st = hub.manager.services["home"].start()
        assert st.state in (SV.CONFIG_REQUIRED, SV.UNAVAILABLE)      # UNAVAILABLE where FastAPI is not installed
        hub.refresh()
        assert hub.cards["home"].state.text() in ("Configuration required", "Unavailable")
    finally:
        hub.shutdown()


def test_hebrew_status_details_and_simulation_tag():
    from m17link_studio import hub_view as H
    assert H.detail_text("answering health checks", "he") == "עונה לבדיקות בריאות"
    assert H.detail_text("stopped (exit code 0)", "he") == "נעצר (קוד יציאה 0)"
    assert H.detail_text("port 8417 is used by another program: using 51234", "he").startswith("פורט 8417")
    assert H.detail_text("answering health checks", "en") == "answering health checks"
    assert H.detail_text("could not start: [Errno 2]", "he") == "could not start: [Errno 2]"   # unknown: unchanged
    assert H.TEXT["he"]["sim_tag"] == "סימולציה" and "Studio" not in H.TEXT["he"]["stop_all"]
    assert set(H.TEXT["en"]) == {k for k in H.TEXT["he"] if not k.startswith("name_")}
