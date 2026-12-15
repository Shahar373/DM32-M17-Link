# SPDX-License-Identifier: MIT
import os
import tracemalloc

import numpy as np
import pytest
from conftest import backends_available

from audiolab import codecs, corpus, golden
from audiolab.codecs import CodecError, CodecUnavailable, open_session, run_codec

AVAILABLE = backends_available()


def test_at_least_one_backend():
    assert any(b in AVAILABLE for b in ("reference", "system")), "install pycodec2 (INSTALL_AUDIO_LAB)"


@pytest.mark.parametrize("backend", AVAILABLE)
@pytest.mark.parametrize("mode", [3200, 1600])
def test_frame_geometry(backend, mode):
    with open_session(mode, backend) as s:
        assert s.spf == (160 if mode == 3200 else 320)
        bits = s.encode(np.zeros(s.spf, dtype=np.int16))
        assert len(bits) == 8
        assert s.decode(bits).shape == (s.spf,)


@pytest.mark.parametrize("backend", AVAILABLE)
@pytest.mark.parametrize("n", [1, 159, 160, 161, 319, 321, 8003])
def test_partial_frames_are_padded(backend, n):
    x = 0.2 * np.sin(np.arange(n) / 5)
    for mode in (3200, 1600):
        r = run_codec(x, mode, backend)
        spf = 160 if mode == 3200 else 320
        assert r.frames == -(-n // spf) and r.pad_samples == r.frames * spf - n
        assert r.decoded.size == n and len(r.bits) == (r.frames + 2) * 8


@pytest.mark.parametrize("backend", AVAILABLE)
def test_silence_stays_quiet(backend):
    for mode in (3200, 1600):
        r = run_codec(np.zeros(8000), mode, backend)
        assert np.max(np.abs(r.decoded)) < 0.01 and r.decode_failures == 0


def test_empty_input():
    r = run_codec(np.zeros(0), 3200, AVAILABLE[0])
    assert r.frames == 0 and r.decoded.size == 0


def test_speech_round_trip_and_alignment(speech):
    from audiolab.metrics import envelope_correlation
    for b in AVAILABLE:
        for m in (3200, 1600):
            r = run_codec(speech, m, b)
            assert r.delay_samples == codecs.nominal_delay(b, m)
            assert envelope_correlation(speech, r.decoded) > 0.85, (b, m)


def test_reference_backends_bit_identical(speech):
    refs = [b for b in ("reference", "system", "ref-pinned") if b in AVAILABLE]
    if len(refs) < 2:
        pytest.skip("needs two reference backends")
    for m in (3200, 1600):
        streams = {b: run_codec(speech, m, b).bits for b in refs}
        assert len(set(streams.values())) == 1, {k: v[:16].hex() for k, v in streams.items()}


def test_reference_decoder_noise_is_process_global(speech):
    """Finding (Phase 22A): libcodec2's codec2_rand() is one process-wide static generator (sine.c), so the reference
    DECODER output depends on what ran before in the process; its ENCODER output does not. c2fx keeps the noise
    state in each decoder object. The lab therefore compares reference runs by bit stream, not by PCM."""
    b = "reference" if "reference" in AVAILABLE else AVAILABLE[0]
    if b not in ("reference", "system", "ref-pinned"):
        pytest.skip("no reference backend")
    a, c = run_codec(speech, 3200, b), run_codec(speech, 3200, b)
    assert a.bits == c.bits
    ra, rc = metrics_rms(a.decoded), metrics_rms(c.decoded)
    assert abs(ra - rc) < 0.5


def metrics_rms(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)


def test_repeated_processing_deterministic_and_bounded(speech):
    b = "radio-fx" if "radio-fx" in AVAILABLE else AVAILABLE[0]
    exact_pcm = b == "radio-fx"
    first = run_codec(speech, 3200, b)
    tracemalloc.start()
    for _ in range(3):
        run_codec(speech, 3200, b)
    base = tracemalloc.get_traced_memory()[0]
    for _ in range(15):
        r = run_codec(speech, 3200, b)
        assert r.bits == first.bits
        assert np.array_equal(r.raw_decoded, first.raw_decoded) or not exact_pcm
    grown = tracemalloc.get_traced_memory()[0] - base
    tracemalloc.stop()
    assert grown < 2_000_000


def test_init_failures(monkeypatch):
    with pytest.raises(ValueError, match="Unsupported"):
        open_session(2400)
    with pytest.raises(ValueError, match="Unknown backend"):
        open_session(3200, "nope")
    monkeypatch.setenv("AUDIOLAB_NATIVE", "/nonexistent/lib.so")
    monkeypatch.setattr(codecs._Native, "lib", None)
    with pytest.raises(CodecUnavailable, match="not built"):
        open_session(3200, "radio-fx")


def test_auto_falls_back_when_pycodec2_missing(monkeypatch):
    import builtins
    real = builtins.__import__

    def fake(name, *a, **k):
        if name == "pycodec2":
            raise ImportError("simulated missing wheel")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake)
    if "system" in AVAILABLE:
        assert open_session(3200, "auto").backend == "system"
    monkeypatch.setattr(codecs, "_find_system_libcodec2", lambda: None)
    with pytest.raises(CodecUnavailable, match="No Codec 2 backend"):
        open_session(3200, "auto")


def test_codec_constructor_error_is_reported(monkeypatch):
    pytest.importorskip("pycodec2")
    import pycodec2

    class Broken:
        def __init__(self, mode):
            raise RuntimeError("simulated init failure")
    monkeypatch.setattr(pycodec2, "Codec2", Broken)
    with pytest.raises(CodecError, match="failed to initialise"):
        open_session(3200, "reference")


def test_decode_failure_is_counted(monkeypatch, speech):
    b = AVAILABLE[0]
    real = codecs.open_session

    def flaky(mode, backend="auto"):
        s = real(mode, backend)
        dec = s.decode
        n = {"i": 0}

        def d(bits):
            n["i"] += 1
            if n["i"] % 10 == 0:
                raise CodecError("simulated")
            return dec(bits)
        s.decode = d
        return s
    monkeypatch.setattr(codecs, "open_session", flaky)
    r = run_codec(speech[:8000], 3200, b)
    assert r.decode_failures == 5 and r.decoded.size == 8000


@pytest.mark.skipif("radio-fx" not in AVAILABLE, reason="native backend not built")
def test_radio_fx_lost_frame_concealment_and_cleanup(speech):
    r = run_codec(speech, 3200, "radio-fx", lost_frames={50, 51, 52, 53, 54, 55, 56, 57})
    seg = r.raw_decoded[56 * 160:58 * 160]
    assert np.max(np.abs(seg)) == 0       # after 4 repeats + tail, the decoder is silent (c2fx contract)
    lib = codecs._Native.load()
    for _ in range(200):                   # open/close churn must not leak handles
        s = open_session(1600, "radio-fx")
        s.close()
        s.close()                          # double close is harmless
    assert lib is codecs._Native.lib


def test_golden_vectors():
    assert golden.check_golden()


@pytest.mark.skipif("radio-fx" not in AVAILABLE, reason="native backend not built")
def test_c2fx_known_first_frame():
    with open_session(3200, "radio-fx") as s:
        assert s.encode(np.zeros(160, dtype=np.int16)) == golden.C2FX_FIRST_FRAME


def test_long_recording(speech):
    x = np.tile(speech, 25)                # 150 s
    r = run_codec(x, 1600, AVAILABLE[0])
    assert r.frames == -(-x.size // 320) and r.decoded.size == x.size and r.decode_failures == 0
