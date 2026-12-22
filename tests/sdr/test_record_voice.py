# SPDX-License-Identifier: MIT
"""``m17link_sdr record-voice`` from a SYNTHETIC recording: only the named station's call is written, at 8 kHz."""
from __future__ import annotations

import argparse
import pathlib
import sys
import wave

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sdr"))

import m17link_sdr  # noqa: E402,F401  (puts the SDK on sys.path)
from m17link_sdr import record_voice  # noqa: E402
from m17link_sdr.voice import stream_iq  # noqa: E402

from m17link import voice_msg  # noqa: E402

pytestmark = pytest.mark.skipif(not voice_msg.Codec2().available, reason="libcodec2 is not installed")


@pytest.mark.parametrize("mode,codec_bytes", [(3200, 16), (1600, 8)])
def test_records_only_the_named_station(tmp_path, mode, codec_bytes):
    gap = np.zeros(200_000, np.complex64)
    mine, _ = stream_iq(bytes(codec_bytes * 25), mode, src="N0FLD")
    other, _ = stream_iq(bytes(codec_bytes * 25), mode, src="N0OTHER")
    z = np.concatenate([gap, other, gap, mine, gap]).astype(np.complex64)
    rec = tmp_path / "r.sigmf-data"
    z.tofile(rec)
    (tmp_path / "r.sigmf-meta").write_text('{"global": {"core:datatype": "cf32_le", "core:sample_rate": 250000,'
                                           ' "m17link:synthetic": true}}')
    p = argparse.ArgumentParser()
    record_voice.add_arguments(p)
    a = p.parse_args(["--src", "N0FLD", "--source", "file", "--file", str(rec), "--out", str(tmp_path / "wav")])
    assert record_voice.run(a) == 0
    files = list((tmp_path / "wav").glob("*.wav"))
    assert len(files) == 1 and "N0FLD" in files[0].name
    with wave.open(str(files[0])) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (8000, 1, 2)
        assert w.getnframes() == pytest.approx(8000, rel=0.1)
