# SPDX-License-Identifier: MIT
"""The one-command offline demo: every scenario passes headless, and the run is labelled as simulation."""
import json

from m17link_gateway import demo


def test_demo_check_all_scenarios(capsys):
    rc = demo.check(as_json=True)
    out = json.loads(capsys.readouterr().out)
    failed = [r for r in out["results"] if not r["ok"]]
    assert rc == 0 and out["ok"], failed
    assert out["simulation"] is True
    assert len(out["results"]) == len(demo.SCENARIOS) == 11


def test_demo_config_is_offline(tmp_path):
    cfg = demo.demo_config(str(tmp_path), auto=False, port=8099)
    assert cfg.simulated
    assert cfg.telegram.mode == "mock"
    assert cfg.api.bind == "127.0.0.1"
