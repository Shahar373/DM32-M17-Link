# SPDX-License-Identifier: MIT
"""The live runner's receiver choice: baseline stays the default, and the opt-in modem receiver falls back to the
original Decoder (logged, visible in status()) if it cannot be built or fails while running. SYNTHETIC source."""
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from m17link_sdr import config as C  # noqa: E402
from m17link_sdr import modem_rx  # noqa: E402
from m17link_sdr.runner import ReceiverRun, make_source  # noqa: E402

TEXT = "שלום מהטלגרם"


def _run(tmp_path, receiver=None):
    cfg = C.Config()
    cfg.receiver.source = "synthetic"
    cfg.filters.allowed_sources = ["SIM1"]
    cfg.logs.dir = str(tmp_path / "logs")
    cfg.location.jsonl = str(tmp_path / "loc.jsonl")
    src = make_source(cfg, items=[{"kind": "sms", "text": "first", "src": "SIM1"},
                                  {"kind": "sms", "text": TEXT, "src": "SIM1"}], realtime=False)
    run_ = ReceiverRun(cfg, src, None) if receiver is None else ReceiverRun(cfg, src, None, receiver=receiver)
    run_.open()
    summary = run_.run(seconds=20)
    ev = [json.loads(x) for x in (pathlib.Path(summary["log_dir"]) / "events.jsonl").read_text().splitlines()]
    return run_, ev


def _texts(ev):
    return [e["text"] for e in ev if e["event"] == "MESSAGE_DECODED"]


def test_default_is_the_original_decoder(tmp_path):
    run_, ev = _run(tmp_path)
    assert type(run_.decoder).__name__ == "Decoder"
    st = run_.status()["receiver"]
    assert st == {"requested": "baseline", "active": "baseline", "fallbacks": 0, "last_fallback": None}
    assert _texts(ev) == ["first", TEXT]


def test_modem_that_cannot_be_built_falls_back(tmp_path, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("simulated construction failure")
    monkeypatch.setattr(modem_rx, "ModemReceiver", broken)
    run_, ev = _run(tmp_path, "modem")
    assert type(run_.decoder).__name__ == "Decoder"
    st = run_.status()["receiver"]
    assert st["requested"] == "modem" and st["active"] == "baseline" and st["fallbacks"] == 1
    assert "simulated construction failure" in st["last_fallback"]
    assert [e for e in ev if e["event"] == "RECEIVER_FALLBACK"]
    assert _texts(ev) == ["first", TEXT]


def test_modem_that_fails_while_running_falls_back(tmp_path, monkeypatch):
    real = modem_rx.ModemReceiver.feed
    calls = {"n": 0}

    def flaky(self, z, block_wall=None):
        calls["n"] += 1
        if calls["n"] == 3:
            raise FloatingPointError("simulated failure inside the modem front end")
        return real(self, z, block_wall)
    monkeypatch.setattr(modem_rx.ModemReceiver, "feed", flaky)
    run_, ev = _run(tmp_path, "modem")
    st = run_.status()["receiver"]
    assert st["active"] == "baseline" and st["fallbacks"] == 1
    assert type(run_.decoder).__name__ == "Decoder"
    # the block that failed is decoded by the original decoder: nothing after the failure is lost
    assert TEXT in _texts(ev)


def test_modem_receiver_when_it_works(tmp_path):
    run_, ev = _run(tmp_path, "modem")
    assert type(run_.decoder).__name__ == "ModemReceiver"
    assert run_.status()["receiver"] == {"requested": "modem", "active": "modem", "fallbacks": 0,
                                         "last_fallback": None}
    assert _texts(ev) == ["first", TEXT]


def test_unknown_receiver_is_refused(tmp_path):
    cfg = C.Config()
    cfg.receiver.source = "synthetic"
    src = make_source(cfg, items=[], realtime=False)
    with pytest.raises(ValueError):
        ReceiverRun(cfg, src, None, receiver="other")
