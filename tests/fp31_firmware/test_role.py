# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""The automatic role (docs/fp31/s3/ROLE.md). HOST: the real role, port and TNC code on a made-up radio. SIMULATION: its screens."""

from __future__ import annotations

import os
import pathlib
import re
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
    ("if (a->hold && (!m17l_port_session(port)", "if (a->hold && (!live(port)"),
    ("if (p->ops.role_hold != NULL && p->ops.role_hold(p->ops.ctx)) return false;", ""),
    ("if (call != port->tnc.cfg.own_src) return M17L_ATTACH_CALLSIGN;", ""),
    ("if (!port->tnc.declared) return M17L_ATTACH_NOT_DECLARED;", ""),
    ("if (!m17_tnc_present(&port->tnc, M17_TNC_PRESENT_MS)) return M17L_ROLEWHY_STALE;", ""),
    ("again = nonce == 0 || nonce == a->last_nonce;", "again = false;"),
    ("a->hold = true;", ""),
    ("if (policy != a->policy) m17l_port_disarm(port);", ""),
    ("if (port->tnc.breaks != a->breaks) return M17L_ROLEWHY_NOT_ATTACHED;", ""),
])
def test_the_checks_are_noticed_when_they_go(tmp_path, old, new):
    src = [f for f in SRC if old in f.read_text(encoding="utf-8")]
    assert len(src) == 1 and src[0].read_text(encoding="utf-8").count(old) == 1
    (tmp_path / src[0].name).write_text(src[0].read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    exe = build(tmp_path, ROOT / "tests/fp31_firmware/native/test_autorole.c", tmp_path / src[0].name, *[f for f in SRC if f != src[0]])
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
    """HOST: the real function, given the scan of the radio's own keys (overlay 3300): two samples agree, no other key, and an injected key
    changes nothing: a release cannot be lost to one (S7's finding S3-2) and a real press beside a held injected PTT is seen"""
    task = (TREE / "core/input/input_task.c").read_text()
    a, b = task.index("INPUT_LOCAL_KEYS(keymap_live, keys, inj_keys != 0 || ienc != 0, now)"), task.index("keys | inj_keys")
    assert "keys = board.input->scan()" in task[:a] and a < b and not re.search(r"\bkeys \|?= ", task[a:b])      # the scan alone, no injected bit
    rf = (TREE / "core/m17link/m17link_rf.c").read_text()
    fn = re.search(r"^void m17link_local_keys\(.*?^}\n", rf, re.S | re.M).group(0)
    c = tmp_path / "ptt.c"
    c.write_text('#include <stdio.h>\n#include "input/input.h"\n#include "input/input_forward.h"\n#include "input/input_engine.h"\n'
                 'static bool ptt_down;\nstatic void m17link_local_ptt(bool d) { ptt_down = d; printf(d ? "down " : "up "); }\n' + fn +
                 'int main(void) { static const keymap_entry_t map[INPUT_KEYS_MAX] = { { .bit = 3, .short_action = ACT_MONITOR },\n'
                 '{ .bit = 5, .short_action = ACT_PTT, .raw_edges = true } };\n'
                 'const uint32_t scan[] = { 0, 1u << 3, 1u << 3, 0, 0, 1u << 5, 0, 1u << 5, 1u << 5, 1u << 5, 0, 1u << 5, 0, 0, 0 };\n'
                 'for (unsigned i = 0; i < sizeof scan / sizeof *scan; i++) { printf("%u:", i); m17link_local_keys(map, scan[i]); } return 0; }\n')
    out = tmp_path / "ptt"
    r = subprocess.run([CC, "-std=gnu11", "-DCONFIG_M17LINK_ROLE_AUTO=1", "-I", str(TREE / "core"), "-I", str(TREE / "hal"), "-o", str(out), str(c)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    said = subprocess.run([str(out)], capture_output=True, text=True).stdout
    assert said == "0:1:2:3:4:5:6:7:8:down 9:10:11:12:13:up 14:"


@needs_tree
@needs_cc
def test_a_key_pressed_while_the_radio_transmits(tmp_path):
    """HOST: RadioFoundry's own reading of the shared PTT and serial line (shared_ptt.c), scanned every 10 ms: a computer's transmission ends at
    1000 ms, the key goes down at 500 ms and stays down. What the operator gets depends on whether the radio said anything on the cable meanwhile"""
    d = TREE / "drivers/input"
    c = tmp_path / "line.c"
    c.write_text('''#include <stdio.h>
#include "input/sharedptt/shared_ptt.h"
// said: when the radio sent on the cable, 0 never. again: the key is up from 1200 to 1300 ms
static unsigned pressed_at(unsigned said, bool again, unsigned down)
{
	shared_ptt_t s = { 0 };
	shared_ptt_line_t l = { .rx_seen = true, .tx_seen = true };
	for (unsigned t = 0; t < 10000; t += 10) {	// idle first: the line has been high since start-up
		if (shared_ptt_pressed(&s, false, &l, t)) return 1;
	}
	for (unsigned t = 0; t < 3000; t += 10) {
		bool low = t >= down && !(again && t >= 1200 && t < 1300);
		if (!low && t % 100 == 0) l.rx_ms = 10000 + t;		// the computer talks until the key grounds the line
		if (t < down && t % 100 == 30) l.tx_ms = 10000 + t;	// and the radio answers
		if (said != 0 && t >= said) l.tx_ms = 10000 + said;
		l.keyed = t < 1000;
		if (shared_ptt_pressed(&s, low, &l, 10000 + t)) return t;
	}
	return 0;
}
int main(void)
{
	printf("%u %u %u %u %u", pressed_at(0, false, 500), pressed_at(700, false, 500), pressed_at(1000, false, 500), pressed_at(1000, true, 500), pressed_at(0, false, 1100));
	return 0;
}
''')
    out = tmp_path / "line"
    r = subprocess.run([CC, "-std=gnu11", "-I", str(TREE / "drivers"), "-I", str(TREE / "core"), "-I", str(TREE / "hal"), "-o", str(out), str(c),
                        str(d / "sharedptt/shared_ptt.c"), str(d / "plugptt/plug_ptt.c")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    said = subprocess.run([str(out)], capture_output=True, text=True).stdout
    assert said == "1020 0 0 1320 1120"     # held: taken 20 ms after the end, unless the radio spoke on the cable since: then only a new press counts


@needs_tree
@needs_cc
def test_a_question_to_transmit_is_answered_by_the_operator_alone(tmp_path):
    """HOST: the real TX guard: the OK counts only if nothing was injected since the question, nor shortly before it (keys that still waited)"""
    c = tmp_path / "ask.c"
    c.write_text('''#include <stdio.h>
#include "radio/m17link_tx_guard.h"
#include "input/input.h"
static uint32_t now, held; static input_source_t src = INPUT_SRC_KEYS;
uint32_t hal_millis(void) { return now; }
input_source_t input_last_source(void) { return src; }
uint32_t input_injected_keys(void) { return held; }
static void own(void) { src = INPUT_SRC_KEYS; m17link_input_seen(false, now); }
static void inj(void) { src = INPUT_SRC_HOST; m17link_input_seen(true, now); }
#define SAY(asked) printf("%d", m17link_local_answer(asked))
int main(void)
{
	now = 50; own(); SAY(0);					// 1: nothing was ever injected
	now = 100000; inj(); SAY(100000);				// 0: the injected OK itself
	now = 100500; own(); SAY(100000);				// 0: moved the highlight, then the operator's OK
	now = 105000; own(); SAY(104000);				// 0: injected 4 s before the question
	now = 111000; own(); SAY(110001);				// 1: more than 10 s before it
	now = 111500; m17link_injected_seen(now); own(); SAY(110001);	// 0: a step in the same scan as the operator's key
	now = 200000; held = 1; own(); SAY(199000);			// 0: an injected key is still down
	held = 0; SAY(199000);						// 1
	now = 0xFFFFFF00u; inj(); now = 0x100; own(); SAY(0x80);	// 0: the clock wraps in between
	now = 0x4000; own(); SAY(0x3000);				// 1
	return 0;
}
''')
    out = tmp_path / "ask"
    r = subprocess.run([CC, "-std=gnu11", "-DRFOUNDRY_CONFIG_H", "-DCONFIG_M17LINK_ROLE_AUTO=1", "-DCONFIG_M17LINK_TX_GUARD=1", "-I", str(TREE / "core"), "-I", str(TREE / "hal"),
                        "-o", str(out), str(c), str(TREE / "core/radio/m17link_tx_guard.c")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    assert subprocess.run([str(out)], capture_output=True, text=True).stdout == "1000100101"
    rf = (TREE / "core/m17link/m17link_rf.c").read_text()
    assert "m17link_host_confirm(allow && m17link_local_answer(arm_ask_ms))" in rf


@needs_tree
def test_the_menu_has_the_three_choices(sim):
    names = ["אוטומטי", "עצמאי עד להפעלה מחדש", "שער"]      # Standalone says that it is for now only (S3-6)
    for script in ("roles", "role:alone roles", "role:gateway roles"):
        t = shown(sim, script)                               # nothing cut off, also beside "selected"
        want = [n if n != names[1] or "alone" not in script else "עצמאי זמני" for n in names]
        assert [x for x in t if x in want] == want and "נבחר" in t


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
@pytest.mark.parametrize("script,value", [("host:up host:attach", "אוטו: שער"), ("", "אוטו: עצמאי"), ("role:gateway", "שער"), ("role:alone", "עצמאי זמני")])
def test_settings_and_now_show_the_choice_and_what_it_comes_to(sim, script, value):
    assert value in shown(sim, script + " ok 4")
    # the role is the last of the fourteen rows
    assert any(value in shown(sim, script + " ok 1 1" + " down" * n) for n in (13, 14))
