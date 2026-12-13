# SPDX-License-Identifier: MIT
"""25/50/100 KB files on the time-scaled model (tools/benchmark/file_transfer.py, MODEL level, scale 200: one real
second is 200 simulated seconds). Simulated time and real elapsed time are reported separately. The 1-10 KB sizes
run in real time over the firmware-faithful two-radio simulation in tests/sdk/test_file_session.py."""
import pathlib
import sys
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools/benchmark"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
import file_transfer as FT  # noqa: E402
from m17link.file_session import estimate  # noqa: E402

MODES = {"stream": ("stream + APL fragments (3836 B)", 3836), "packet": ("packet + APL fragments", 822)}


@pytest.mark.parametrize("bearer", ["stream", "packet"])
@pytest.mark.parametrize("kib", [25, 50, 100])
def test_large_files_time_scaled(kib, bearer):
    mode, mtu = MODES[bearer]
    t0 = time.monotonic()
    r = FT.run(mode, kib * 1024, 0.0, 3, 200.0, 0.15)
    real = time.monotonic() - t0
    e = estimate(kib * 1024, bearer, mtu, "f.bin", 0.15)
    print(f"\n{kib} KB {bearer}: simulated {r['sim_s']:.1f} s (estimate {e['est_s']} s), real {real:.2f} s")
    assert r["ok"] and r["fragments"] == e["fragments"] and r["retrans"] == 0
    # The model adds a 0.05 s guard per transmission and the 2 ms scheduler tick costs 0.4 simulated s per
    # round at scale 200, so it runs slower than the clean-channel estimate, never faster
    assert 0.95 * e["est_s"] <= r["sim_s"] <= 1.6 * e["est_s"]
    assert real < r["sim_s"] / 50


def test_100_kb_with_frame_loss_is_repaired():
    r = FT.run(MODES["stream"][0], 100 * 1024, 0.001, 3, 200.0, 0.15)
    assert r["ok"] and r["retrans"] >= 1 and r["state"] == "delivered"
