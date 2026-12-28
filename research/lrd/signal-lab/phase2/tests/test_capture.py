# SPDX-License-Identifier: MIT
import hashlib
import json

import numpy as np
import pytest

from lrdlab import capture as C


@pytest.fixture
def cap(tmp_path):
    r = np.random.default_rng(1)
    x = np.convolve(r.normal(0, 3000, 8000), np.ones(3) / 2, "same").astype(np.int16)
    return x, C.write(tmp_path / "c", x, "c", [(1000, 50, "overrun"), (4000, None)], gain_calibration=C.NOMINAL)


def change(d, f):
    p = d / "capture.json"
    m = json.loads(p.read_text())
    f(m)
    p.write_text(json.dumps(m))
    return C.read(d)


def test_round_trip_keeps_every_bit_and_every_unknown(cap):
    x, d = cap
    c = C.read(d)
    assert c.ok and (c.x == x).all() and c.x.dtype == np.int16 and c.label == "SYNTHETIC"
    assert c.meta["center_frequency_hz"] is None and c.meta["dropped_samples"] is None and "L_UNKNOWN" in c.codes
    assert (d / "capture.raw").read_bytes() == x.astype("<i2").tobytes()


def test_gaps_cut_and_time_is_lost_after_an_unknown_one(cap):
    c = C.read(cap[1])
    assert c.segments() == [(0, 1000), (1000, 4000), (4000, 8000)] and c.longest() == (4000, 8000)
    assert c.time_of(999) == 999 and c.time_of(1000) == 1050 and c.time_of(4000) is None


def test_gain_is_reported_never_applied(cap):
    c = C.read(cap[1])
    assert c.counts == pytest.approx(1 / .171)
    c = change(cap[1], lambda m: m["gain_calibration"].update(polarity="positive_is_lower"))
    assert c.counts == pytest.approx(-1 / .171) and (c.x == cap[0]).all()
    assert change(cap[1], lambda m: m.update(gain_calibration=C.NO_GAIN)).counts is None


@pytest.mark.parametrize("f, code", [
    (lambda m: m.update(sample_count=8001), "E_SIZE"), (lambda m: m.update(sample_count=7999), "E_SIZE"), (lambda m: m.update(channel_count=2), "E_SCHEMA"), (lambda m: m.update(sample_format="s16be"), "E_SCHEMA"), (lambda m: m.update(sample_domain="iq"), "E_SCHEMA"),
    (lambda m: m.pop("raw_sha256"), "E_SCHEMA"), (lambda m: m.update(raw_sha256="0" * 64), "E_SHA"), (lambda m: m.update(duration_seconds=2.), "E_DURATION"), (lambda m: m.update(dropped_samples=50), "E_GAP_SUM"), (lambda m: m["discontinuities"].reverse(), "E_GAP_ORDER"),
    (lambda m: m["discontinuities"][0].update(sample_index=0), "E_GAP_RANGE"), (lambda m: m["discontinuities"][1].update(sample_index=8000), "E_GAP_RANGE"), (lambda m: m.update(sample_rate_hz=True), "E_SCHEMA"), (lambda m: m.update(rate=1), "E_SCHEMA"), (lambda m: m.update(schema_version="lrd-capture-v2"), "E_SCHEMA")])
def test_faulty_metadata(cap, f, code):
    c = change(cap[1], f)
    assert not c.ok and code in c.codes


def test_corrupt_truncated_and_missing_files(cap, tmp_path):
    x, d = cap
    p, b = d / "capture.raw", x.astype("<i2").tobytes()
    p.write_bytes(b[:500] + bytes([b[500] ^ 1]) + b[501:])
    assert C.read(d).codes[0] == "E_SHA"
    p.write_bytes(b[:-1])
    assert {"E_SIZE", "E_SHA"} <= set(C.read(d).codes)
    p.write_bytes(b"")
    assert not C.read(d).ok
    p.unlink()
    assert C.read(d).codes == ["E_FILES"]
    p.write_bytes(b)
    for t in ("{", "[]", "3", "", "[" * 100000):
        (d / "capture.json").write_text(t)
        assert not C.read(d).ok
    assert C.read(tmp_path / "nowhere").codes == ["E_FILES"]


