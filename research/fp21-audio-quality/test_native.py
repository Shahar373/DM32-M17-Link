# SPDX-License-Identifier: MIT
"""FP2.1: the checks that need the locally built codecs. Run after tools/audio-lab/fp21/build.sh:
    python -m pytest -q research/fp21-audio-quality/test_native.py"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "audio-lab"))

from audiolab.wavio import write_wav              # noqa: E402
from fp21 import c2bits, cli, vocoders            # noqa: E402

FS = 8000


def voiced(seconds=2.0, f0=125):
    x = np.zeros(int(seconds * FS))
    x[:: FS // f0] = 1.0
    for i in range(1, x.size):
        x[i] += 0.9 * x[i - 1]
    return 0.3 * x / np.abs(x).max()


def test_fixed_and_float_encoders_give_the_same_pitch_on_a_pulse_train():
    pcm = (voiced() * 32767).astype(np.int16)
    for impl in ("fx", "ref"):
        a = c2bits.analyse(vocoders.c2_encode(pcm, 3200, impl))
        assert abs(a["pitch_median_hz"] - 125) < 6, impl


def test_c2_bits_file_and_clean_source_run_end_to_end(tmp_path):
    pcm = (voiced() * 32767).astype(np.int16)
    (tmp_path / "call.c2").write_bytes(vocoders.c2_encode(pcm, 3200, "fx"))
    write_wav(tmp_path / "clean.wav", voiced(), FS)
    r = cli.process(cli.collect([str(tmp_path / "call.c2")]), tmp_path / "o1", "received", seed=1)
    assert r["files"][0]["bitstream"]["frames"] == 100
    r = cli.process(cli.collect([str(tmp_path / "clean.wav")]), tmp_path / "o2", "source", seed=1)
    levels = r["files"][0]["levels"]
    assert {"source", "current_dm32_to_pi", "mbe_2400", "imbe_4400_needs_new_mode"} <= set(levels)
