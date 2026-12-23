# SPDX-License-Identifier: MIT
"""HOST, SYNTHETIC. Overlay 1703 (soft modem, stale offset after a false sync): what it repairs and what it costs, on seeds that the project did
not use (9000 and up). Both modems get the same samples. The channel filter is the project's assumption: no number here is a DM-32's."""
import collections
import importlib.util
import json
import os
import pathlib
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture(scope="module")
def result(tree, tmp_path_factory):
    t = tree("hdlab")
    if not (t / "firmware/_work/pr/core/air/air_softmodem.c").exists():
        pytest.skip("firmware tree not prepared (setup.sh --firmware)")
    spec = importlib.util.spec_from_file_location("fp3_sweep", t / "tools/modem/sweep.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    exe = m.build(pathlib.Path(tmp_path_factory.mktemp("modem")))
    cases = {"voice -1200": ("voice", 52, -1200), "voice -1000": ("voice", 52, -1000), "voice 0": ("voice", 52, 0), "packet 0": ("packet", 60, 0)}
    seeds = range(9000, 9000 + int(os.environ.get("FP3_MODEM_SEEDS", 24)))
    runs = [(k, c, s, v) for k, c in cases.items() for s in seeds for v in exe]

    def one(r):
        k, c, s, v = r
        return k, v, json.loads(subprocess.run([str(exe[v]), *map(str, c), "1500", "noise", "25" if c[0] == "voice" else "50", str(s)], capture_output=True, check=True).stdout)
    out = collections.defaultdict(collections.Counter)
    with ThreadPoolExecutor(3) as pool:
        for k, v, o in pool.map(one, runs):
            out[k, v].update({n: o[n] for n in ("sent", "lost", "frames_sent", "right", "wrong", "false")})
    for k, v in sorted(out.items()):
        print(k, dict(v))
    return out


def test_the_fix_recovers_whole_packets(result):
    assert result["packet 0", "before"]["lost"] > 0 == result["packet 0", "after"]["lost"]


def test_no_loss_on_frequency(result):
    assert result["voice 0", "before"]["right"] == result["voice 0", "after"]["right"] == result["voice 0", "after"]["frames_sent"]


@pytest.mark.finding("MD-01")
def test_no_more_wrong_voice_frames_far_off_frequency(result):
    """At -1200 Hz the fixed modem hands on several times as many wrong frames that look right."""
    assert result["voice -1200", "after"]["wrong"] <= result["voice -1200", "before"]["wrong"] + 3


def test_nothing_is_received_that_nobody_sent(result):
    assert all(v["false"] == 0 for v in result.values())
