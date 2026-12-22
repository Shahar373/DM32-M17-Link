# SPDX-License-Identifier: MIT
"""FP2.1 audio research tool (tools/audio-lab/fp21). SYNTHETIC inputs only, pure Python: no test here skips (CI's full job treats a skip as a
failure). The tests that need the locally built codecs are in research/fp21-audio-quality/test_native.py."""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

LAB = Path(__file__).resolve().parents[2] / "tools" / "audio-lab"
sys.path.insert(0, str(LAB))

from audiolab import rfdsp                                          # noqa: E402
from audiolab.wavio import read_wav, write_wav                      # noqa: E402
from fp21 import c2bits, cli, enhance, page                        # noqa: E402

FS = 8000


def voiced(seconds=2.0, f0=125):
    x = np.zeros(int(seconds * FS))
    x[:: FS // f0] = 1.0
    for i in range(1, x.size):
        x[i] += 0.9 * x[i - 1]
    return 0.3 * x / np.abs(x).max()


def test_silence_frame_is_read_as_silent_and_unvoiced():
    p = c2bits.unpack(c2bits.SILENCE)
    assert p["voiced"] == (0, 0) and p["energy_db"] == -10.0


def test_analysis_counts_silence_frames_only_inside_a_call():
    other = bytes.fromhex("c1d2e3f405162738")
    bits = c2bits.SILENCE * 8 + (other + c2bits.SILENCE) * 20 + c2bits.SILENCE * 8
    a = c2bits.analyse(bits)
    assert a["frames"] == 56 and a["silence_frames_mid_call"] == 20


def test_octave_jumps_need_two_voiced_frames():
    f0 = np.array([100.0, 200.0, 200.0, 100.0])
    assert c2bits.octave_jumps(f0, np.array([True, True, True, False])) == (1, 2)


def test_level_match_gives_one_level_and_never_clips():
    x = voiced()
    peaky = x * 0.1
    peaky[100] = 0.9                                  # this one limits how loud the whole set can be
    out = page.level_match({"a": x, "b": peaky})
    rms = [rfdsp.active_rms(v) for v in out.values()]
    assert math.isclose(rms[0], rms[1], rel_tol=1e-6)
    assert max(np.abs(v).max() for v in out.values()) <= page.PEAK + 1e-9


def test_blind_page_hides_variant_names_in_file_names(tmp_path):
    page.build([{"id": "x", "title": "<b>t</b>", "signals": {"source": voiced(), "current": voiced() * 0.5}}],
               tmp_path, "t", seed=1)
    files = sorted(p.name for p in (tmp_path / "audio").iterdir())
    assert len(files) == 2 and not any("source" in f or "current" in f for f in files)
    assert "<b>t</b>" not in (tmp_path / "index.html").read_text(encoding="utf-8")   # escaped in the data block
    assert {c["variant"] for c in json.loads((tmp_path / "key.json").read_text(encoding="utf-8"))["items"][0]["clips"]} == {
        "source", "current"}


def test_every_candidate_keeps_length_and_stays_in_range():
    x = voiced()
    for name, (fn, _) in enhance.candidates().items():
        y = fn(x)
        assert y.size == x.size, name
        assert np.abs(y).max() <= 1.0, name


def test_received_recording_is_processed_and_the_original_is_untouched(tmp_path):
    src = write_wav(tmp_path / "in" / "שיחה 1.wav", voiced(), FS)
    before = src.read_bytes()
    r = cli.process(cli.collect([str(src.parent)]), tmp_path / "out", "received", seed=1)
    assert src.read_bytes() == before
    info = r["files"][0]
    assert "stoi_vs_source" not in info and "no clean reference" in info["note"]
    assert (tmp_path / "out" / "index.html").exists() and read_wav(src).rate == FS


def test_output_folder_is_never_overwritten(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "keep").write_text("x")
    with pytest.raises(SystemExit):
        cli.process([], tmp_path / "out", "received")


def test_no_product_code_uses_the_research_code():
    root = LAB.parents[1]
    bad = []
    for d in ("gateway/vgw", "gateway/m17link_gateway", "gateway/deployment", "sdr/m17link_sdr", "station_map/m17link_station_map",
              "home_station", "studio", "host", "firmware/scripts", "firmware/rf_tree", "firmware/apps", "firmware/overlays"):
        assert (root / d).is_dir(), d
        for f in (root / d).rglob("*"):
            if f.suffix in (".py", ".sh", ".toml", ".txt", ".mk", ".patch", ".c", ".h") and f.is_file():
                t = f.read_text(encoding="utf-8", errors="replace")
                if any(w in t for w in ("audio-lab/fp21", "fp21-audio-quality", "import fp21", "from fp21", "pyrnnoise", "pystoi")):
                    bad.append(str(f.relative_to(root)))
    assert not bad
