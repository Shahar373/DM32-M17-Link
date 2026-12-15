# SPDX-License-Identifier: MIT
"""Phase 16.1G: the firmware validation toolkit (tools/firmware-validation/fwval.py). HOST only: no radio, no
serial port is opened (the device commands are checked to stop before one would be)."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TK = ROOT / "tools" / "firmware-validation"
sys.path.insert(0, str(TK))
import fwval  # noqa: E402

SIM = (TK / "data" / "sim_m17_stack.txt").read_text(encoding="utf-8")
SIM_TASKS = (TK / "data" / "sim_tasks.txt").read_text(encoding="utf-8")
EXPECTED = {"tasks": {"ui": {"stack": 2288, "official_free": 640, "refined_free": 640},
                      "prvIdleTask": {"stack": 576, "official_free": 120, "refined_free": 132},
                      "dmrrf": {"stack": 1344, "official_free": 436, "refined_free": 448}}}


def test_parse_m17_stack_reads_every_key():
    m = fwval.parse_m17_stack(SIM)
    assert m["built"] == 1 and m["schema"] == 1 and m["units"] == "bytes" and m["valid"] == 1
    assert m["tasks"]["dmrrf"] == 564 and m["tasks"]["Tmr_Svc"] == 660 and len(m["tasks"]) == 11
    assert m["heap_min_free"] == 3980 and m["irq_free"] == 1624 and m["margin_build"] == 1


def test_judge_pass_and_joins_expected_sizes_with_kernel_names():
    j = fwval.judge_stack(fwval.parse_m17_stack(SIM), EXPECTED, "m17_stack")
    assert j["state"] == fwval.PASS
    rows = {r["task"]: r for r in j["rows"]}
    assert rows["IDLE"]["stack_bytes"] == 576 and rows["IDLE"]["used_bytes"] == 576 - 248
    assert rows["ui"]["static_free_bytes"] == 640


@pytest.mark.parametrize("free,state", [(128, "PASS"), (127, "FAIL"), (64, "FAIL"), (63, "FAIL"), (0, "FAIL")])
def test_threshold_boundaries(free, state):
    text = SIM.replace("stk.ui=768", f"stk.ui={free}")
    assert fwval.judge_stack(fwval.parse_m17_stack(text), None, "m17_stack")["state"] == state


@pytest.mark.parametrize("idle,state", [(247, "WARN"), (248, "PASS"), (128, "WARN"), (127, "FAIL"), (120, "FAIL")])
def test_reading_below_the_static_prediction_is_reported(idle, state):
    """The static checker's free figure is net of its 128 B margin, so the idle task (static 120 B) must read at least
    248 B on a radio. Below that but at or above 128 B: the static analysis missed a path (WARN, reported); below
    128 B: FAIL, as for any task"""
    text = SIM.replace("stk.IDLE=248", f"stk.IDLE={idle}")
    j = fwval.judge_stack(fwval.parse_m17_stack(text), EXPECTED, "m17_stack")
    assert j["state"] == state
    assert {r["task"]: r for r in j["rows"]}["IDLE"]["predicted_min_free_bytes"] == 248


def test_invalid_snapshot_fails_and_untracked_is_reported():
    j = fwval.judge_stack(fwval.parse_m17_stack(SIM.replace("m17_stack.valid=1", "m17_stack.valid=0")), None, "m17_stack")
    assert j["state"] == fwval.FAIL
    j = fwval.judge_stack(fwval.parse_m17_stack(SIM.replace("untracked=0", "untracked=2")), None, "m17_stack")
    assert j["state"] == fwval.FAIL and any("not tracked" in n for n in j["notes"])


def test_wrong_units_and_unbuilt_section():
    assert fwval.judge_stack(fwval.parse_m17_stack(SIM.replace("units=bytes", "units=words")), None,
                             "m17_stack")["state"] == fwval.FAIL
    assert fwval.stack_from_texts("m17_stack.built=0\n", None, None)["state"] == fwval.BLOCKED
    assert fwval.stack_from_texts("", "", None)["state"] == fwval.BLOCKED


def test_garbage_input_never_raises():
    for junk in ("", "\x00\xff", "m17_stack.built=1\nstk.ui=abc\n", "=\n==\nstk.=5\n", "m17_stack.schema=-1\n" * 50):
        fwval.judge_stack(fwval.parse_m17_stack(junk), None, "m17_stack")


def test_tasks_fallback_and_missing_expected_task():
    j = fwval.stack_from_texts(None, SIM_TASKS, None)
    assert j["state"] == fwval.PASS and j["source"] == "tasks" and "fallback" not in j["notes"][0]
    exp = {"tasks": {**EXPECTED["tasks"], "usb": {"stack": 1024, "official_free": 300, "refined_free": 300}}}
    j = fwval.judge_stack(fwval.parse_tasks_section(SIM_TASKS), exp, "tasks")
    assert any("usb" in n for n in j["notes"])


def test_allowlist_refuses_anything_else(tmp_path):
    for req in (("ptt",), ("view", "--section", "core", "--dangerous"), ("storage", "erase"), ("reboot",)):
        with pytest.raises(SystemExit):
            fwval.run_client(tmp_path / "client.py", "COM4", req, 1.0)


def test_device_commands_blocked_without_port(tmp_path):
    for cmd in ("identify", "stack"):
        rc = fwval.main([cmd, "--out", str(tmp_path / cmd)])
        assert rc == 2
        res = json.loads((tmp_path / cmd / f"{cmd}.json").read_text())
        assert res["state"] == fwval.BLOCKED and "--port" in res["note"]


def test_bad_port_name_is_refused(tmp_path):
    rc = fwval.main(["stack", "--port", "COM4; del x", "--out", str(tmp_path / "s")])
    assert rc == 2


def test_unknown_image_and_verify_image(tmp_path):
    img = tmp_path / "x.bin"
    img.write_bytes(b"not a firmware")
    assert fwval.match_image("0" * 64)["state"] == fwval.FAIL
    assert fwval.main(["verify-image", str(img), "--out", str(tmp_path / "v")]) == 1
    assert json.loads((tmp_path / "v" / "verify-image.json").read_text())["match"] is None


def test_known_image_matches():
    known = json.loads(fwval.KNOWN.read_text())["images"][0]
    assert fwval.match_image(known["sha256"])["state"] == fwval.PASS


def test_simulate_and_report(tmp_path):
    assert fwval.main(["simulate", "--out", str(tmp_path / "sim")]) == 0
    assert fwval.main(["report", str(tmp_path)]) == 0
    rep = json.loads((tmp_path / "report.json").read_text())
    assert rep["overall"] == fwval.NOT_VERIFIED and rep["hardware_evidence"] is False
    assert "NOT VERIFIED" in (tmp_path / "report.html").read_text()


def test_runs_from_a_path_with_spaces(tmp_path):
    dst = tmp_path / "folder with spaces" / "firmware validation"
    shutil.copytree(TK, dst, ignore=shutil.ignore_patterns(".venv", "results", "__pycache__"))
    r = subprocess.run([sys.executable, str(dst / "fwval.py"), "simulate", "--out", str(dst / "out dir")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (dst / "out dir" / "simulate.json").exists()


def test_launchers_are_crlf_and_quote_their_paths():
    for bat in TK.glob("*.bat"):
        raw = bat.read_bytes()
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), bat.name
        text = raw.decode("ascii")
        assert "%~dp0" in text or bat.name == "_env.bat"
        assert '"%~dp0' in text or bat.name in ("_env.bat",), bat.name
        for word in ("flash write", "--dangerous", "ptt", "erase"):
            assert word not in text.lower(), (bat.name, word)


def test_no_personal_paths_or_fixed_port():
    for f in list(TK.glob("*.py")) + list(TK.glob("*.bat")):
        t = f.read_text(encoding="utf-8")
        assert "C:\\Users" not in t and "/home/user" not in t, f.name
        assert "--port COM4" not in t.replace("for example --port COM4", ""), f.name


# The firmware formatter compiled on the host, its output read by the toolkit: one contract, two sides
RF = ROOT / "firmware" / "_work" / "pr"


@pytest.mark.skipif(not (RF / "core" / "debuglink" / "dl_fmt.c").exists() or shutil.which("cc") is None,
                    reason="needs the RadioFoundry tree (firmware/scripts/fetch_radiofoundry.sh) and a C compiler")
def test_firmware_formatter_output_parses(tmp_path):
    src = tmp_path / "main.c"
    src.write_text(r'''
#include <stdio.h>
#include <string.h>
#include "m17link/m17link_stack_view.h"
int main(void) {
    task_stack_t ts[3]; memset(ts, 0, sizeof ts);
    strcpy(ts[0].name, "ui"); ts[0].free_bytes = 640;
    strcpy(ts[1].name, "Tmr Svc"); ts[1].free_bytes = 532;
    strcpy(ts[2].name, "IDLE"); ts[2].free_bytes = 120;
    m17l_stack_input_t in = { .ts = ts, .n = 3, .heap_free = 4000, .heap_min_free = 3900, .stack_margin = 1 };
    m17l_stack_stats_t st = { 0 }; static char b[1024]; dl_text_t t; dl_text_init(&t, b, sizeof b);
    m17link_stack_view_format(&in, &st, &t); fwrite(b, 1, t.len, stdout); return 0; }
''')
    exe = tmp_path / "fmt"
    core = ROOT / "firmware" / "rf_tree" / "core"
    subprocess.run(["cc", "-std=gnu11", f"-I{core}", f"-I{RF / 'core'}", f"-I{RF / 'hal'}", "-o", str(exe), str(src),
                    str(core / "m17link" / "m17link_stack_view.c"), str(RF / "core" / "debuglink" / "dl_fmt.c")],
                   check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout
    m = fwval.parse_m17_stack(out)
    assert m["schema"] == fwval.STACK_SCHEMA and m["tasks"] == {"ui": 640, "Tmr_Svc": 532, "IDLE": 120}
    j = fwval.judge_stack(m, EXPECTED, "m17_stack")
    # 120 B on the radio would be 128 B deeper than the static worst case: a real fault
    assert j["state"] == fwval.FAIL and any("IDLE" in n for n in j["notes"])


def test_stack_refine_kernel_guard_detection(tmp_path):
    import stack_refine
    k = tmp_path / "third_party" / "FreeRTOS-Kernel"
    k.mkdir(parents=True)
    (k / "tasks.c").write_text("if( xPendedTicks == ( TickType_t ) 0 )\n{\n    vApplicationTickHook();\n}\n")
    assert stack_refine.kernel_guard_present(tmp_path)
    (k / "tasks.c").write_text("vApplicationTickHook();\n")
    assert not stack_refine.kernel_guard_present(tmp_path)
