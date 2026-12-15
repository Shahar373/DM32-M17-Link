# SPDX-License-Identifier: MIT
import hashlib

import numpy as np
import pytest

from audiolab import corpus, metrics, pipeline
from audiolab import processing as P
from audiolab.wavio import Audio


@pytest.mark.parametrize("sid", list(P.STAGES))
def test_stage_shapes_and_finite(sid, speech):
    y, log = P.apply(speech, [sid])
    assert y.shape == speech.shape and np.all(np.isfinite(y))
    assert log[0]["id"] == sid and log[0]["state_bytes"] >= 0


def test_unknown_stage():
    with pytest.raises(ValueError):
        P.apply(np.zeros(10), ["warp"])


def test_peak_limiter_prevents_clipping():
    x = corpus.generate("clipped") * 1.0
    y = P.peak_limit(x * 2)
    assert np.max(np.abs(y)) <= 10 ** (-1 / 20) + 1e-9


def test_agc_raises_quiet_speech():
    x = corpus.generate("low_volume")
    y = P.agc(x)
    assert metrics.describe(y, 8000)["active_rms_dbfs"] > metrics.describe(x, 8000)["active_rms_dbfs"] + 10


def test_noise_reduction_improves_snr_estimate():
    x = corpus.generate("office_10db")
    y = P.noise_reduce(x)
    assert metrics.describe(y, 8000)["snr_estimate_db"] > metrics.describe(x, 8000)["snr_estimate_db"] + 1


def test_dc_and_hpf_remove_offset(speech):
    y = P.highpass(P.dc_remove(speech + 0.1))
    assert abs(np.mean(y[2000:])) < 0.005


def test_gate_attenuates_noise_floor():
    x = corpus.generate("noise_floor")
    assert metrics.describe(P.noise_gate(x), 8000)["rms_dbfs"] < metrics.describe(x, 8000)["rms_dbfs"] - 10


def test_metrics_properties(speech):
    assert metrics.stoi(speech, speech) > 0.999
    rng = np.random.default_rng(1)
    s = [metrics.stoi(speech, speech + rng.standard_normal(speech.size) * k) for k in (0.005, 0.05, 0.3)]
    assert s[0] > s[1] > s[2]
    assert metrics.si_sdr(speech, speech) > 60
    assert metrics.stoi(np.zeros(8000), np.zeros(8000)) is None
    assert metrics.si_sdr(np.zeros(100), np.ones(100)) is None
    d = metrics.describe(np.zeros(0), 8000)
    assert d["empty"] and d["silent"]


def test_describe_flags_clipping_and_silence():
    d = metrics.describe(corpus.generate("clipped"), 8000)
    assert d["clipping_pct"] > 1 and d["clip_runs"] > 0
    assert metrics.describe(corpus.generate("silence"), 8000)["silent"]


def test_corpus_deterministic_and_bounded():
    for k in corpus.ITEMS:
        a, b = corpus.generate(k), corpus.generate(k)
        assert hashlib.sha256(a.tobytes()).digest() == hashlib.sha256(b.tobytes()).digest()
        assert np.max(np.abs(a)) <= 1.0 and a.size > 0


def test_pipeline_warnings_for_clipped_silent_empty():
    an = pipeline.analyze(Audio(samples=corpus.generate("clipped"), rate=8000, name="c.wav"), ui=False)
    assert any(w["code"] == "clipping" for w in an.report["warnings"])
    an = pipeline.analyze(Audio(samples=np.zeros(8000), rate=8000, name="s.wav"), ui=False)
    assert any(w["code"] == "silent" for w in an.report["warnings"])
    assert an.report["tracks"]["c3200"]["compare_to_original"]["stoi"] is None
    with pytest.raises(ValueError, match="empty"):
        pipeline.analyze(Audio(samples=np.zeros(0), rate=8000, name="e.wav"))


def test_pipeline_resamples_and_exports(tmp_path):
    from audiolab.resample import resample
    x = resample(corpus.generate("demo_male"), 8000, 44100)
    an = pipeline.analyze(Audio(samples=x, rate=44100, channels=2, name="שיחה: בדיקה?.wav"),
                          stages=["dc", "hpf", "agc", "softlimit"])
    assert set(an.tracks) == {"source", "original", "processed", "c3200", "c1600"}
    out = pipeline.export(an, tmp_path)
    assert "?" not in out.name and ":" not in out.name and "שיחה" in out.name
    names = {p.name for p in out.iterdir()}
    assert {"original.wav", "codec2_3200.wav", "codec2_1600.wav", "report.json", "report.md", "report.html",
            "processed_input.wav", "original_fullband.wav"} == names
    out2 = pipeline.export(an, tmp_path)
    assert out2 != out


def test_safe_name():
    assert pipeline.safe_name('a<b>c:"d|e?*.wav') == "a_b_c__d_e__"
    assert pipeline.safe_name("...") == "recording"
    assert pipeline.safe_name("") == "recording"
