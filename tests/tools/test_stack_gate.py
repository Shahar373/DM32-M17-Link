# SPDX-License-Identifier: MIT
"""Phase 16C stack regression gate: parses RadioFoundry's stack-check output and enforces the recorded floors."""
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "fwmatrix"))

import stack_gate as G  # noqa: E402

SAMPLE = """stack check dm32: port overhead 68 bytes, margin 128 bytes, 2 tasks (bytes)
  ui       ok   stack  2064  deepest  1520  free   416  (ui_task, core/ui/ui.c:267)
      ui_task > x
  dmrrf    ok   stack  1024  deepest   752  free    76  (rf_task_fn, platform/hrc7000/dmr_rfburst.c:236)
every task fits
"""


def test_parse():
    assert G.parse(SAMPLE) == {"ui": 416, "dmrrf": 76}


def test_floors_committed_and_checked():
    floors = json.load(open(os.path.join(ROOT, "firmware", "stack_floors.json")))
    f = floors["floors"]["m17link-integration"]
    assert f["ui"] >= 384 and f["dmrrf"] >= 0
    small = {"floors": {"p": {"ui": 384, "dmrrf": 44}}}
    assert G.check(small, "p", SAMPLE) == []
    assert G.check(small, "p", SAMPLE.replace("free   416", "free   380"))
    assert G.check(small, "p", SAMPLE.replace("every task fits", ""))
    assert G.check(small, "q", SAMPLE)


def test_make_never_raises_ui_floor_above_measurement():
    m = {"profiles": [{"profile": "m17link-lean", "stack": {"tasks": {"ui": {"free": 400}, "idle": {"free": 20}}}}]}
    fl = G.make(m)["floors"]["m17link-lean"]
    assert fl == {"ui": 384, "idle": 0}
