# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 12.4 offline campaign (docs/phase12/REGRESSION_CAMPAIGN.md), short forms for CI. The full 100-message run and
the 60-minute noise endurance are run by `python -m m17link_sdr campaign --offline` (TEST_CAMPAIGN.bat). SYNTHETIC."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sdr"), str(ROOT / "host" / "sdk" / "python")]
from m17link_sdr import cli, offline_campaign as oc  # noqa: E402


def test_clean_set_composition_and_limits():
    items = oc.clean_set(100)
    texts = [it["text"] for it in items]
    assert len(texts) == 100 and len(set(texts)) == 100
    assert texts[:25] == oc.EN and texts[25:50] == oc.HE and texts[50:70] == oc.MIXED
    assert texts[70:80] == oc.NUMERIC and texts[80:90] == oc.PUNCT and texts[90:] == oc.boundary_set()
    assert max(len(t.encode("utf-8")) for t in texts) == 80
    assert all(it["src"].startswith(("N0", "N1", "N2")) for it in items)       # fixture callsigns only


def test_clean_campaign_is_exact(tmp_path, capsys):
    rc = cli.main(["campaign", "--offline", "--count", "100", "--output", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0 and "RESULT: PASS" in out, out
    assert (tmp_path / "campaign.json").exists()


def test_short_endurance_has_no_message():
    r = oc.endurance(minutes=0.5, seed=3)
    assert r["accepted"] and r["messages"] == 0


def test_impairment_never_invents():
    r = oc.impairment("bursts", count=6, seed=2)
    assert all(row["unexpected"] == 0 and row["duplicates"] == 0 for row in r["levels"])


def test_old_campaign_mode_still_needs_sessions(capsys):
    assert cli.main(["campaign"]) == 2


def test_mock_chat_pass_reaches_the_offline_chat_byte_exact():
    """Phase 12.4: the clean set through ReceiverRun and the Telegram bridge into MockBotApi (never real Telegram)."""
    r = oc.mock_chat(12)
    c = r["result"]
    assert r["accepted"], c
    assert c["in_chat"] == 12 and c["byte_exact_in_order"] and not c["duplicates"] and not c["unexpected"]
