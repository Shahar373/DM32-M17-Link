# SPDX-License-Identifier: MIT
"""Phase 16.2 (K7): CI must not publish firmware images; workflow permissions stay read-only; required check names
are kept. Reads the workflow files as text (no YAML dependency needed)."""
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WF = os.path.join(ROOT, ".github", "workflows")


def _jobs(text: str) -> dict[str, str]:
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"\n  ([A-Za-z0-9_-]+):\n", "\n" + body)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def _uploads(job: str) -> list[str]:
    out = []
    for m in re.finditer(r"uses: actions/upload-artifact@v\d+\n(?:\s+.*\n?)*?\s+path: ?(\|?)([^\n]*)((?:\n\s{12,}[^\n]+)*)",
                         job):
        out.append((m.group(2) + m.group(3)).strip())
    return out


def test_no_firmware_image_is_uploaded():
    for name in os.listdir(WF):
        text = open(os.path.join(WF, name), encoding="utf-8").read()
        for job, body in _jobs(text).items():
            for path in _uploads(body):
                assert ".bin" not in path and "fw-out" not in path and "M17Link-alpha" not in path, \
                    f"{name}:{job} uploads {path!r}"
            if "upload-artifact" in body and job in ("firmware", "release"):
                assert "check_no_binaries.py" in body, f"{name}:{job} uploads without the binary check"


def test_required_checks_keep_their_names():
    jobs = _jobs(open(os.path.join(WF, "ci.yml"), encoding="utf-8").read())
    for required in ("linux", "gateway", "firmware", "apps", "memory-and-docs", "sanitizers"):
        assert required in jobs, required
    assert '["3.11", "3.12"]' in jobs["apps"]


def test_workflows_are_read_only():
    for name in os.listdir(WF):
        text = open(os.path.join(WF, name), encoding="utf-8").read()
        assert re.search(r"^permissions:\n  contents: read$", text, re.M), name
        assert "write" not in re.findall(r"^permissions:\n((?:  .*\n)+)", text, re.M)[0], name


def test_check_no_binaries(tmp_path):
    tool = os.path.join(ROOT, "tools", "repo", "check_no_binaries.py")
    (tmp_path / "report.txt").write_text("ok\n")
    (tmp_path / "sizes.json").write_text("{}\n")
    assert subprocess.run([sys.executable, tool, str(tmp_path)], capture_output=True).returncode == 0
    (tmp_path / "rfoundry_dm32.bin").write_bytes(b"\x00\x01")
    assert subprocess.run([sys.executable, tool, str(tmp_path)], capture_output=True).returncode == 1
    (tmp_path / "rfoundry_dm32.bin").unlink()
    (tmp_path / "renamed.txt").write_bytes(b"ELF\x00\x00")
    r = subprocess.run([sys.executable, tool, str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 1 and "NUL" in r.stdout


def test_firmware_evidence_records_hash(tmp_path):
    tool = os.path.join(ROOT, "tools", "repo", "firmware_evidence.py")
    d = tmp_path / "build" / "m17link-x"
    d.mkdir(parents=True)
    (d / "rfoundry_dm32.bin").write_bytes(b"\x01" * 100)
    (d / "version").write_text("v1\n")
    out = tmp_path / "s.json"
    subprocess.run([sys.executable, tool, "--build-root", str(tmp_path / "build"), "--out", str(out)], check=True)
    import json
    rec = json.loads(out.read_text())["m17link-x"]
    assert rec["image_bytes"] == 100 and len(rec["image_sha256"]) == 64 and rec["version"] == "v1"
