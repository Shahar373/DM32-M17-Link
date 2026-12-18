# SPDX-License-Identifier: MIT
"""SYNTHETIC tests of the receive-only floor-validation tool and of the fixes it exposed (AFC hang on noise outliers,
no evidence from an unreliable floor). No radio, no network."""
import csv
import json

import numpy as np
import pytest

pytest.importorskip("m17link.core")

from m17link_sdr import activity, floor_validate as FV, rxfilter  # noqa: E402


def test_tool_exports_csv_and_json_and_modes_behave(tmp_path):
    rc = FV.main(["--source", "synthetic", "--synthetic-seconds", "22", "--modes",
                  "wide_agc,passband_agc,passband_manual,local_manual", "--out", str(tmp_path)])
    assert rc == 0
    d = json.loads((tmp_path / "floor_validate.json").read_text())
    by = {r["summary"]["mode"]: r["summary"] for r in d["results"]}
    assert d["meta"]["receive_only"] is True and d["meta"]["label"] == "SYNTHETIC"
    assert by["wide_agc"]["idle_pct"] < 1.0                                   # the field failure
    for m in ("passband_agc", "passband_manual", "local_manual"):
        assert by[m]["idle_pct"] > 80.0 and by[m]["valid_messages"] >= 3
        assert all(x is not None and x < 1.0 for x in by[m]["return_to_idle_after_message_s"])
    assert by["passband_agc"]["floor_resets"] >= 1 and by["passband_manual"]["floor_resets"] == 0
    assert by["passband_agc"]["gain_changes"] >= 1 and by["passband_manual"]["gain_changes"] == 0
    for name, cols in (("floor_validate_summary.csv", {"mode", "busy_pct", "idle_pct", "floor_reliable_pct", "ref_bins",
                                                       "gain_changes", "floor_resets", "valid_messages", "cpu_s", "peak_rss_mb"}),
                       ("floor_validate_transitions.csv", {"mode", "t_s", "state"}),
                       ("floor_validate_series.csv", {"mode", "t_s", "state", "afc_state", "noise_floor_dbfs"})):
        with open(tmp_path / name, newline="", encoding="utf-8") as f:
            assert cols <= set(next(csv.reader(f)))


def test_unknown_mode_is_rejected(tmp_path):
    with pytest.raises(SystemExit):
        FV.main(["--modes", "nope", "--out", str(tmp_path)])


def test_static_noise_after_a_burst_does_not_keep_the_afc_holding():
    """The tool exposed it: one noise outlier above the 1.5 dB release level restarted the hang, so noise alone kept the
    AFC 'holding' (floor frozen, channel busy) for seconds after a burst."""
    src = FV.SynthSource(agc=False, seconds=20)
    r = FV.run_mode("passband_manual", src)["summary"]
    assert r["idle_pct"] > 85 and r["afc_state_share"].get("holding", 0) < 0.06


def test_no_energy_evidence_from_an_unreliable_floor():
    det = activity.ActivityDetector(1e6, clock=lambda: 0.0)
    for i in range(1, 40):
        det.segment(i * 2048, True, {"floor_reliable": False, "segments": 20})
    assert det.state == activity.UNKNOWN
    for i in range(40, 100):
        det.segment(i * 2048, False, {"floor_reliable": True, "segments": 60})
    assert det.state == activity.IDLE          # the earlier 'energy' left nothing behind


@pytest.mark.parametrize("rate", [1_000_000.0, 1_200_000.0])
def test_idle_noise_is_idle_quickly_at_both_common_rates(rate):
    from m17link_sdr import rate_study as R
    from m17link_sdr.modem_rx import ModemReceiver
    z = rxfilter.filtered_noise(int(3 * rate), rate, R.BW, lo_offset_hz=R.OFFSET, sigma=R.SIGMA, seed=2)
    rx = ModemReceiver(rate, R.OFFSET, label="SYNTHETIC")
    det = activity.ActivityDetector(rate, clock=lambda: 0.0).attach(rx)
    first = []
    rx.segment_listeners.append(lambda e, en, m: first.append(e / rate) if det.state == activity.IDLE and not first else None)
    for i in range(0, len(z), 32768):
        rx.feed(z[i:i + 32768])
    assert first and first[0] < 0.1 and det.state == activity.IDLE
