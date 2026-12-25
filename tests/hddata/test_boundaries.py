# SPDX-License-Identifier: MIT
"""HOST. What HD DATA must not touch: firmware profiles outside the locked laboratory, the DATA ONLY receiver, real radios, and its own documents' numbers."""
import re
import subprocess
import sys

from conftest import ROOT
from m17link_hd import rawif

BUILD = (ROOT / "firmware/scripts/build_profiles.sh").read_text()


def test_the_data_only_receiver_is_enabled_nowhere_new():
    """Profiles that switch it on were there before HD DATA; the current FP2 image switches it off."""
    on = re.findall(r"^\t([\w-]+)\)[^\n]*CONFIG_M17LINK_DATAONLY=y(?!/)", BUILD, re.M)
    assert sorted(on) == ["m17link-preview-rc21", "m17link-preview-reliable-dataonly"]
    assert re.search(r"m17link-preview-rc2-fp2\)[^\n]*DATAONLY=y/CONFIG_M17LINK_DATAONLY=n/", BUILD)
    assert "#define M17L_DATAONLY 0" in (ROOT / "firmware/apps/m17l_aplmin.h").read_text()


OURS = {"rf_tree/core/m17hd": None, "rf_tree/core/m17link": None, "rf_tree/core/ui": {"m17l_home.c", "m17l_home_e3.c"}, "rf_tree/m17link_apps": {"m17l_rf_apps.h", "m17l_rf_glue.c", "m17l_msgr.h", "m17l_msgr.c"},
        "apps": {"m17l_pool.h", "m17l_home.c", "m17l_home_e3.c", "m17l_msgr.h", "m17l_msgr.c"},
        "host_interface": {"m17link_port.c", "m17link_port.h", "m17_tnc.c", "m17_tnc.h"},
        "scripts": {"build_profiles.sh", "sync_tree.sh"}, "overlays": {"2100-m17link-fp3-hd-lab.patch", "2200-m17link-fp3-full.patch", "3100-m17link-fp31-dedicated.patch", "3200-m17link-fp31-nav4.patch", "3300-m17link-fp31-role.patch",
                     "3400-m17link-fp31-cps-gate.patch"}}


def firmware_files():
    fw = ROOT / "firmware"
    for f in fw.rglob("*"):
        if "_work" not in f.parts and f.is_file() and f.suffix in (".c", ".h", ".sh", ".py", ".patch", ".mk", ".txt", ".json", ""):
            yield f.relative_to(fw), f.read_text(errors="replace")


def test_only_fp3_knows_hd_data():
    """Where HD DATA is in the radio's C code, is a closed list; everything outside is as before."""
    for f, t in firmware_files():
        if re.search(r"hdmin|HD_RAW|(?<!WIT)HDRAW|m17link_hd|HD_DATA", t):
            names = OURS.get(str(f.parent), set())
            assert names is None or f.name in names, f


def variables(profile):
    r = subprocess.run([str(ROOT / "firmware/scripts/build_profiles.sh"), "--vars", profile], capture_output=True, text=True)
    return set(r.stdout.split())


def test_two_profiles_have_it_and_one_of_them_cannot_send():
    """HD_DATA needs either the transmit lock or HD_TX; the laboratory image keeps its lock."""
    on = re.findall(r"^\t([\w-]+)\)[^\n]*CONFIG_M17LINK_HD_DATA=y", BUILD, re.M)
    assert on == ["m17link-fp3-hd-lab", "m17link-fp3-full"]
    lab, full = map(variables, on)
    assert {"CONFIG_M17LINK_RF_LOCK=y", "CONFIG_M17LINK_TX_GUARD=y", "CONFIG_STUB_ENTRY=n"} <= lab and "CONFIG_M17LINK_HD_TX=y" not in lab
    assert {"CONFIG_M17LINK_HD_TX=y", "CONFIG_M17LINK_TX_GUARD=y", "CONFIG_STUB_ENTRY=n"} <= full and "CONFIG_M17LINK_RF_LOCK=y" not in full
    assert re.findall(r"^\t([\w-]+)\)[^\n]*CONFIG_M17LINK_HD_TX=y", BUILD, re.M) == ["m17link-fp3-full"]
    rules = (ROOT / "firmware/overlays/2100-m17link-fp3-hd-lab.patch").read_text()
    assert all(re.search(rf"#define CONFIG_M17LINK_{n}\s+0\n", rules) for n in ("HD_DATA", "HD_SELF", "RF_LOCK"))


def test_the_sending_half_is_in_the_link_and_the_self_test_only():
    for f, t in firmware_files():
        if re.search(r"\bhdm_tx_\w+\(|\bm17hd_frame_\w+\(", t):
            assert f.name in ("m17hd_self.c", "m17hd_frame.c", "m17hd_frame.h", "m17hd_link.c"), f


def test_a_computer_sends_through_a_real_radio_only_when_its_program_says_so():
    src = (ROOT / "hddata/m17link_hd/rawif.py").read_text()
    assert src.count("HOST_RADIO_TX_ENABLED = False") == 1 and rawif.HOST_RADIO_TX_ENABLED is False
    assert not re.search(r"environ|getenv", src)


def test_demo_runs():
    env = {"PYTHONPATH": f"{ROOT / 'hddata'}:{ROOT / 'host/sdk/python'}", "PATH": "/usr/bin:/bin", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-m", "m17link_hd", "--link", "weak"], env=env, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "DELIVERED" in r.stdout and "received whole: True" in r.stdout, r.stderr


def test_the_comparison_tables_are_the_result_files():
    r = subprocess.run([sys.executable, str(ROOT / "hddata/bench/tables.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
