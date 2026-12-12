# SPDX-License-Identifier: MIT
"""SDR recording analyzer (tools/analyzer/m17analyze.py) on SYNTHETIC captures: every mode, exports, and damaged,
truncated, mis-tuned, wrong-rate and noise-only recordings."""
import csv
import json
import math
import pathlib
import shutil
import struct
import subprocess
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "analyzer"))
import m17analyze as A  # noqa: E402

CLI = ROOT / "build" / "tools" / "cli" / "m17link"
RATE = 240000


@pytest.fixture(scope="module")
def wav(tmp_path_factory):
    p = tmp_path_factory.mktemp("w") / "tone.wav"
    pcm = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 8000))) for i in range(8000))
    p.write_bytes(A.wav_bytes(pcm))
    return p


def gen(tmp, name, *args, rate=RATE):
    if not CLI.exists():
        pytest.skip("m17link CLI not built")
    out = tmp / f"{name}.cf32"
    subprocess.run([str(CLI), "gen", "--format", "cf32", "--rate", str(rate), "--out", str(out), *map(str, args)],
                   check=True, capture_output=True)
    return out


def test_every_mode_one_record(tmp_path, wav):
    caps = {"packet": gen(tmp_path, "p", "--mode", "packet", "--text", "shalom", "--dst", "AB1CD"),
            "data stream": gen(tmp_path, "s", "--mode", "stream", "--frames", "12"),
            "voice 3200": gen(tmp_path, "v", "--mode", "voice", "--voice-wav", wav),
            "voice+data 1600": gen(tmp_path, "vd", "--mode", "voice-data", "--codec", "1600", "--voice-wav", wav)}
    for mode, path in caps.items():
        r = A.analyze(path)
        assert not r.get("error") and len(r["transmissions"]) == 1, mode
        t = r["transmissions"][0]
        assert t["mode"] == mode and t["src"] == "N0CALL" and t["eos"] and t["source"] == "SYNTHETIC"
        assert t["lich_fail"] == 0 and t["untrusted"] == 0 and t["encryption"] == 0
    r = A.analyze(caps["packet"])
    assert r["transmissions"][0]["text"] == "shalom" and r["transmissions"][0]["dst"] == "AB1CD"
    t = A.analyze(caps["voice 3200"])["transmissions"][0]
    assert t["voice_frames"] == 2 * t["frames"] or t["voice_frames"] == t["frames"]
    assert abs(t["duration_s"] - t["frames"] * 0.04) < 0.1


def test_exports_match_the_cli_decoder(tmp_path, wav):
    p = gen(tmp_path, "vd", "--mode", "voice-data", "--codec", "1600", "--voice-wav", wav)
    r = A.analyze(p)
    out = tmp_path / "out"
    A.export(r, tmp_path / "e.jsonl", tmp_path / "t.csv", out)
    lines = [json.loads(x) for x in (tmp_path / "e.jsonl").read_text().splitlines()]
    assert any(x.get("transmission") for x in lines) and lines[-1]["summary"]
    rows = list(csv.DictReader(open(tmp_path / "t.csv")))
    assert rows[0]["mode"] == "voice+data 1600" and rows[0]["eos"] == "True"
    data = next(out.glob("*_data.bin")).read_bytes()
    c2 = next(out.glob("*_codec2_1600.c2")).read_bytes()
    # The CLI's own decoder writes the stream payloads: voice+data frames are 8 B voice + 8 B data
    cli_bin = tmp_path / "cli.bin"
    subprocess.run([str(CLI), "decode", "--in", str(p), "--rate", str(RATE), "--json", "none", "--payload-out",
                    str(cli_bin)], check=True, capture_output=True)
    assert data == cli_bin.read_bytes()                   # the CLI writes the data half of voice+data frames
    nframes = r["transmissions"][0]["frames"]
    assert len(c2) == 8 * nframes and len(data) == 8 * nframes
    if A.Voice().ok:
        w = next(out.glob("*.wav")).read_bytes()
        assert len(w) - 44 == 2 * 320 * nframes              # 40 ms of 8 kHz audio per frame


