# SPDX-License-Identifier: MIT
"""LRD-CAPTURE-V1: the committed examples and fixtures, the validator against the JSON schema, and round trips. HOST, synthetic numbers."""
import json
import random
import sys
from pathlib import Path

import pytest

V1 = Path(__file__).resolve().parents[1] / "capture-v1"
sys.path.insert(0, str(V1))
import lrdcap as c  # noqa: E402

FIX = json.loads((V1 / "fixtures.json").read_text())


@pytest.mark.parametrize("name", sorted(FIX["valid"]))
def test_committed_examples(name, tmp_path):
    raw, meta = c.examples()[name]
    assert c.validate(V1 / "examples" / name) == []
    c.write(tmp_path / name, raw, meta)
    for f in ("capture.raw", "capture.json"):
        assert (tmp_path / name / f).read_bytes() == (V1 / "examples" / name / f).read_bytes()
    assert (meta["sample_count"], len(raw), meta["raw_sha256"]) == tuple(FIX["valid"][name][k] for k in ("sample_count", "raw_bytes", "raw_sha256"))


def test_fixture_table_is_current():
    assert c.fixtures() == FIX
    assert {p.name for p in (V1 / "examples").iterdir()} == set(FIX["valid"])


@pytest.mark.parametrize("name", sorted(FIX["negative"]))
def test_negatives_give_their_codes(name, tmp_path):
    assert c.main(["negatives", str(tmp_path)]) == 0
    assert sorted({k for k, _ in c.validate(tmp_path / name)}) == sorted(FIX["negative"][name])
    with pytest.raises(ValueError):
        c.read(tmp_path / name)
    assert c.main(["validate", str(tmp_path / name)]) == 1


def test_schema_and_validator_agree():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((V1 / "capture.schema.json").read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    v = jsonschema.Draft202012Validator(schema)
    for _, meta in c.examples().values():
        assert v.is_valid(meta)
    for name, (_, meta, codes) in c.negatives().items():
        if not isinstance(meta, str):
            assert v.is_valid(meta) == ("E_SCHEMA" not in codes), name
    # every field in turn: absent, and of a wrong kind
    raw, good = c.examples()["gaps-known"]
    for k in good:
        for bad in ("absent", True, [], "", -1, None, {}, 1.5):
            m = json.loads(json.dumps(good))
            m.pop(k)
            if bad != "absent":
                m[k] = bad
            assert v.is_valid(m) == all(code != "E_SCHEMA" for code, _ in c.check_meta(m, raw)), (k, bad)


def test_round_trip_random_and_extreme(tmp_path):
    r = random.Random(7)
    for i in range(20):
        x = [r.choice((-32768, 32767, r.randint(-32768, 32767))) for _ in range(r.randint(1, 5000))]
        raw = c.to_bytes(x)
        c.write(tmp_path / str(i), raw, c.make_meta(raw, capture_id=str(i), device_type="t", measurement_source="host_test"))
        meta, y = c.read(tmp_path / str(i))
        assert list(y) == x and meta["sample_count"] == len(x)
    assert c.to_bytes([-32768, 32767, -1, 1]) == b"\x00\x80\xff\x7f\xff\xff\x01\x00"
    with pytest.raises(OverflowError):
        c.to_bytes([32768])


def test_segments_and_time():
    whole = list(range(1000))
    kept, gaps = c.punch(whole, [(100, 10, "overrun"), (500, 1, "transport")])
    raw = c.to_bytes(kept)
    meta = c.make_meta(raw, capture_id="x", device_type="t", measurement_source="host_test", discontinuities=gaps, overrun_count=1)
    assert c.check_meta(meta, raw) == [] and meta["dropped_samples"] == 11
    for a, b, t in c.segments(meta):
        assert kept[a:b] == whole[t:t + b - a]
    gaps[0]["missing_samples"] = None
    meta = c.make_meta(raw, capture_id="x", device_type="t", measurement_source="host_test", discontinuities=gaps)
    assert meta["dropped_samples"] is None and [s[2] for s in c.segments(meta)] == [0, None, None]


def test_hardware_without_identity_is_a_warning():
    raw = c.to_bytes([0])
    m = c.make_meta(raw, capture_id="x", device_type="DM-32UV", measurement_source="hardware", overrun_count=2)
    assert {k for k, _ in c.check_meta(m, raw)} == {"W_HARDWARE_UNKNOWN", "W_OVERRUN_NO_GAP"}
