# SPDX-License-Identifier: MIT
import struct

import numpy as np
import pytest
from conftest import make_wav

from audiolab import wavio
from audiolab.resample import resample
from audiolab.wavio import WavError, read_wav, write_wav


@pytest.mark.parametrize("bits", [8, 16, 24, 32])
def test_pcm_depths(bits):
    x = 0.5 * np.sin(2 * np.pi * 300 * np.arange(800) / 8000)
    a = read_wav(make_wav(x, bits=bits))
    assert a.rate == 8000 and a.channels == 1 and a.samples.size == 800
    tol = 1 / 100 if bits == 8 else 1e-4
    assert np.max(np.abs(a.samples - x)) < tol


@pytest.mark.parametrize("bits", [32, 64])
def test_float(bits):
    x = 0.5 * np.sin(np.arange(500) / 7)
    a = read_wav(make_wav(x, bits=bits, fmt=3))
    assert a.source_format.startswith("IEEE float") and np.max(np.abs(a.samples - x)) < 1e-6


@pytest.mark.parametrize("fmt,bits", [(1, 16), (1, 24), (3, 32)])
def test_extensible(fmt, bits):
    a = read_wav(make_wav(np.zeros(100) + 0.25, bits=bits, fmt=fmt, extensible=True))
    assert a.samples.size == 100 and abs(a.samples[0] - 0.25) < 1e-3


def test_stereo_mixed_to_mono():
    left = np.full(400, 0.5)
    right = np.full(400, -0.1)
    a = read_wav(make_wav(np.stack([left, right], axis=1), channels=2))
    assert a.channels == 2 and np.allclose(a.samples, 0.2, atol=1e-4)
    assert any("mixed down" in w for w in a.warnings)


def test_extra_chunks_before_data_and_odd_padding():
    list_chunk = b"LIST" + struct.pack("<I", 5) + b"INFOx" + b"\x00"
    a = read_wav(make_wav(np.zeros(101), bits=8, extra_chunks=list_chunk))
    assert a.samples.size == 101


@pytest.mark.parametrize("blob,msg", [
    (b"", "empty"), (b"RIFF", "too short"), (b"OggS" + b"\x00" * 40, "Not a WAV"),
    (b"RIFX" + b"\x00" * 40, "Big-endian"), (b"RF64" + b"\x00" * 40, "RF64"),
])
def test_invalid_headers(blob, msg):
    with pytest.raises(WavError, match=msg):
        read_wav(blob)


@pytest.mark.parametrize("tag,name", [(2, "ADPCM"), (6, "A-law"), (7, "mu-law"), (0x55, "MP3")])
def test_unsupported_encodings(tag, name):
    w = bytearray(make_wav(np.zeros(10)))
    w[20:22] = struct.pack("<H", tag)
    with pytest.raises(WavError, match=name):
        read_wav(bytes(w))


def test_unsupported_depth_and_rate_and_channels():
    w = bytearray(make_wav(np.zeros(10)))
    w[34:36] = struct.pack("<H", 12)
    with pytest.raises(WavError, match="12-bit"):
        read_wav(bytes(w))
    with pytest.raises(WavError, match="Sample rate"):
        read_wav(make_wav(np.zeros(10), rate=1000))
    w = bytearray(make_wav(np.zeros(10)))
    w[22:24] = struct.pack("<H", 0)
    with pytest.raises(WavError, match="0 channels"):
        read_wav(bytes(w))


def test_missing_chunks():
    with pytest.raises(WavError, match="data"):
        read_wav(b"RIFF" + struct.pack("<I", 28) + b"WAVEfmt " + struct.pack("<I", 16) +
                 struct.pack("<HHIIHH", 1, 1, 8000, 16000, 2, 16))
    with pytest.raises(WavError, match="fmt"):
        read_wav(b"RIFF" + struct.pack("<I", 16) + b"WAVEdata" + struct.pack("<I", 0))


def test_empty_data_chunk_reads_as_empty():
    a = read_wav(make_wav(np.zeros(0)))
    assert a.samples.size == 0 and a.duration == 0


def test_truncated_and_partial_frame_warn():
    w = make_wav(np.zeros(100))
    a = read_wav(w[:-11])           # truncated mid-sample: declared size larger than present
    assert a.samples.size == 94 and any("truncated" in x for x in a.warnings)
    assert any("partial" in x for x in a.warnings)


def test_nan_float_replaced():
    a = read_wav(make_wav(np.array([0.1, np.nan, np.inf, -0.1]), bits=32, fmt=3))
    assert np.all(np.isfinite(a.samples)) and any("NaN" in w for w in a.warnings)


def test_too_long(monkeypatch):
    monkeypatch.setattr(wavio, "MAX_SECONDS", 1)
    with pytest.raises(WavError, match="too long"):
        read_wav(make_wav(np.zeros(16001)))


def test_paths(tmp_path):
    with pytest.raises(WavError, match="not found"):
        read_wav(tmp_path / "nope.wav")
    with pytest.raises(WavError, match="folder"):
        read_wav(tmp_path)


def test_hebrew_path_with_spaces_round_trip(tmp_path, speech):
    p = write_wav(tmp_path / "תיקייה עם רווח" / "הקלטה ראשונה.wav", speech, 8000)
    a = read_wav(p)
    assert a.name == "הקלטה ראשונה.wav" and a.samples.size == speech.size
    assert not list(p.parent.glob("*.part"))


def test_write_failure_leaves_no_temp_file(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(wavio, "wav_bytes", boom)
    with pytest.raises(OSError):
        write_wav(tmp_path / "x.wav", np.zeros(10), 8000)
    assert list(tmp_path.iterdir()) == []


def test_int16_conversion_clips():
    assert list(wavio.to_int16(np.array([2.0, -2.0, 0.0]))) == [32767, -32768, 0]


@pytest.mark.parametrize("src", [11025, 16000, 22050, 44100, 48000, 96000])
def test_resample_to_8k_keeps_tone(src):
    t = np.arange(src) / src
    y = resample(0.5 * np.sin(2 * np.pi * 1000 * t), src, 8000)
    assert abs(y.size - 8000) <= 1
    f = np.abs(np.fft.rfft(y[1000:7000] * np.hanning(6000)))
    assert abs(np.argmax(f) * 8000 / 6000 - 1000) < 3
    assert 0.45 < np.max(np.abs(y[1000:-1000])) < 0.55


def test_resample_rejects_alias():
    t = np.arange(48000) / 48000
    y = resample(np.sin(2 * np.pi * 6000 * t), 48000, 8000)
    assert np.sqrt(np.mean(y[500:-500] ** 2)) < 1e-3


def test_resample_upsample_and_edge_cases():
    assert resample(np.zeros(0), 44100, 8000).size == 0
    x = np.random.default_rng(0).standard_normal(100)
    assert np.array_equal(resample(x, 8000, 8000), x)
    assert resample(np.ones(800), 8000, 16000).size == 1600
    with pytest.raises(ValueError):
        resample(np.ones(10), 0, 8000)
