# SPDX-License-Identifier: MIT
"""tools/diagnostics/fw_identify.py against a fake debug client (SIMULATION): it sends only the read-only allowlist,
matches the radio's image hash against known_images.json, and reports an unknown hash as UNKNOWN, never a guess."""
import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("fw_identify", ROOT / "tools/diagnostics/fw_identify.py")
fi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fi)

C1A = "c03fd29a6761bf9e351bdc2fa01f7558cf1f3a1d9a439b5e80ea0d99294f976e"

FAKE = r'''
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(args) + "\n")
cmd = args[2:]
if cmd == ["support"]:
    print("source=custom")
    print("image.addr=0x0300C000")
    print("image.size=664244")
    print("image.sha256=%s" % os.environ["FAKE_SHA"])
elif cmd == ["version"]:
    print("git=56417e3e-dirty")
    print("board=dm32")
else:
    print("m17link.session=0")
'''


def fake(tmp_path, monkeypatch, sha):
    d = tmp_path / "rf"
    d.mkdir(exist_ok=True)
    c = d / "rfoundry_debug.py"
    c.write_text(FAKE)
    log = tmp_path / "requests.log"
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_SHA", sha)
    return c, log


def test_known_images_are_well_formed_and_unique():
    known = fi.load_known()
    doc = json.loads(fi.KNOWN.read_text())
    assert len(known) == len(doc["images"]) >= 15
    shas = [e["sha256"] for e in known]
    assert len(shas) == len(set(shas))
    assert {e["profile"] for e in known if e["commit"] == "fef59f1"} >= {"m17link-c1a", "m17link-c1a-ramfft"}


def test_identifies_the_fef59f1_diagnostic_image(tmp_path, monkeypatch):
    c, log = fake(tmp_path, monkeypatch, C1A)
    out = tmp_path / "out"
    assert fi.main(["identify", "--port", "COM4", "--client", str(c), "--out", str(out)]) == 0
    sent = [json.loads(line)[2:] for line in log.read_text().splitlines()]
    assert sent == [["version"], ["support"], ["view", "--section", "m17link"]]
    assert all(fi.allowed(s) for s in sent)
    rec = json.loads((out / "identify.json").read_text())
    assert rec["verdict"].startswith("IDENTIFIED: m17link-c1a at fef59f1") and rec["image_size"] == "664244"
    assert "IDENTIFIED" in (out / "identify.md").read_text()


def test_an_unknown_hash_is_unknown(tmp_path, monkeypatch):
    c, _ = fake(tmp_path, monkeypatch, "ab" * 32)
    out = tmp_path / "out"
    assert fi.main(["identify", "--port", "COM4", "--client", str(c), "--out", str(out)]) == 1
    assert json.loads((out / "identify.json").read_text())["verdict"].startswith("UNKNOWN")


def test_no_hash_is_reported_as_such(tmp_path, monkeypatch):
    c, _ = fake(tmp_path, monkeypatch, "pending")
    out = tmp_path / "out"
    assert fi.main(["identify", "--port", "COM4", "--client", str(c), "--out", str(out)]) == 1
    assert json.loads((out / "identify.json").read_text())["verdict"].startswith("NO HASH")


def test_bad_input_sends_nothing(tmp_path, monkeypatch):
    c, log = fake(tmp_path, monkeypatch, C1A)
    assert fi.main(["identify", "--port", "COM4; del x", "--client", str(c)]) == 2
    assert fi.main(["identify", "--port", "COM4", "--client", str(tmp_path / "other.py")]) == 2
    assert not log.exists()


def test_only_read_only_requests_are_allowed():
    for bad in (["m17", "tx"], ["support", "--dangerous"], ["reset"], ["mem", "write"], ["view"]):
        assert not fi.allowed(bad)


def test_match_command(capsys):
    assert fi.main(["match", C1A.upper()]) == 0
    assert "m17link-c1a at fef59f1" in capsys.readouterr().out
    assert fi.main(["match", "00" * 32]) == 1
    assert fi.main(["match", "xyz"]) == 2
