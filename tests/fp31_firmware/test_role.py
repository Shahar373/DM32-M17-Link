# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""The automatic role (docs/fp31/s3/ROLE.md). HOST: the real role, port and TNC code on a made-up radio. SIMULATION: its screens."""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ui_crawl  # noqa: E402

HI = ROOT / "firmware/host_interface"
SRC = [HI / f for f in ("m17link_autorole.c", "m17link_role.c", "m17link_port.c", "m17_tnc.c")] + sorted((ROOT / "host/kiss/src").glob("*.c"))
INC = ["-I", str(HI), "-I", str(ROOT / "host/kiss/include")]
CC = shutil.which("gcc") or shutil.which("cc")
needs_cc = pytest.mark.skipif(CC is None, reason="no C compiler")
TREE = pathlib.Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr"))
HOST = TREE / "tests/host"
have = (HOST / "Makefile").exists() and "CONFIG_M17LINK_ROLE_AUTO" in (HOST / "Makefile").read_text()
needs_tree = pytest.mark.skipif(not have, reason="no prepared firmware tree with overlay 3300")


def build(tmp_path, *args):
    out = tmp_path / "t"
    r = subprocess.run([CC, "-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", *INC, "-o", str(out), *map(str, args)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]
    return out


@needs_cc
def test_the_role_on_the_real_port_and_tnc(tmp_path):
    """Evidence, attach and disconnect, stale and invalid sessions, manual choices, a busy radio, local PTT, no replay, one owner of the
    receipts, restarts and power cuts (a simulated store), and 200,000 random steps"""
    exe = build(tmp_path, "-fsanitize=address,undefined", "-fno-sanitize-recover=all", ROOT / "tests/fp31_firmware/native/test_autorole.c", *SRC)
    r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and " 0 failures" in r.stdout, r.stdout + r.stderr[-2000:]


@needs_cc
@pytest.mark.parametrize("old,new", [
    ("if (call != port->tnc.cfg.own_src) return M17L_ATTACH_CALLSIGN;", ""),
    ("if (!port->tnc.declared) return M17L_ATTACH_NOT_DECLARED;", ""),
    ("if (!m17_tnc_present(&port->tnc, M17_TNC_PRESENT_MS)) return M17L_ROLEWHY_STALE;", ""),
    ("again = nonce == 0 || nonce == a->last_nonce;", "again = false;"),
    ("a->hold = true;", ""),
    ("if (policy != a->policy) m17l_port_disarm(port);", ""),
    ("if (port->tnc.breaks != a->breaks) return M17L_ROLEWHY_NOT_ATTACHED;", ""),
])
def test_the_checks_are_noticed_when_they_go(tmp_path, old, new):
    text = SRC[0].read_text(encoding="utf-8")
    assert text.count(old) == 1
    (tmp_path / "m17link_autorole.c").write_text(text.replace(old, new), encoding="utf-8")
    exe = build(tmp_path, ROOT / "tests/fp31_firmware/native/test_autorole.c", tmp_path / "m17link_autorole.c", *SRC[1:])
    assert subprocess.run([str(exe)], capture_output=True, timeout=120).returncode != 0


@needs_cc
def test_only_a_choice_made_by_hand_is_kept(tmp_path):
    (tmp_path / "config.h").write_text("")
    (tmp_path / "m17link").symlink_to(HI)
    (tmp_path / "ui").mkdir()
    c = tmp_path / "kept.c"
    c.write_text('#include "m17link_role_ui.h"\n#include <stdio.h>\nint main(void){for(int p=0;p<4;p++)printf("%d%d ",m17r_kept_role(p),m17r_kept_policy(m17r_kept_role(p)));'
                 'printf("%d",m17r_kept_policy(9));return 0;}\n')
    for h in ("m17link_role.h", "m17link_autorole.h"):
        (tmp_path / "ui" / h).write_text("")
    exe = build(tmp_path, "-DCONFIG_M17LINK_ROLE=1", "-DCONFIG_M17LINK_ROLE_AUTO=1", "-I", tmp_path, "-I", ROOT / "firmware/rf_tree/core/m17link",
                "-I", ROOT / "host/kiss/include/m17link", c)
    # Automatic and Standalone are both 0, FP3's Handheld; Gateway 1 and PC 2 come back as they were; anything else is Automatic
    assert subprocess.run([str(exe)], capture_output=True, text=True).stdout == "00 00 12 23 0"


@pytest.fixture(scope="module")
def sim():
    r = subprocess.run(["make", "-s", "-C", str(HOST), "uiSimFp31"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    return str(HOST / "uiSimFp31")


def shown(sim, script):
    s = ui_crawl.run(sim, script)
    assert ui_crawl.english(s) == [] and s["fits"] == [] and s["issues"] == [], (script, s["fits"], s["issues"])
    return [t[4] for t in s["texts"]]


@needs_tree
@needs_cc
def test_only_the_radios_own_ptt_key_counts(tmp_path):
    """HOST: the one line in the input task (overlay 3300): the radio's key down, not one injected over the link, no other key. An UP always counts:
    the scan is the radio's keys OR the injected ones, so nothing holds PTT any more, and dropping it left "PTT held" on (S7's finding S3-2)"""
    c = tmp_path / "ptt.c"
    c.write_text('#include <stdio.h>\n#include "input/input.h"\n#include "input/input_forward.h"\n'
                 'void m17link_local_ptt(bool down) { printf(down ? "down " : "up "); }\n'
                 'int main(void) { input_event_t e = { .action = ACT_PTT, .gesture = GESTURE_DOWN };\n'
                 'INPUT_LOCAL_PTT(&e, INPUT_SRC_HOST); INPUT_LOCAL_PTT(&e, INPUT_SRC_KEYS); e.gesture = GESTURE_UP; INPUT_LOCAL_PTT(&e, INPUT_SRC_KEYS);\n'
                 'e.gesture = GESTURE_DOWN; INPUT_LOCAL_PTT(&e, INPUT_SRC_KEYS); e.gesture = GESTURE_UP; INPUT_LOCAL_PTT(&e, INPUT_SRC_HOST);\n'
                 'e.action = ACT_MONITOR; INPUT_LOCAL_PTT(&e, INPUT_SRC_KEYS); return 0; }\n')
    out = tmp_path / "ptt"
    r = subprocess.run([CC, "-std=gnu11", "-DCONFIG_M17LINK_ROLE_AUTO=1", "-I", str(TREE / "core"), "-I", str(TREE / "hal"), "-o", str(out), str(c)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    assert subprocess.run([str(out)], capture_output=True, text=True).stdout == "down up down up "


@needs_tree
def test_the_menu_has_the_three_choices(sim):
    t = shown(sim, "roles")
    assert [x for x in t if x in ("אוטומטי", "עצמאי", "שער")] == ["אוטומטי", "עצמאי", "שער"] and "נבחר" in t


@needs_tree
@pytest.mark.parametrize("script,role,why", [
    ("", "עצמאי", "אין מחשב"),
    ("host:up", "עצמאי", "המחשב לא הצטרף"),
    ("host:up host:attach", "שער", "מחשב מצורף"),
    ("chan:rx host:up host:attach", "עצמאי", "בסוף השיחה"),
    ("host:up host:attach localptt", "עצמאי", "לחיצת PTT"),
    ("host:up host:attach host:down", "עצמאי", "אין מחשב"),
    ("host:up host:attach role:alone", "עצמאי", "נבחר ידנית"),
    ("role:gateway", "שער", "נבחר ידנית"),
])
def test_the_status_says_the_role_and_why(sim, script, role, why):
    t = shown(sim, script + " gw")
    assert role in t and why in t
    assert "כבוי" in " ".join(t)       # a role never allows the computer to transmit


@needs_tree
@pytest.mark.parametrize("script,value", [("host:up host:attach", "אוטו: שער"), ("", "אוטו: עצמאי"), ("role:gateway", "שער"), ("role:alone", "עצמאי")])
def test_settings_and_now_show_the_choice_and_what_it_comes_to(sim, script, value):
    assert value in shown(sim, script + " ok 4")
    # the role is the last of the fourteen rows
    assert any(value in shown(sim, script + " ok 1 1" + " down" * n) for n in (13, 14))
