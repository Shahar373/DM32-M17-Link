# SPDX-License-Identifier: MIT
"""HOST. What the branches are to each other: the overlay sets, the permission check a waiting host packet does not get, and the reviewed commits."""
import pathlib
import subprocess

import pytest

HERE = pathlib.Path(__file__).resolve().parents[2]


def rows():
    return [line.split() for line in (HERE / "REVISIONS").read_text().splitlines() if line.strip() and not line.startswith("#")]


@pytest.mark.parametrize("name,ref,commit", rows())
def test_the_worktree_is_the_reviewed_commit(tree, name, ref, commit):
    t = tree(name)
    assert subprocess.run(["git", "-C", str(t), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() == commit
    assert subprocess.run(["git", "-C", str(t), "diff", "--stat"], capture_output=True, text=True).stdout == ""


def test_the_integration_contains_every_input(tree):
    t = tree("hdlab")
    for name, _, commit in rows():
        if name not in ("fulldx", "gw"):        # they are built on this one
            assert subprocess.run(["git", "-C", str(t), "merge-base", "--is-ancestor", commit, "HEAD"]).returncode == 0, name


def test_the_bidirectional_branch_has_no_firmware_yet(tree):
    """At the reviewed commit it adds two documents. When this fails, the branch has code: run the whole review on it (README)."""
    out = subprocess.run(["git", "-C", str(tree("fulldx")), "diff", "--name-only", "36e44c3", "HEAD"], capture_output=True, text=True, check=True).stdout.split()
    assert out == ["docs/fp3/HOST_CONTRACT.md", "docs/hd-data/RAW_FRAME_INTERFACE.md"]


def test_one_fix_for_the_stale_offset_not_two(tree):
    """HD LIVE's overlay 1900 carried its own older fix, which did not apply on top of 1703. The integration must have only the measured one."""
    assert "drop_wild_offset" in (tree("live") / "firmware/overlays/1900-hd-voice-rx-research.patch").read_text()
    assert "core/air/air_softmodem.c" not in (tree("hdlab") / "firmware/overlays/1900-hd-voice-rx-research.patch").read_text()
    a, b = ((tree(n) / "firmware/overlays/1703-m17link-modem-offset.patch").read_text() for n in ("modem", "hdlab"))
    assert a == b


def test_pin_and_limits_unchanged(tree):
    want = (tree("base") / "firmware/upstream.lock").read_text()
    for n in ("live", "data", "modem", "res", "hdlab"):
        assert (tree(n) / "firmware/upstream.lock").read_text() == want, n


@pytest.mark.parametrize("name", ["base", "hdlab"])
@pytest.mark.finding("FW-01")
def test_the_radio_asks_for_the_permission_again_before_a_waiting_packet_keys(tree, name):
    """Source check of the radio's half of FW-01 (tests/fw_host has the other): the guard that runs at every tick of the wait."""
    f = tree(name) / "firmware/_work/pr/core/radio/radio_sm.c"
    if not f.exists():
        pytest.skip("firmware tree not prepared (setup.sh --firmware)")
    s = f.read_text()
    guard = s[s.index("static bool m17_msg_guard("):]
    guard = guard[:guard.index("\n}\n")]
    assert "armed" in guard or "host_permission" in guard
