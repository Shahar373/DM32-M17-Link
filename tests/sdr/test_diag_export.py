# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 12.4 diagnostics ZIP: nothing private leaves the computer unless asked for. All values are SYNTHETIC."""
import json
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sdr"), str(ROOT / "host" / "sdk" / "python")]

from m17link_sdr import config as C  # noqa: E402
from m17link_sdr import diagexport  # noqa: E402

TOKEN = "123456789:AAFakeTokenForTestsOnly_abcdefghijklmnop"
CHAT = 987654321
TEXT = "SYNTHETIC private words 7731"


def _setup(tmp_path):
    tok = tmp_path / "secret" / "telegram.token"
    tok.parent.mkdir()
    tok.write_text(TOKEN)
    cfg = C.from_dict({"telegram": {"enabled": True, "chat_id": CHAT, "token_file": str(tok)},
                       "filters": {"allowed_sources": ["N0CALL"]}}, str(tmp_path / "m17sdr.toml"))
    root = tmp_path / "sessions"
    for i in range(7):
        d = root / f"2026120{i}-120000"
        d.mkdir(parents=True)
        (d / "summary.json").write_text(json.dumps({"validated": {"packets": 1}, "chat_id": CHAT}))
        ev = [{"ev": "message", "src": "N0CALL-1", "text": TEXT, "payload_hex": TEXT.encode().hex()},
              {"ev": "log", "line": f"bot said {TOKEN}"}]
        (d / "events.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\nnot json " + TOKEN + "\n")
        (d / "messages.csv").write_text("src,text\nN0CALL-1," + TEXT + "\n", encoding="utf-8-sig")
        (d / "rec.sigmf-data").write_bytes(b"\x00\x01" * 16)
        (d / "rec.sigmf-meta").write_text("{}")
    return cfg, root


def test_default_export_has_no_secret_no_text_no_iq(tmp_path):
    cfg, root = _setup(tmp_path)
    r = diagexport.export(tmp_path / "out", cfg, root, check_report={"note": TOKEN})
    z = zipfile.ZipFile(r["zip"])
    names = z.namelist()
    assert diagexport.secrets_in_zip(r["zip"], [TOKEN, str(CHAT), TEXT, TEXT.encode().hex()]) == []
    assert not any("sigmf" in n or n.endswith("messages.csv") for n in names)
    assert len({n.split("/")[1] for n in names if n.startswith("sessions/")}) == 5        # --last 5
    man = json.loads(z.read("MANIFEST.json"))
    assert any("token" in x for x in man["left_out"]) and any("IQ" in x for x in man["left_out"])
    shape = json.loads(z.read("config_shape.json"))
    assert shape["telegram"]["chat_id"] == "(set)" and shape["filters"]["allowed_sources"] == "(1 entries)"


def test_opt_in_messages_and_iq_still_no_token(tmp_path):
    cfg, root = _setup(tmp_path)
    r = diagexport.export(tmp_path / "x.zip", cfg, root, last=1, include_messages=True, include_iq=True)
    names = zipfile.ZipFile(r["zip"]).namelist()
    assert any(n.endswith("rec.sigmf-data") for n in names) and any(n.endswith("messages.csv") for n in names)
    assert diagexport.secrets_in_zip(r["zip"], [TEXT]) == [TEXT]
    assert diagexport.secrets_in_zip(r["zip"], [TOKEN, str(CHAT)]) == []


def test_export_without_config_or_sessions(tmp_path):
    r = diagexport.export(tmp_path / "o", None, tmp_path / "missing")
    assert sorted(zipfile.ZipFile(r["zip"]).namelist()) == ["MANIFEST.json", "system.json"]


def test_home_folder_scrubbed():
    s = diagexport.scrub_text(str(pathlib.Path.home() / "logs"))
    assert s.startswith("~")
