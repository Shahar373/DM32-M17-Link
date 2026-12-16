#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 25B firmware measurement: the m17link-preview profile against Lean and Phase 25.1 configuration D (BUILD).

It BUILDS images and reads them: it never flashes, never opens a serial port and never transmits. It is
tools/phase25_1/eval_matrix.py (same build, stack check, floors, reserves, warnings and SHA-256) with the Phase 25B
configurations added. Every configuration is held to the stack floors of m17link-lean, the profile Preview derives
from, as Phase 25.1 held configuration D.

    python tools/phase25b/preview_matrix.py --out docs/phase25b/data/preview_matrix.json [--only ...] [--no-build]

Configurations: the six profiles as shipped, D (Lean + E.3 + V2, the Phase 25.1 build), m17link-preview,
preview-noboot (without the Preview start-up screen), preview-nomenu (without the M17 screen) and the boot concepts
preview-boot2 / preview-boot3. Besides eval_matrix's checks, each row records whether the Phase 25B code is linked
exactly when asked for (m17p_menu_screen, m17l_boot_draw) and whether the minimal splash badge left the image.
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "phase25_1"))
import eval_matrix as em  # noqa: E402


def _drop(word):
    return lambda v: re.sub(r"\s*" + re.escape(word), "", v)


def _boot(n):
    return lambda v: v.replace("CONFIG_M17LINK_BOOT=1", f"CONFIG_M17LINK_BOOT={n}")


LEAN = "m17link-lean"
em.CONFIGS = {
    "m17link-lean": (LEAN, LEAN, "profile as shipped", lambda v: v),
    "m17link-lean-net": ("m17link-lean-net", "m17link-lean-net", "profile as shipped", lambda v: v),
    "m17link-integration": ("m17link-integration", "m17link-integration", "profile as shipped", lambda v: v),
    "m17link-daily": ("m17link-daily", "m17link-daily", "profile as shipped", lambda v: v),
    "m17link-experimental": ("m17link-experimental", "m17link-experimental", "profile as shipped", lambda v: v),
    "D": (LEAN, LEAN, "Phase 25.1 configuration D: Lean + Home E.3 + Messenger V2",
          lambda v: em._v2(em._home6(v))),
    "m17link-preview": ("m17link-preview", LEAN, "profile as defined (Phase 25B)", lambda v: v),
    "preview-noboot": ("m17link-preview", LEAN, "Preview without the Preview start-up screen",
                       _drop("CONFIG_M17LINK_BOOT=1")),
    "preview-nomenu": ("m17link-preview", LEAN, "Preview without the M17 screen", _drop("CONFIG_M17LINK_PREVIEW_MENU=y")),
    "preview-boot2": ("m17link-preview", LEAN, "Preview with boot concept B (radio symbol)", _boot(2)),
    "preview-boot3": ("m17link-preview", LEAN, "Preview with boot concept C (technical)", _boot(3)),
}

_build = em.build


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
    r["menu_requested"] = "CONFIG_M17LINK_PREVIEW_MENU=y" in v
    r["menu_linked"] = "m17p_menu_screen" in syms
    r["boot_requested"] = bool(re.search(r"CONFIG_M17LINK_BOOT=[1-3]", v))
    r["boot_linked"] = "m17l_boot_draw" in syms
    r["splash_badge_linked"] = "m17l_logo_rle" in syms
    r["boot_draw_size"] = syms.get("m17l_boot_draw")
    r["phase25b_ok"] = r["menu_linked"] == r["menu_requested"] and r["boot_linked"] == r["boot_requested"]
    if not r["phase25b_ok"]:
        r["warnings"] = r["warnings"] + ["phase25b: linked code does not match the switches"]
    return r


em.build = build

if __name__ == "__main__":
    sys.exit(em.main())
