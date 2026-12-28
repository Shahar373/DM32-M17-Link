# SPDX-License-Identifier: MIT
import hashlib
import json
import struct

import numpy as np
import pytest

from lrdlab import iq as I

FS = 48000


def tone(n=FS, f=5000., snr=.05, seed=0, a=.4):
    r = np.random.default_rng(seed)
    return a * (np.exp(2j * np.pi * f * np.arange(n) / FS) + r.normal(0, snr, n) + 1j * r.normal(0, snr, n))


def peak(q):
    F = np.abs(np.fft.fft(q.z[:FS]))
    return np.fft.fftfreq(F.size, 1 / q.rate)[F.argmax()]


def codes(q, level=None):
    return {i.code for i in q.issues if level in (None, i.level)}


@pytest.mark.parametrize("bits, rf64", [(16, False), (32, False), (16, True), (32, True)])
def test_wav(tmp_path, bits, rf64):
    q = I.load(I.write_wav(tmp_path / "a.wav", tone(), FS, 145_000_000, bits, rf64, gain=1.))
    assert q.ok and q.rate == FS and q.center == 145e6 and q.z.size == FS and q.start_utc.startswith("2026-01-01T00:00") and peak(q) == 5000
    assert np.abs(q.z - tone()).max() < 1e-4


def test_wav_without_center_and_by_hand(tmp_path):
    p = I.write_wav(tmp_path / "SDR_433500000Hz.wav", tone(), FS)
    q = I.load(p)
    assert q.center is None and "center" in codes(q, "warning") and q.meta["name_suggests_hz"] == 433500000          # suggested, not used
    assert I.load(p, center=1e6).center == 1e6


def test_wav_unusual_chunks_and_24_bit(tmp_path):
    z = tone(4800)
    v = np.empty(9600)
    v[::2], v[1::2] = z.real, z.imag
    i = np.round(v * 2 ** 23).astype(np.int32)
    d = i.astype("<i4").view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    f = struct.pack("<HHIIHHHHI", 0xFFFE, 2, FS, FS * 6, 6, 24, 22, 24, 3) + struct.pack("<H", 1) + b"\0" * 14
    b = b"LIST" + struct.pack("<I", 3) + b"abc\0" + b"fmt " + struct.pack("<I", len(f)) + f + b"data" + struct.pack("<I", len(d)) + d + b"JUNK" + struct.pack("<I", 0)
    (tmp_path / "x.wav").write_bytes(b"RIFF" + struct.pack("<I", 4 + len(b)) + b"WAVE" + b)
    q = I.load(tmp_path / "x.wav")
    assert np.abs(q.z - z).max() < 1e-6 and q.kind == "WAV RIFF, 24 bit integer"


def test_cut_and_unfinished_wavs(tmp_path):
    p = I.write_wav(tmp_path / "a.wav", tone(), FS, 1e6)
    b = p.read_bytes()
    p.write_bytes(b[:-1000])
    q = I.load(p)
    assert "truncated" in codes(q, "error") and q.z.size == FS - 250
    k = b.index(b"data")
    p.write_bytes(b[:k + 4] + b"\xff" * 4 + b[k + 8:])
    q = I.load(p)
    assert "size" in codes(q, "warning") and q.z.size == FS


def test_not_iq(tmp_path):
    import wave
    for ch in (1, 2):
        with wave.open(str(tmp_path / f"{ch}.wav"), "wb") as w:
            w.setnchannels(ch)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(np.repeat((tone(8000).real * 20000).astype("<i2"), ch).tobytes())
    with pytest.raises(ValueError, match="channel"):
        I.load(tmp_path / "1.wav")
    assert "one-channel" in codes(I.load(tmp_path / "2.wav"), "error")
    (tmp_path / "n.wav").write_bytes(b"hello world, no wav")
    with pytest.raises(ValueError):
        I.load(tmp_path / "n.wav")


