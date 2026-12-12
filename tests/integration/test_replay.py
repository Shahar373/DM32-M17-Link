# SPDX-License-Identifier: MIT
"""Replay adapter: SigMF IQ in several data types, decoded through M17Link Core (synthetic recordings only)."""
import io
import json
import pathlib
import subprocess
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "replay"))
import m17_replay  # noqa: E402

CLI = ROOT / "build" / "tools" / "cli" / "m17link"


def gen(tmp, rate, offset, text="replay test"):
    if not CLI.exists():
        pytest.skip("m17link CLI not built")
    out = tmp / "rec.sigmf-data"
    subprocess.run([str(CLI), "gen", "--mode", "packet", "--text", text, "--format", "cf32", "--rate", str(rate),
                    "--offset", str(offset), "--cnr", "25", "--out", str(out)], check=True, capture_output=True)
    return out


def decode(path, **kw):
    buf = io.StringIO()
    s = m17_replay.run(path, out=buf, **kw)
    lines = [json.loads(x) for x in buf.getvalue().splitlines()]
    return s, [x for x in lines if x.get("event") == "packet"]


def convert(src, dst, dtype):
    x = np.fromfile(src, dtype="<f4")
    x = x / (np.max(np.abs(x)) * 1.05)
    if dtype == "ci16_le":
        y = np.round(x * 32767).astype("<i2")
    elif dtype == "ci8":
        y = np.round(x * 127).astype("i1")
    else:
        y = np.clip(np.round(x * 127.5 + 127.5), 0, 255).astype("u1")
    y.tofile(dst)


def test_cf32_sigmf_with_tune(tmp_path):
    p = gen(tmp_path, 240000, 25000)
    s, pk = decode(p.with_suffix(".sigmf-meta"), tune_hz=25000)
    assert s["source"] == "SYNTHETIC"
    assert len(pk) == 1 and pk[0]["crc_ok"] and bytes.fromhex(pk[0]["data"])[1:-1] == b"replay test"


@pytest.mark.parametrize("dtype", ["ci16_le", "ci8", "cu8"])
def test_integer_iq_types(tmp_path, dtype):
    p = gen(tmp_path, 240000, -12000)
    raw = tmp_path / f"raw.{dtype}"
    convert(p, raw, dtype)
    s, pk = decode(raw, datatype=dtype, rate=240000, tune_hz=-12000)
    assert s["source"] == "RECORDING"          # no SigMF metadata: not claimed synthetic or live
    assert len(pk) == 1 and pk[0]["crc_ok"]


def test_freq_relative_to_capture_centre(tmp_path):
    p = gen(tmp_path, 240000, 30000)
    meta = json.loads(p.with_suffix(".sigmf-meta").read_text())
    meta["captures"][0]["core:frequency"] = 433_445_000.0
    p.with_suffix(".sigmf-meta").write_text(json.dumps(meta))
    s, pk = decode(p, freq_hz=433_475_000.0)
    assert s["tune_offset_hz"] == 30000 and len(pk) == 1


def test_high_rate_1920ksps(tmp_path):
    p = gen(tmp_path, 1_920_000, 200_000)
    s, pk = decode(p, tune_hz=200_000)
    assert len(pk) == 1 and pk[0]["crc_ok"]


def test_wrong_tune_finds_nothing(tmp_path):
    p = gen(tmp_path, 240000, 25000)
    s, pk = decode(p, tune_hz=-60000)
    assert pk == [] and s["counters"]["packets_ok"] == 0
