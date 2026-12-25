# SPDX-License-Identifier: MIT
"""Optional features: the state Studio reports for the updater, maps and RF lab. Nothing is contacted or started."""
import subprocess

from m17link_studio.manager import features


def states(**kw):
    return {r["id"]: (r["state"], r["reason"]) for r in features.catalog(**kw)}


def test_without_a_gateway_or_updater_everything_is_unavailable(monkeypatch):
    monkeypatch.setattr(features, "updater_installed", lambda: False)
    assert {s for s, _ in states(demo=False, probe=None).values()} == {"unavailable"}
    assert states(demo=False, probe={"reachable": False})["mapping"] == ("unavailable", "needs_gateway")


def test_a_gateway_connects_only_what_it_reports(monkeypatch):
    monkeypatch.setattr(features, "updater_installed", lambda: False)
    s = states(demo=False, probe={"reachable": True, "modules": ["cps", "lab"]})
    assert s["mapping"][0] == s["rf_lab"][0] == "connected"
    assert s["firmware_update"] == ("unavailable", "updater_not_installed")
    s = states(demo=False, probe={"reachable": True, "modules": None})
    assert s["mapping"][0] == "connected" and s["rf_lab"] == ("unknown", "sign_in_at_gateway")


def test_the_real_updater_is_never_started_from_a_demonstration(monkeypatch):
    monkeypatch.setattr(features, "updater_installed", lambda: True)
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd: started.append(cmd))
    assert states(demo=True, probe=None)["recovery"] == ("installed", "demo_mode")
    assert not features.launch_updater(demo=True) and not started
    assert features.launch_updater(demo=False) and started[0][1:] == ["-m", "m17link_updater", "gui"]
