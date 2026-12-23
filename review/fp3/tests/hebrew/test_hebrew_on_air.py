# SPDX-License-Identifier: MIT
"""HOST. The Hebrew interface's ready-made replies ("On my way" ...) on their way to an M17 packet, with the firmware's own C code.

ui_menus.c sends tr(canned[i]) through m17_submit() to m17_text_from_display(), which reads the display text as Latin-1. The Hebrew catalog holds
UTF-8 pairs (FP2.1) or one-byte letters (CONFIG_M17LINK_HE_COMPACT, the FP3 base): neither is Latin-1."""
import re
import subprocess

import pytest

CASES = [("base", 0), ("modem", 0), ("res", 1), ("hdlab", 1)]


def prepared(tree, name):
    t = tree(name) / "firmware/_work/pr"
    if not (t / "core/ui/m17h_text.c").exists():
        pytest.skip(f"{t}: firmware tree not prepared (setup.sh --firmware)")
    return t


def replies(t):
    po = (t / "core/ui/lang/he.po").read_text()
    return re.findall(r'msgctxt "MSG_BODY_CANNED_\w+"\nmsgid ".*"\nmsgstr "(.*)"', po)


def on_air(t, compact, tmp, texts):
    exe = tmp / "air"
    subprocess.run(["cc", "-std=gnu99", "-w", f"-DCONFIG_M17LINK_HE_COMPACT={compact}", "-DCONFIG_M17LINK_HEBREW=1", "-I", str(t / "core"), "-I", str(t / "hal"),
                    str(__import__("pathlib").Path(__file__).with_name("air.c")), str(t / "core/ui/m17h_text.c"), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe), *texts], capture_output=True, check=True).stdout.decode("utf-8", "replace")
    return [line.split("\t") for line in out.splitlines()]


@pytest.mark.parametrize("name,compact", CASES)
@pytest.mark.finding("UI-01")
def test_a_hebrew_reply_leaves_as_hebrew(tree, name, compact, tmp_path):
    t = prepared(tree, name)
    texts = replies(t)
    assert len(texts) == 4
    sent = [a for a, _ in on_air(t, compact, tmp_path, texts)]
    assert sent == texts, dict(zip(texts, sent))


@pytest.mark.parametrize("name,compact", CASES)
def test_the_project_s_own_conversion_would_be_right(tree, name, compact, tmp_path):
    """m17h_display_to_utf8(), which M17Link's own message screens use, handles both encodings: the fix is to use it here."""
    t = prepared(tree, name)
    texts = replies(t)
    assert [b for _, b in on_air(t, compact, tmp_path, texts)] == texts


@pytest.mark.parametrize("name,compact", CASES)
def test_the_reply_really_takes_that_way(tree, name, compact):
    """Source check of the call path, so that the finding above cannot outlive a fix somewhere else in the chain."""
    t = prepared(tree, name)
    ui = (t / "core/ui/ui_menus.c").read_text()
    tx = (t / "core/radio/radio_m17_msg_tx.c").read_text()
    if "m17_submit(tr(canned[" not in ui or "m17_text_from_display(" not in tx:
        pytest.fail("the path changed: review UI-01 again")
