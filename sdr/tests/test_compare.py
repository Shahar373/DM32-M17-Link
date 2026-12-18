# SPDX-License-Identifier: MIT
"""Paired receiver comparison (m17link_sdr.compare): statistics and the regression gate."""
import csv
import math

import pytest

from m17link_sdr import compare

FIELDS = ["sweep", "param", "value", "receiver", "trial", "seed", "expected", "decoded_ok", "wrong_payload", "missed",
          "duplicates", "crc_fail", "lsf_fail", "sync_time_ms", "decode_latency_ms", "proc_s", "signal_s"]


def _write(tmp_path, name, outcomes, param="cnr_db"):
    """outcomes: {value: [(a_ok, b_ok), ...]}; wrong payload encoded as ok = 'w'."""
    d = tmp_path / name
    d.mkdir()
    with open(d / "trials.csv", "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        for val, trials in outcomes.items():
            for t, pair in enumerate(trials):
                for rx, ok in zip(("baseline", "modem"), pair):
                    w.writerow({"sweep": name, "param": param, "value": val, "receiver": rx, "trial": t, "seed": 100 + t,
                                "expected": 1, "decoded_ok": int(ok is True), "wrong_payload": int(ok == "w"),
                                "missed": int(ok is not True), "duplicates": 0, "crc_fail": int(ok is False),
                                "lsf_fail": 0})
    return d


def test_mcnemar_exact_values():
    assert compare.mcnemar_exact(0, 0) == 1.0
    assert compare.mcnemar_exact(5, 5) == 1.0
    # 0 vs 10 discordant: 2 * 0.5**10
    assert compare.mcnemar_exact(0, 10) == pytest.approx(2 * 0.5 ** 10)
    assert compare.mcnemar_exact(10, 0) == compare.mcnemar_exact(0, 10)
    # 2 vs 8: 2 * P(X<=2), X~Bin(10, .5)
    assert compare.mcnemar_exact(2, 8) == pytest.approx(2 * sum(math.comb(10, i) for i in range(3)) / 1024)


def test_wilson_and_crossing():
    lo, hi = compare.wilson(50, 100)
    assert lo < 0.5 < hi and hi - lo == pytest.approx(0.19, abs=0.01)
    assert compare.wilson(0, 0) == (0.0, 1.0)
    assert compare.crossing([(4, 0.0), (6, 0.4), (8, 0.8), (10, 1.0)], 0.5) == 6.5
    assert compare.crossing([(4, 0.0), (6, 0.4)], 0.9) is None


def test_pairing_and_verdicts(tmp_path):
    _write(tmp_path, "cnr", {"4": [(False, True)] * 20 + [(False, False)] * 10, "8": [(True, True)] * 30})
    _write(tmp_path, "same", {"1": [(True, False)] * 3 + [(False, True)] * 3 + [(True, True)] * 20}, param="x")
    res = compare.compare_dir(tmp_path, "baseline", "modem")
    c = res["sweeps"]["cnr"]
    assert c["pooled"]["n"] == 60 and c["pooled"]["b_only"] == 20 and c["pooled"]["a_only"] == 0
    assert c["verdict"] == "B_BETTER"
    assert c["threshold_cnr_db"]["b"]["0.5"] is None  # already above 0.5 at the lowest point is reported only if exact
    assert c["threshold_cnr_db"]["a"]["0.5"] == 6.0
    assert res["sweeps"]["same"]["verdict"] == "NO_SIGNIFICANT_DIFFERENCE"
    assert "threshold_cnr_db" not in res["sweeps"]["same"]
    pt = c["points"][0]
    assert pt["value"] == 4.0 and pt["a_modes"] == {"crc_fail_only": 30} and pt["b_modes"]["ok"] == 20


def test_gate_fails_when_b_worse(tmp_path, capsys):
    _write(tmp_path, "cnr", {"6": [(True, False)] * 15 + [(True, True)] * 10})
    assert compare.main([str(tmp_path), "--gate"]) == 1
    assert '"gate": "FAIL"' in capsys.readouterr().out


def test_gate_fails_on_wrong_payload(tmp_path):
    _write(tmp_path, "cnr", {"6": [(True, True)] * 10 + [(True, "w")]})
    res = compare.compare_dir(tmp_path, "baseline", "modem")
    assert res["sweeps"]["cnr"]["verdict"] == "FAIL_WRONG_PAYLOAD"
    assert compare.main([str(tmp_path), "--gate"]) == 1


def test_gate_passes_and_writes_outputs(tmp_path):
    (tmp_path / "in").mkdir()
    src = _write(tmp_path / "in", "cnr", {"6": [(False, True)] * 5 + [(True, True)] * 10})
    out = tmp_path / "out"
    assert compare.main([str(src.parent), "--gate", "--out", str(out)]) == 0
    assert (out / "compare.json").exists() and "SYNTHETIC" in (out / "COMPARE.md").read_text()


def test_no_pairs_is_an_error(tmp_path):
    assert compare.main([str(tmp_path)]) == 2


def test_committed_campaign_passes_gate():
    """The committed SYNTHETIC campaign: modem never significantly worse than baseline, no wrong payloads."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "results" / "sweeps"
    if not root.exists():
        pytest.skip("campaign results not present")
    res = compare.compare_dir(root, "baseline", "modem")
    assert res["sweeps"], "no paired sweeps found"
    assert not [n for n, s in res["sweeps"].items() if s["verdict"] in ("B_WORSE", "FAIL_WRONG_PAYLOAD")]
