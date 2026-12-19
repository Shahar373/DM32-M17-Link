"""The DATA ONLY / reliable-messaging model against the REAL firmware header of PR #40 (`firmware/apps/m17l_msgr.h`).
Set DV_FIRMWARE_TREE to a checkout that has it (CI checks out `claude/reliable-messaging`). HOST/SIMULATION: nothing here
runs on a radio. Skipped (and said so) without the tree."""
import os
import re

import pytest

TREE = os.environ.get("DV_FIRMWARE_TREE", "")
HDR = os.path.join(TREE, "firmware", "apps", "m17l_msgr.h")
pytestmark = pytest.mark.skipif(not os.path.isfile(HDR) or "M17L_REL_MAX_TRIES" not in open(HDR).read(),
                                reason="DV_FIRMWARE_TREE has no reliable-messaging header (PR #40)")


def _defs():
    return {m.group(1): int(m.group(2)) for m in re.finditer(r"#define\s+(M17L_REL_\w+)\s+(\d+)u?\b", open(HDR).read())}


def test_model_constants_equal_the_firmware_header():
    from m17link_dv.dataonly import f7
    d = _defs()
    assert d["M17L_REL_MAX_TRIES"] == f7.MAX_TRIES
    assert d["M17L_REL_ACK_WAIT_MS"] == f7.ACK_WAIT_MS
    assert d["M17L_REL_DEFER_MS"] == f7.DEFER_MS
    assert d["M17L_REL_MAX_DEFERS"] == f7.MAX_DEFERS
    assert d["M17L_REL_EXPIRE_MS"] == f7.EXPIRE_MS
    assert d["M17L_REL_ACK_DELAY_MS"] == f7.ACK_DELAY_MS


def test_firmware_is_off_by_default_and_in_no_shipped_profile():
    """Product/safety fact the readiness matrix relies on."""
    sc = open(os.path.join(TREE, "firmware", "scripts", "build_profiles.sh")).read()
    assert "m17link-preview-reliable" in sc
    on = [l for l in sc.splitlines() if "CONFIG_M17LINK_RELIABLE=y" in l]
    assert len(on) == 1 and "m17link-preview-reliable" in on[0]