def test_big_endian_data_with_a_matching_hash_is_still_caught(tmp_path):
    r = np.random.default_rng(0)
    x = np.convolve(r.normal(0, 3000, 8000), np.ones(4) / 2, "same").astype(np.int16)
    assert C.read(C.write(tmp_path / "good", x)).ok
    c = C.read(C.write(tmp_path / "bad", x.byteswap()))
    assert "L_BYTES_SWAPPED" in c.codes and not c.ok


def test_other_oddities(tmp_path):
    x = np.arange(4000, dtype=np.int16)
    assert "L_CONSTANT" in C.read(C.write(tmp_path / "a", x * 0)).codes
    assert "L_RATE" in C.read(C.write(tmp_path / "b", x, sample_rate_hz=16000)).codes
    assert "W_OVERRUN_NO_GAP" in C.read(C.write(tmp_path / "c", x, overrun_count=2)).codes
    assert "W_HARDWARE_UNKNOWN" in C.read(C.write(tmp_path / "d", x, measurement_source="hardware")).codes
    c = C.read(C.write(tmp_path / "e", x, gaps=[(100, 5), (3000, 6)]), limit_s=.25)
    assert c.x.size == 2000 and len(c.gaps) == 1 and "L_SHORTENED" in c.codes
    for bad in (dict(channel_count=2), dict(nonsense=1), dict(gaps=[(0, 1)])):
        with pytest.raises(ValueError):
            C.write(tmp_path / "f", x, **bad)
    with pytest.raises(TypeError):
        C.write(tmp_path / "g", x.astype(float))


# ------------------------------------------------ against LRD-S1's own code, at the pinned commit
def test_s1_examples(s1):
    m, d = s1
    want = json.loads((d / "fixtures.json").read_text())["valid"]
    assert len(want) == 6
    for n, w in want.items():
        c = C.read(d / "examples" / n)
        meta, x = m.read(d / "examples" / n)
        assert c.ok, (n, c.issues)
        assert c.x.tolist() == x.tolist() and c.x[:8].tolist() == w["first_samples"] and hashlib.sha256((d / "examples" / n / "capture.raw").read_bytes()).hexdigest() == w["raw_sha256"]
        s = m.segments(meta)
        assert c.segments() == [q[:2] for q in s] and [c.time_of(q[0]) for q in s] == [q[2] for q in s]


def test_s1_broken_ones_give_the_same_codes(s1, tmp_path):
    m, d = s1
    m.main(["negatives", str(tmp_path)])
    want = json.loads((d / "fixtures.json").read_text())["negative"]
    assert len(want) >= 20
    for n, codes in want.items():
        c = C.read(tmp_path / n)
        assert not c.ok and {k for k in c.codes if k[0] == "E"} == set(codes), (n, c.issues)


def test_s1_agrees_on_random_changes(s1):
    m, _ = s1
    r, ex = np.random.default_rng(3), list(m.examples().values())
    odd = [None, True, False, 0, 1, -1, 2, 3.5, 1e300, float("inf"), float("nan"), "", "x", "unknown", "hardware", "0" * 64, [], {}, [1], "2026-01-01T00:00:00Z", 8000, "lrd-capture-v1"]
    n = 0
    for _ in range(3000):
        raw, meta = ex[r.integers(len(ex))]
        v = json.loads(json.dumps(meta))
        k = list(v)[r.integers(len(v))]
        w = r.integers(4)
        if w == 0:
            del v[k]
        elif w == 1:
            v[k] = odd[r.integers(len(odd))]
        elif w == 2 and isinstance(v[k], dict) and v[k]:
            v[k][list(v[k])[r.integers(len(v[k]))]] = odd[r.integers(len(odd))]
        elif v["discontinuities"]:
            g = v["discontinuities"][r.integers(len(v["discontinuities"]))]
            g[list(g)[r.integers(3)]] = odd[r.integers(len(odd))] if r.integers(2) else int(r.integers(9000))
        a = {c for c, _ in m.check_meta(v, raw)}
        b = {i.code for i in C.check(v, raw)}
        assert a == b, (k, v.get(k), a, b)
        n += bool(a)
    assert n > 1000


def test_s1_accepts_what_the_laboratory_writes(s1, demo):
    m, _ = s1
    for d in sorted(p.parent for p in demo.glob("*/capture.json")):
        f = m.validate(d)
        assert (f == []) == (d.name != "10-damaged"), (d.name, f)
