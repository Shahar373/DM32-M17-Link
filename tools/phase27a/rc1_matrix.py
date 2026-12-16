#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 27A firmware measurement: Preview 1 RC1 (m17link-preview with the Audio Test and the device diagnostics)
against the existing profiles and the evaluation configurations A to F (BUILD evidence only).

It BUILDS images and reads them: it never flashes, never opens a serial port and never transmits. It is
tools/phase25_1/eval_matrix.py (build, stack check, floors, reserves, warnings, SHA-256) through
tools/phase25b/preview_matrix.py (M17 screen and boot screen linkage), with the Phase 27A configurations and checks:

  A  Preview UI only (the Phase 25B Preview: M17LINK_PREVIEW_RC1 empty)
  B  Preview + full Audio Test (level 3)
  C  Preview + full Diagnostics (level 2)
  D  Preview + full Audio Test + full Diagnostics  = m17link-preview as shipped, the RC1 candidate
  E  Preview + level-meter-only Audio Test (1) + full Diagnostics
  F  Preview + full Audio Test + minimal Diagnostics (1)

Every Preview configuration is held to the floors of `m17link-preview` in firmware/stack_floors.json when that entry
exists, else to `m17link-lean`'s (the profile Preview derives from). Besides the inherited checks each row records
whether the Audio Test screens, the Device info screen and the section 53 bridge are linked exactly when asked for,
and the RAM the Audio Test pool and the diagnostics take (from the linked symbols).

    python tools/phase27a/rc1_matrix.py --out docs/phase27a/data/rc1_matrix.json [--only D ...] [--no-build]
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "phase25_1"))
sys.path.insert(0, str(ROOT / "tools" / "phase25b"))
import eval_matrix as em  # noqa: E402
import preview_matrix as pm  # noqa: E402  (installs the Phase 25B build wrapper into em.build)

RC1 = "CONFIG_M17LINK_AUDIO_TEST=3 CONFIG_M17LINK_AUDIO_TEST_POOL=8192 CONFIG_M17LINK_DEVDIAG=2 M17LINK_PROFILE=m17link-preview"


def _preview_floors() -> str:
    floors = json.loads((em.FW / "stack_floors.json").read_text())["floors"]
    return "m17link-preview" if "m17link-preview" in floors else "m17link-lean"


def _set(at: int | None, dd: int | None):
    """the Preview variables with the Audio Test and diagnostics levels replaced (None: left out)"""
    def tf(v: str) -> str:
        v = re.sub(r"\s*CONFIG_M17LINK_AUDIO_TEST=\d", "", v)
        v = re.sub(r"\s*CONFIG_M17LINK_AUDIO_TEST_POOL=\d+", "", v)
        v = re.sub(r"\s*CONFIG_M17LINK_DEVDIAG=\d", "", v)
        if at:
            v += f" CONFIG_M17LINK_AUDIO_TEST={at} CONFIG_M17LINK_AUDIO_TEST_POOL=8192"
        if dd:
            v += f" CONFIG_M17LINK_DEVDIAG={dd}"
        return v
    return tf


PV = "m17link-preview"
FL = _preview_floors()
em.CONFIGS = {
    "m17link-lean": ("m17link-lean", "m17link-lean", "profile as shipped", lambda v: v),
    "m17link-lean-net": ("m17link-lean-net", "m17link-lean-net", "profile as shipped", lambda v: v),
    "m17link-integration": ("m17link-integration", "m17link-integration", "profile as shipped", lambda v: v),
    "m17link-daily": ("m17link-daily", "m17link-daily", "profile as shipped", lambda v: v),
    "m17link-experimental": ("m17link-experimental", "m17link-experimental", "profile as shipped", lambda v: v),
    "A": (PV, FL, "Preview UI only (Phase 25B Preview)", _set(None, None)),
    "B": (PV, FL, "Preview + full Audio Test (3)", _set(3, None)),
    "C": (PV, FL, "Preview + full Diagnostics (2)", _set(None, 2)),
    "D": (PV, FL, "Preview + full Audio Test (3) + full Diagnostics (2): m17link-preview as shipped (RC1)", lambda v: v),
    "E": (PV, FL, "Preview + level-meter Audio Test (1) + full Diagnostics (2)", _set(1, 2)),
    "F": (PV, FL, "Preview + full Audio Test (3) + minimal Diagnostics (1)", _set(3, 1)),
}

_build = em.build


def _level(v: str, key: str) -> int:
    m = re.search(rf"{key}=(\d)", v)
    return int(m.group(1)) if m else 0


def build(name, do_build):
    r = _build(name, do_build)
    if "error" in r:
        return r
    elf = em.TREE / r["build_dir"] / "rfoundry_dm32.elf"
    nm = em.sh([em.TC + "csky-elf-nm", "-S", str(elf)]).stdout
    syms = {}
    for line in nm.splitlines():
        p = line.split()
        if len(p) == 4:
            syms[p[3]] = int(p[1], 16)
    v = r["make_vars"]
    at, dd = _level(v, "CONFIG_M17LINK_AUDIO_TEST"), _level(v, "CONFIG_M17LINK_DEVDIAG")
    r["audio_test_level"], r["diag_level"] = at, dd
    r["atest_linked"] = "m17a_atest_screen" in syms
    r["atest_record_linked"] = any(s.startswith("m17l_adiag_") for s in syms)
    r["devdiag_screen_linked"] = "m17l_devdiag_screen" in syms
    r["section53_linked"] = "ui_m17a_atest_kv" in syms and dd >= 2
    r["atest_pool_bytes"] = syms.get("at_pool")	# the Audio Test recording pool (static .bss, m17link_atest_ui.c)
    want53 = at >= 1 and dd >= 2
    r["phase27a_ok"] = (r["atest_linked"] == (at >= 1) and r["devdiag_screen_linked"] == (dd >= 1)
                        and r["atest_record_linked"] == (at >= 2)
                        and (at == 0 or ("ui_m17a_atest_kv" in syms) == want53))
    if not r["phase27a_ok"]:
        r["warnings"] = r["warnings"] + ["phase27a: linked code does not match the switches"]
    r["reserve_flash_left"] = r["flash_free"] - em.FLASH_RESERVE
    r["reserve_ram_left"] = r["ram_free"] - em.RAM_RESERVE
    r["planning_flash_ok"] = r["flash_pct"] <= 82.0
    r["planning_ram_ok"] = r["ram_pct"] <= 85.0
    return r


em.build = build

if __name__ == "__main__":
    sys.exit(em.main())
