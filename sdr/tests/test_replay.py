# SPDX-License-Identifier: MIT
"""Deterministic replay and bounded recording (SYNTHETIC IQ)."""
import json
import time

import numpy as np
import pytest

from m17link_sdr import channel, replay as R, sources, testsig

TEXTS = ["הכול תקין", "HELLO FROM PLUTO", "TEST 008 בדיקה בעברית 4Z5ABC"]


@pytest.fixture(scope="module")
def rec(tmp_path_factory):
    tr = testsig.build(TEXTS, rate=250_000.0, offset_hz=50_000.0)
    z = channel.apply(tr.z, tr.rate, channel.Impairments(cnr_db=25), seed=5, signal_power=tr.signal_power)
    d = tmp_path_factory.mktemp("rec")
    return R.write_sigmf(d / "three", z, tr.rate, 433_475_000.0, label="SYNTHETIC", sdr_model="synthetic",
                         offset_hz=50_000.0, notes="test"), len(z)


def test_metadata_fields(rec):
    meta, n = rec
    g = json.loads(meta.read_text())["global"]
    for k in ("core:sample_rate", "core:datatype", "core:hw", "m17link:device_id", "m17link:gain",
              "m17link:freq_correction_hz", "m17link:duration_s", "m17link:dropped_samples", "m17link:synthetic"):
        assert k in g
    assert g["core:datatype"] == "ci16_le" and g["m17link:duration_s"] == pytest.approx(n / 250_000.0)


def test_hebrew_exact_from_ci16(rec):
    for rx in ("modem", "baseline"):
        out = R.replay_decode(rec[0], rx, chunk="variable", seed=3)
        assert [m["text"] for m in out["messages"]] == TEXTS
        assert out["label"] == "SYNTHETIC"


def test_deterministic(rec):
    a = [(len(b.z), b.gap, b.wall) for b in R.replay(rec[0], chunk="variable", seed=9)]
    b = [(len(b.z), b.gap, b.wall) for b in R.replay(rec[0], chunk="variable", seed=9)]
    assert [x[:2] for x in a] == [x[:2] for x in b]
    assert np.allclose(np.diff([x[2] for x in a]), np.diff([x[2] for x in b]))
    assert sum(x[0] for x in a) == rec[1]
    d1 = R.replay_decode(rec[0], "modem", chunk="variable", seed=9)
    d2 = R.replay_decode(rec[0], "modem", chunk="variable", seed=9)
    assert [(m["text"], m["sample"]) for m in d1["messages"]] == [(m["text"], m["sample"]) for m in d2["messages"]]
    assert d1["counters"] == d2["counters"]


def test_accelerated_pacing(rec):
    secs = rec[1] / 250_000.0
    t0 = time.perf_counter()
    n = sum(len(b.z) for b in R.replay(rec[0], mode="accelerated", factor=8.0, chunk=25_000))
    dt = time.perf_counter() - t0
    assert n == rec[1]
    assert secs / 8 * 0.9 <= dt <= secs / 8 + 1.0


def test_drops_flag_gaps_and_reach_decoder(rec):
    drops = [(100_000, 3000), (250_000, 70_000)]
    blocks = list(R.replay(rec[0], chunk=30_000, drops=drops))
    assert sum(len(b.z) for b in blocks) == rec[1] - 73_000
    assert sum(b.gap for b in blocks) == 2
    out = R.replay_decode(rec[0], "modem", chunk=30_000, drops=drops)
    assert out["gaps"] == 2 and out["counters"]["discontinuities"] == 2
    assert all(m["text"] in TEXTS for m in out["messages"])        # never a corrupted message


def test_size_bound_and_no_overwrite(tmp_path):
    z = np.zeros(1000, np.complex64)
    with pytest.raises(ValueError):
        R.write_sigmf(tmp_path / "big", z, 250_000.0, None, max_bytes=3999)
    R.write_sigmf(tmp_path / "ok", z, 250_000.0, None, max_bytes=4000)
    with pytest.raises(FileExistsError):
        R.write_sigmf(tmp_path / "ok", z, 250_000.0, None)


def test_bounded_record(tmp_path):
    src = sources.SyntheticSource([{"kind": "sms", "text": "שלום"}] * 3, rate=250_000.0, realtime=False,
                                  repeat=True)
    src.open()
    r = R.record(src, tmp_path / "bounded", max_seconds=0.5, max_bytes=10 ** 9)
    assert r["samples"] == 125_000 and r["stopped"] == "limit"
    src2 = sources.SyntheticSource([{"kind": "sms", "text": "x"}], rate=250_000.0, realtime=False, repeat=True)
    src2.open()
    r2 = R.record(src2, tmp_path / "bytes", max_seconds=10.0, max_bytes=40_000)
    assert r2["bytes"] <= 40_000 and r2["samples"] == 10_000
    g = json.loads(r2["meta"].read_text())["global"]
    assert g["m17link:synthetic"] is True and g["m17link:bounds"]["max_bytes"] == 40_000
