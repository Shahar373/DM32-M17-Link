# SPDX-License-Identifier: MIT
"""Phase 16.4: which firmware profiles turn on Messenger V2 (CONFIG_M17LINK_MSG_V2, Phase 19A, overlay 0900).

Regression guard for the Phase 19A integration finding: the switch was first added to UI3_EXP, which
m17link-integration, m17link-lean and m17link-lean-net take as well, so the Chats were on in those images. It belongs
to m17link-experimental only until the owner decides otherwise. Reads the profiles through
`build_profiles.sh --vars` (no tree or toolchain needed) and the overlay's defaults as text. HOST only."""
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT = os.path.join(ROOT, "firmware", "scripts", "build_profiles.sh")
OVERLAY = os.path.join(ROOT, "firmware", "overlays", "0900-m17link-advanced-messenger.patch")
V2 = "CONFIG_M17LINK_MSG_V2=y"

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")


def _vars(profile: str, **env) -> str:
    e = dict(os.environ)
    e.pop("M17LINK_MSG_V2", None)
    e.pop("M17LINK_UI_EXP", None)
    e.update(env)
    r = subprocess.run(["sh", SCRIPT, "--vars", profile], capture_output=True, text=True, env=e, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_v2_on_in_experimental():
    assert V2 in _vars("m17link-experimental").split()


@pytest.mark.parametrize("profile", ["m17link-lean", "m17link-lean-net", "m17link-integration", "m17link-daily",
                                     "daily", "daily-rx-only", "daily-rx-only-novoice", "m17link-msg-long"])
def test_v2_off_by_default(profile):
    v = _vars(profile)
    assert "MSG_V2" not in v, f"{profile} turns on Messenger V2: {v}"


def test_ui3_exp_does_not_carry_v2():
    """The leak itself: UI3_EXP feeds integration, lean and lean-net, so it must not hold the switch."""
    text = open(SCRIPT, encoding="utf-8").read()
    m = re.search(r'^UI3_EXP=\$\{M17LINK_UI_EXP-"([^"]*)"\}', text, re.M)
    assert m, "UI3_EXP definition not found"
    assert "MSG_V2" not in m.group(1)
    for p in ("m17link-integration", "m17link-lean", "m17link-lean-net"):
        assert "UI3_EXP" in text, p


def test_v2_can_be_turned_off_in_experimental():
    assert "MSG_V2" not in _vars("m17link-experimental", M17LINK_MSG_V2="")


def test_lean_ui_unchanged_apart_from_v2():
    """Lean keeps every other experimental UI switch it had (the fix removed V2 only)."""
    lean = set(_vars("m17link-lean").split())
    for s in ("CONFIG_M17LINK_INPUT=y", "CONFIG_M17LINK_MSG_UX=y", "CONFIG_M17LINK_QUICK_EDIT=y", "CONFIG_LANG_HE=y"):
        assert s in lean, s


def test_overlay_defaults_off():
    text = open(OVERLAY, encoding="utf-8").read()
    assert "+CONFIG_M17LINK_MSG_V2 ?= n" in text
    assert re.search(r"^\+#define CONFIG_M17LINK_MSG_V2\s+0$", text, re.M)
    assert "needs CONFIG_M17LINK_MSG_UX=y and CONFIG_M17LINK_QUICK_EDIT=y" in text


def test_budget_item_for_v2():
    """IR-19A-5: the measured V2 cost is in the budget, and every scenario still reserves the safety margin."""
    import json
    bud = json.load(open(os.path.join(ROOT, "firmware", "memory", "budgets.json"), encoding="utf-8"))
    items = {i["id"]: i for i in bud["items"]}
    m = items["M"]
    assert m["label"] == "MEASURED" and m["flash"] == 20684 and m["ram"] == 712 and m["stack"] == 0
    for sc, ids in bud["scenarios"].items():
        assert "L" in ids, sc
