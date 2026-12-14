# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 12.4 Telegram formats (docs/phase12/TELEGRAM_FORMATS.md): DETAILED stays the default and keeps its text;
COMPACT is opt-in. Every test here is offline: MockBotApi or no API at all, never the real Telegram."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sdr"), str(ROOT / "host" / "sdk" / "python")]
from m17link_sdr import bridge, cli, config as CFG, telegram  # noqa: E402

M = cli.preview_messages()


def test_default_is_detailed_and_unchanged():
    assert CFG.Config().telegram.format == "detailed"
    d = bridge.format_notification(M[0], "Home station", "sdrconnect", "RSP1A")
    assert d == bridge.format_notification(M[0], "Home station", "sdrconnect", "RSP1A", "detailed")
    for field in ("From: N0CALL-1", "To: @ALL", "Frequency: 433.475000 MHz", "uncalibrated", "CRC: Valid", "CAN: 0"):
        assert field in d


def test_compact():
    c = bridge.format_notification(M[0], "Home station", "sdrconnect", "RSP1A", "compact")
    lines = c.split("\n")
    assert lines[0] == "🧪 SYNTHETIC N0CALL-1 → @ALL" and lines[-1] == "QSL, all good here"
    assert "433.4750 MHz" in lines[1] and "uncal." in lines[1] and len(lines) == 3
    he = bridge.format_notification(M[1], "", "", "", "compact")
    assert he.endswith("הכול תקין, נתראה מחר") and "MHz" not in he and "dBFS" not in he   # unknown: left out


def test_old_config_without_format_loads_as_detailed(tmp_path):
    p = tmp_path / "old.toml"
    p.write_text("[telegram]\nenabled = false\nchat_id = 0\nqueue_max = 200\n", encoding="utf-8")
    assert CFG.load(p).telegram.format == "detailed"
    c = CFG.Config()
    c.telegram.format = "fancy"
    assert any("format" in e for e in CFG.validate(c))


def test_bridge_uses_the_configured_format():
    c = CFG.Config()
    c.filters.allowed_sources = ["N0CALL-1"]
    c.telegram.enabled, c.telegram.chat_id, c.telegram.token_file, c.telegram.format = True, 12345, "x", "compact"
    api = telegram.MockBotApi()
    b = bridge.Bridge(c, api, start=False)
    assert b.offer(M[0])                  # SYNTHETIC: allowed only because the API is the offline mock
    b.send_one(b.q[0])
    assert api.sent and api.sent[0]["text"].startswith("🧪 SYNTHETIC N0CALL-1 → @ALL")


def test_preview_sends_nothing_and_reads_no_token(capsys, monkeypatch):
    monkeypatch.setattr(CFG, "read_token", lambda *a, **k: (_ for _ in ()).throw(AssertionError("token read")))
    monkeypatch.setattr(telegram.BotApi, "_call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("API call")))
    assert cli.main(["telegram-preview"]) == 0
    out = capsys.readouterr().out
    assert "COMPACT" in out and "DETAILED" in out and "nothing was sent" in out
