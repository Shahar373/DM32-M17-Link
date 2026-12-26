# SPDX-License-Identifier: MIT
"""Passive measurement providers for the RF lab (SYNTHETIC signals only; no SDR, no driver, no transmit)."""
import json

import numpy as np
import pytest

from m17link.telemetry import measure as M
from m17link_sdr import provider as P
from m17link_sdr import spectrum


def tone(f, rate=250_000.0, n=8192, amp=0.3, noise=0.003, seed=1):
    rng = np.random.default_rng(seed)
    t = np.arange(n) / rate
    return (amp * np.exp(2j * np.pi * f * t) + rng.normal(0, noise, n) + 1j * rng.normal(0, noise, n)).astype(
        np.complex64)


def test_channel_estimate_finds_level_and_offset():
    e = spectrum.channel_estimate(tone(50_700.0), 250_000.0, 50_000.0)
    assert e["offset_hz"] == pytest.approx(700, abs=80)
    assert e["level_dbfs"] == pytest.approx(20 * np.log10(0.3), abs=1.0) and e["above_floor_db"] > 30


def test_no_signal_gives_no_offset_and_short_blocks_give_nothing():
    quiet = tone(0, amp=0.0)
    assert spectrum.channel_estimate(quiet, 250_000.0, 50_000.0)["offset_hz"] is None
    assert spectrum.channel_estimate(quiet[:100], 250_000.0) is None
    assert spectrum.psd_dbfs(quiet[:10]) is None


@pytest.fixture(scope="module")
def synthetic():
    p = P.SyntheticProvider()
    p.start("t")
    records = list(p.samples())
    yield p, records
    p.stop()


def test_synthetic_records(synthetic):
    p, rs = synthetic
    assert rs and {r.category for r in rs} == {"SYNTHETIC"} and {r.observer for r in rs} == {"SDR"}
    for r in rs:
        assert r.get("rssi").kind == M.UNAVAILABLE and r.get("ber").kind == M.UNAVAILABLE
        assert M.from_dict(r.to_dict()) == r
    hot = [r for r in rs if (r.value("snr") or 0) > 20]
    assert hot and all(r.value("freq_offset") is not None for r in hot)
    assert any(r.value("freq_offset") is None for r in rs)                 # silence: nothing to estimate
    spec = p.spectrum()
    assert spec["unit"] == "dBFS" and len(spec["rows"]) == len(rs) and len(spec["rows"][0]["db"]) == 256


def test_replay_of_a_recording_stays_synthetic(tmp_path):
    p = P.SyntheticProvider()
    p.start("t")
    meta = p.record_iq(tmp_path / "cap", seconds=2.0)
    p.stop()
    assert meta["synthetic"] and meta["sample_rate"] == 250_000 and meta["bytes"] == 2 * 250_000 * 4
    assert meta["start_utc"].endswith("Z")
    with pytest.raises(FileExistsError):                                  # never overwrites
        q = P.SyntheticProvider()
        q.start("t")
        q.record_iq(tmp_path / "cap")
    r = P.ReplayProvider(str(tmp_path / "cap.sigmf-meta"), tune_offset_hz=50_000.0)
    r.start("t")
    rs = list(r.samples())
    r.stop()
    assert len(rs) == 2 and {x.category for x in rs} == {"SYNTHETIC"}


@pytest.mark.parametrize("make,status", [
    (lambda: P.ReplayProvider("/nonexistent/x.sigmf-data"), "NO_DEVICE"),
    (lambda: P.Rsp1bProvider(433_475_000.0, via="soapy"), None),
])
def test_absent_sdr_is_reported_not_fatal(make, status):
    p = make()
    with pytest.raises(P.ProviderUnavailable) as e:
        p.start("t")
    if status:
        assert e.value.status == status
    p.stop()


def test_listing_opens_nothing_and_no_provider_can_transmit():
    ids = [p["id"] for p in P.available_providers()]
    assert ids == ["synthetic", "replay", "rsp1b"]
    for cls in (P.MeasurementProvider, P.SyntheticProvider, P.ReplayProvider, P.Rsp1bProvider):
        assert not [n for n in dir(cls) if "tx" in n.lower() or "transmit" in n.lower() or n == "send"]
    with pytest.raises(P.ProviderUnavailable):
        next(P.SyntheticProvider().samples())


def test_correlation_with_radio_records():
    def rec(eid, utc, observer, snr):
        ms = () if snr is None else (M.metric("snr", snr, source="t", kind=M.ESTIMATED),)
        return M.Record(event_id=eid, experiment_id="x", type="sample", utc=utc, observer=observer, source="t",
                        metrics=ms)
    radio = [rec(f"r{i}", 1000.0 + 10 * i, "B", None) for i in range(5)]
    sdr = [rec(f"s{i}", 1000.4 + 10 * i, "SDR", 30.0) for i in range(5)] + [rec("quiet", 1005.0, "SDR", 1.0)]
    c = P.correlate(sdr, radio)
    assert len(c["pairs"]) == 5 and c["offset_estimated"] and c["offset_s"] == pytest.approx(0.4)
    assert c["unmatched_sdr"] == 0
    assert P.correlate([], radio)["pairs"] == []
    assert P.correlate(sdr, radio, offset_s=100.0)["pairs"] == []


def test_cli_writes_importable_jsonl(tmp_path, capsys):
    out = tmp_path / "s.jsonl"
    assert P.main(["--out", str(out), "--max-samples", "2"]) == 0
    assert [M.from_dict(json.loads(line)).observer for line in out.read_text().splitlines()] == ["SDR", "SDR"]
    assert P.main(["--provider", "replay", "--file", "/nonexistent", "--out", str(out)]) == 3