def test_frequency_offset_needs_the_right_tune(tmp_path):
    p = gen(tmp_path, "o", "--mode", "packet", "--text", "offset", "--offset", "25000", "--cnr", "30")
    r = A.analyze(p)
    assert r["transmissions"] == [] and any("no M17 sync" in w for w in r["warnings"])
    r = A.analyze(p, tune=25000)
    assert r["transmissions"][0]["text"] == "offset"


def test_wrong_sample_rate_is_detected_and_suggested(tmp_path):
    p = gen(tmp_path, "r", "--mode", "packet", "--text", "rate", rate=288000)
    meta = json.loads(p.with_suffix(".sigmf-meta").read_text())
    meta["global"]["core:sample_rate"] = 240000.0          # the recorder wrote the wrong rate
    p.with_suffix(".sigmf-meta").write_text(json.dumps(meta))
    r = A.analyze(p)
    assert r["transmissions"] == []
    r = A.analyze(p, rate_scan=True)
    assert r.get("rate_suggestion") == 288000 and any("sample rate looks wrong" in w for w in r["warnings"])
    assert A.analyze(p, rate=288000)["transmissions"][0]["text"] == "rate"


def test_truncated_capture(tmp_path, wav):
    p = gen(tmp_path, "t", "--mode", "voice", "--voice-wav", wav)
    raw = p.read_bytes()
    p.write_bytes(raw[: len(raw) // 2 + 3])               # mid-transmission and mid-sample
    r = A.analyze(p)
    assert len(r["transmissions"]) == 1
    t = r["transmissions"][0]
    assert not t["eos"] and 0 < t["frames"] < 50
    assert any("truncated" in w for w in r["warnings"])


def test_damaged_middle_and_burst_noise(tmp_path, wav):
    p = gen(tmp_path, "d", "--mode", "voice", "--voice-wav", wav)
    x = np.fromfile(p, dtype="<f4").copy()
    n = len(x) // 2
    x[n:n + 2 * 24000] = np.random.default_rng(1).normal(0, 1.0, 2 * 24000)   # 100 ms of junk inside the call
    x.astype("<f4").tofile(p)
    r = A.analyze(p)
    assert r["transmissions"], "the call is still reported"
    t = r["transmissions"][0]
    assert t["frames"] < 50                               # frames lost in the burst ...
    assert t["fn_gaps"] >= 1 or len(r["transmissions"]) > 1 or t["lich_fail"] or not t["eos"]
    for tx in r["transmissions"]:                         # ... and nothing untrusted was taken as voice
        assert tx["voice_frames"] <= tx["frames"] - tx["untrusted"] or tx["data_type"] != 2


def test_empty_garbage_and_noise_only(tmp_path):
    e = tmp_path / "empty.cf32"
    e.write_bytes(b"")
    r = A.analyze(e, rate=RATE)
    assert r["transmissions"] == [] and not r.get("error")
    g = tmp_path / "noise.cf32"
    np.random.default_rng(3).normal(0, 0.3, 2 * RATE).astype("<f4").tofile(g)
    r = A.analyze(g, rate=RATE)
    assert r["transmissions"] == [] and r["summary"]["counters"]["packets_ok"] == 0
    missing = A.analyze(tmp_path / "nope.cf32", rate=RATE)
    assert missing["error"]
    norate = tmp_path / "norate.ci8"
    norate.write_bytes(bytes(100))
    assert "sample rate" in A.analyze(norate, datatype="ci8")["error"]


def test_cli_entry_point(tmp_path):
    p = gen(tmp_path, "c", "--mode", "packet", "--text", "cli")
    out = subprocess.run([sys.executable, str(ROOT / "tools/analyzer/m17analyze.py"), str(p), "--csv",
                          str(tmp_path / "x.csv")], capture_output=True, text=True, check=True)
    assert "SYNTHETIC" in out.stdout and '"cli"' in out.stdout
    assert (tmp_path / "x.csv").exists()
