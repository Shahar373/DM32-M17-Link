# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 25A home design E.3: the meter's logic (always) and the simulator checks (when the RF tree is prepared).

HOST and SIMULATION only: nothing here touches a radio.
  python -m pytest -q tests/home-e3
"""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
# Phase 25.1: the prepared tree as build_profiles.sh finds it (M17LINK_FW_TREE), and M17LINK_REQUIRE_SIM=1 (CI) turns
# a missing tree into a failure instead of a skip, as tests/messenger-ui does
TREE = os.environ.get("M17LINK_FW_TREE") or os.path.join(ROOT, "firmware", "_work", "pr")
HOST = os.path.join(TREE, "tests", "host")
REQUIRE = os.environ.get("M17LINK_REQUIRE_SIM") == "1"


def _no_tree(why="RF tree not prepared (firmware/scripts/build_profiles.sh --prepare)"):
    if REQUIRE:
        pytest.fail("M17LINK_REQUIRE_SIM=1: " + why)
    pytest.skip(why)
E3 = os.path.join(ROOT, "firmware", "rf_tree", "core", "ui", "m17l_home_e3.c")


def test_meter_logic(tmp_path):
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        _no_tree("no C compiler")
    exe = tmp_path / "e3meter"
    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I",
                    os.path.join(ROOT, "firmware", "rf_tree", "core", "ui"),
                    os.path.join(ROOT, "tests", "home-e3", "test_e3_meter.c"), "-o", str(exe)], check=True)
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert " 0 failed" in r.stdout


def test_uses_only_existing_keys():
    """E.3 adds no translation key: every image other than E.3's stays byte-identical (i18n slots)"""
    import re
    src = open(E3, encoding="utf-8").read()
    keys = set(re.findall(r"\bTR\(([A-Z0-9_]+),", src))
    po = open(os.path.join(TREE, "core", "ui", "lang", "he.po"), encoding="utf-8").read() \
        if os.path.isdir(HOST) else None
    if po is None:
        _no_tree()
    missing = [k for k in sorted(keys) if f'msgctxt "{k}"' not in po]
    assert not missing, missing


def test_no_transmit_calls():
    """the home only reads: no call that keys the transmitter, changes the channel or writes a setting"""
    src = open(E3, encoding="utf-8").read()
    for bad in ("radio_ptt", "radio_tx", "ui_svc_setting_set", "radio_set_channel", "ui_svc_tune", "ptt_",
                "malloc", "calloc", "realloc"):
        assert bad not in src, bad


def test_simulator_checks():
    if not os.path.isdir(HOST):
        _no_tree()
    r = subprocess.run(["make", "-s", "-C", HOST, "run-m17l-home-e3"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]


# Each case: a uiSim script on the E.3 build (SYNTHETIC data) with its expectations. HOST + SIMULATION
B = "m17 dlmode:m17 m17tx:3,ALL rssi:-101"
SEND = "wait:400 ok 8 down down down down down down down ok ok down ok down ok down down down down ok wait:2000"
CASES = {
    # no clock without a fix; with the board's GPS off; the GPS's UTC time with a fix
    "clock_none": f"{B} wait:500 expect:hides=UTC",
    "clock_search": f"{B} gps:search wait:500 expect:hides=UTC",
    "clock_fix": f"{B} gps:fix wait:500 expect:shows=12:35_UTC",
    # the meter's words
    "meter_quiet": f"{B} wait:500 expect:shows=-101_dBm expect:hides=Receiving",
    "meter_none": f"{B} rssi:0 wait:500 expect:shows=--_dBm",
    "meter_asleep": f"{B} rxsleep:on wait:500 expect:shows=Power_saving expect:shows=--_dBm",
    "meter_rx": f"{B} rssi:-78 m17rx:4X1ABC,ALL,3,voice wait:500 expect:shows=Receiving expect:shows=-78_dBm",
    "meter_tx": f"{B} pttdown wait:1500 expect:shows=left_of expect:hides=dBm pttup",
    # messages: nothing invented, SENT never shown as delivered
    "inbox_empty": f"{B} wait:500 expect:shows=No_messages_yet expect:shows=Nobody_yet",
    "awaiting": f"{B} m17lq:full m17apps:report,4X1ABC m17apps:msg,4X1ABC,QRV {SEND} long:back wait:600 "
                "expect:screen=home expect:shows=awaiting_receipt expect:hides=delivered",
    "delivered": f"{B} m17lq:full m17apps:report,N0PEER m17apps:msg,N0PEER,QSL? {SEND} long:back wait:600 "
                 "expect:screen=home expect:shows=delivered",
    "failed": f"{B} m17lq:full m17apps:report,4X1ABC m17apps:msg,4X1ABC,QRV m17apps:fail,busy {SEND} long:back "
              "wait:600 expect:screen=home expect:shows=channel_busy expect:hides=delivered",
    "unread": f"{B} m17apps:msg,4X1ABC,QRV wait:500 expect:shows=1_new expect:shows=QRV",
    # last heard and its average, only with the collector's data
    "heard_avg": f"{B} m17lq:full m17apps:report,4X1ABC wait:500 expect:shows=Average_from_4X1ABC",
    "heard_noavg": f"{B} m17lq:none m17apps:report,4X1ABC wait:500 expect:shows=4X1ABC expect:hides=Average",
    # modes
    "mode_m17": f"{B} wait:500 expect:shows=CAN_3 expect:shows=V_3200",
    "mode_dmr": "dlmode:dmr wait:500 expect:shows=CC1 expect:shows=TS1",
    "mode_fm": "dlmode:fm wait:500 expect:shows=25k",
    # Phase 25.1: the digits being typed stay visible while an M17 stream is received (E.3 yields to draw_place)
    "entry_during_rx": "dlvfo:145500000 dlmode:m17 rssi:-90 m17rx:4X1ABC,ALL,3,voice wait:500 4 3 wait:300 "
                       "expect:shows=43",
    "mode_am": "dlvfo:124500000 airam:on wait:500 expect:shows=Air_Band_AM expect:shows=RX_only",
    "vfo": "dlvfo:145500000 wait:500 expect:shows=VFO_A expect:shows=Step_25k",
    "host": f"{B} m17host:host wait:500 expect:shows=Host_Linked",
    "host_armed": f"{B} m17host:armed wait:500 expect:shows=Host_TX_armed",
    "empty_name": f"{B} chname:- wait:500 expect:shows=CH_",
    # the home is display only: none of these change the channel or the frequency
    "display_only": f"{B} rssi:-78 m17rx:4X1ABC,ALL,3,voice wait:500 m17end m17apps:msg,4X1ABC,QRV wait:500 "
                    "expect:screen=home expect:shows=453.625",
}


@pytest.fixture(scope="module")
def e3_sim():
    if not os.path.isdir(HOST):
        _no_tree()
    r = subprocess.run(["make", "-s", "-C", HOST, "uiSimHomeE3"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "warning" not in r.stderr, r.stderr
    return os.path.join(HOST, "uiSimHomeE3")


@pytest.mark.parametrize("name", sorted(CASES))
def test_e3_state(e3_sim, name, tmp_path):
    r = subprocess.run([e3_sim, "--geom", "240x320", "--map", "D", "--script", CASES[name],
                        "--out", str(tmp_path / f"{name}.png")], cwd=HOST, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