@pytest.mark.parametrize("f, dt, top", [("cs16le", "<i2", 32768), ("cs16be", ">i2", 32768), ("cf32le", "<f4", 1), ("cf32be", ">f4", 1), ("cs8", "i1", 128), ("cu8", "u1", 128)])
def test_raw_with_sidecar(tmp_path, f, dt, top):
    z = tone()
    v = np.empty(2 * z.size)
    v[::2], v[1::2] = z.real * top, z.imag * top
    (tmp_path / "a.iq").write_bytes((v + 127.5 if f == "cu8" else v).round(0 if top > 1 else 9).astype(dt).tobytes())
    m = dict(sample_format=f, sample_rate_hz=FS, center_frequency_hz=7e6, iq_order="IQ", rf_gain_db=30, sample_count=FS)
    (tmp_path / "a.json").write_text(json.dumps(m))
    q = I.load(tmp_path / "a.iq")
    assert q.ok and peak(q) == 5000 and q.settings["rf_gain_db"] == 30 and np.abs(q.z - z).max() < (.01 if top == 128 else 1e-4)                    # the gain is told, not applied
    assert peak(I.load(tmp_path / "a.iq", order="QI")) == -5000
    (tmp_path / "a.json").write_text(json.dumps({**m, "sample_count": 5}))
    assert "sample-count" in codes(I.load(tmp_path / "a.iq"), "error")


def test_raw_needs_its_sidecar_and_wrong_endianness_shows(tmp_path):
    z = tone(a=.02)
    v = np.empty(2 * z.size)
    v[::2], v[1::2] = z.real, z.imag
    (tmp_path / "a.iq").write_bytes((v * 32768).round().astype(">i2").tobytes())
    with pytest.raises(ValueError, match="sidecar"):
        I.load(tmp_path / "a.iq")
    (tmp_path / "a.json").write_text(json.dumps(dict(sample_format="cs16le", sample_rate_hz=FS)))
    assert {"byte-order"} <= codes(I.load(tmp_path / "a.iq"), "error") and "iq-order" in codes(I.load(tmp_path / "a.iq"), "warning")
    (tmp_path / "f.iq").write_bytes(v.astype(">f4").tobytes())
    (tmp_path / "f.json").write_text(json.dumps(dict(sample_format="cf32le", sample_rate_hz=FS)))
    assert not I.load(tmp_path / "f.iq").ok


def test_sigmf(tmp_path):
    z = tone().astype("<c8")
    (tmp_path / "a.sigmf-data").write_bytes(z.tobytes())
    m = {"global": {"core:datatype": "cf32_le", "core:sample_rate": FS, "core:version": "1.0.0", "core:sha512": hashlib.sha512(z.tobytes()).hexdigest()},
         "captures": [{"core:sample_start": 0, "core:frequency": 433e6, "core:global_index": 0}, {"core:sample_start": 24000, "core:frequency": 433e6, "core:global_index": 25000}], "annotations": []}
    p = tmp_path / "a.sigmf-meta"
    p.write_text(json.dumps(m))
    q = I.load(tmp_path / "a.sigmf-data")
    assert q.ok and q.center == 433e6 and q.gaps == [(24000, 1000)] and len(q.segments()) == 2 and (q.z == z).all()
    m["global"]["core:sha512"] = "0"
    m["captures"][1]["core:frequency"] = 434e6
    p.write_text(json.dumps(m))
    assert {"hash", "retuned"} <= codes(I.load(p), "error")
    for bad in ("rf32_le", "ci16", "cx9_le"):
        m["global"]["core:datatype"] = bad
        p.write_text(json.dumps(m))
        with pytest.raises(ValueError):
            I.load(p)


def test_level_clipping_and_the_channel(tmp_path):
    q = I.load(I.write_wav(tmp_path / "c.wav", tone(a=1.6), FS, 1e6, gain=1.))
    assert "clipping" in codes(q, "error")
    q = I.load(I.write_wav(tmp_path / "d.wav", tone(), FS, 1e6, gain=1.), start=.25, seconds=.5)
    assert q.z.size == 24000
    y = I.channel(q, 4000.)
    F = np.abs(np.fft.fft(y))
    assert y.size == 12000 and np.fft.fftfreq(y.size, 1 / 24000)[F.argmax()] == 1000
    with pytest.raises(ValueError, match="outside"):
        I.channel(q, 30000.)
