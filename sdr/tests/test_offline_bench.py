# SPDX-License-Identifier: MIT
"""FILE_REPLAY/SYNTHETIC test of the offline benchmark package (sdr/pi/offline_bench.py): identical IQ for every
receiver, no radio, no network."""
import importlib.util
import json
import pathlib

import pytest

pytest.importorskip("m17link.core")

SPEC = importlib.util.spec_from_file_location("offline_bench", pathlib.Path(__file__).resolve().parents[1] / "pi" / "offline_bench.py")
ob = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ob)


def test_offline_bench_runs_baseline_and_modem_on_identical_iq(tmp_path):
    rc = ob.main(["--make-synthetic", str(tmp_path / "iq"), "--rate", "250000", "--receivers", "baseline,modem,coherent",
                  "--out", str(tmp_path / "out")])
    assert rc == 0
    rep = json.loads((tmp_path / "out" / "offline_bench.json").read_text())
    assert rep["platform"]["label"] in ("FILE_REPLAY_HOST", "FILE_REPLAY_PI")
    assert set(rep["receivers_run"]) >= {"baseline", "modem"}
    by_file = {}
    for r in rep["rows"]:
        by_file.setdefault(r["file"], {})[r["receiver"]] = r
    for f, rs in by_file.items():
        assert rs["baseline"]["signal_s"] == rs["modem"]["signal_s"]          # same samples
        assert rs["modem"]["decoded_ok"] == rs["modem"]["expected"] == 3
    if "coherent" not in rep["receivers_run"]:
        assert "coherent" in rep["receivers_skipped"]                          # research code optional, never required
    assert (tmp_path / "out" / "offline_bench.md").read_text().startswith("# Offline receiver benchmark")


def test_no_input_is_an_error(tmp_path):
    assert ob.main(["--out", str(tmp_path)]) == 2
