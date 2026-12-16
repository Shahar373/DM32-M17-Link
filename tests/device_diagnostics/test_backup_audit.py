# SPDX-License-Identifier: MIT
"""Phase 26A read-only review of the Phase 18A/18B backup analyzer (tools/storage-analysis), on SYNTHETIC images.
No radio backup is used: the images come from tests/storage/synth_images.py, and the private strings planted in them
are invented. Checks what docs/phase26a/BACKUP_ANALYSIS.md claims:

- the inputs are never changed (SHA-256 and modification time before and after);
- no planted private string reaches any output (report, JSON, CSV, SVG, console);
- size checks: truncated, oversized and unexpected files are named as such;
- an erased region is never reported as free: unmapped space is "unknown or potentially used";
- two reads compare by sector; identical reads compare as identical.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools" / "storage-analysis" / "storage_tools.py"
sys.path.insert(0, str(ROOT / "tests" / "storage"))
import synth_images as si  # noqa: E402

SECRETS = [b"4X1PRIVATE", "דניאלסודי".encode(), b"1234567",
           b"MSG:meet at 5", b"PASS=hunter2", b"40.71284,-74.00601"]


def plant(img: bytearray) -> bytearray:
    for i, s in enumerate(SECRETS):
        off = 0x300000 + i * 0x1000 + 40
        img[off:off + len(s)] = s
    return img


def run(args, tmp):
    env = {**os.environ, "M17_NO_OPEN": "1", "M17_NOPAUSE": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, str(TOOLS)] + args, capture_output=True, text=True, env=env, cwd=tmp)


def fingerprint(folder: pathlib.Path) -> dict:
    return {str(f): (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns)
            for f in folder.rglob("*.bin")}


def assert_no_secret(out: pathlib.Path, console: str):
    bodies = [(str(f), f.read_bytes()) for f in out.rglob("*") if f.is_file()] + [("console", console.encode())]
    for name, body in bodies:
        for s in SECRETS:
            assert s not in body, (name, s)


@pytest.fixture
def radio(tmp_path):
    d = tmp_path / "radio"
    (d / "read1").mkdir(parents=True)
    (d / "read2").mkdir()
    a = plant(si.data_image(seed=1))
    b = plant(si.data_image(seed=2, oset_records=5))
    b[0x500000:0x500010] = b"CHANGED-REGION!!"
    (d / "read1" / "q128.bin").write_bytes(a)
    (d / "read2" / "q128.bin").write_bytes(b)
    (d / "progmem.bin").write_bytes(si.prog_image())
    return d


def test_analyze_is_read_only_and_private(radio, tmp_path):
    before = fingerprint(radio)
    r = run(["analyze", str(radio / "read1" / "q128.bin"), "--out", str(tmp_path / "o1")], tmp_path)
    assert r.returncode == 0, r.stderr
    assert fingerprint(radio) == before
    assert_no_secret(tmp_path / "o1", r.stdout + r.stderr)
    s = json.loads((tmp_path / "o1" / "summary.json").read_text(encoding="utf-8"))
    f = s["files"][0]
    assert len(f["sha256"]) == 64 and f["size"] == si.DATA_SIZE
    assert s["privacy"] or f.get("privacy")       # a privacy notice is part of the report
    text = json.dumps(s).lower()
    assert "unknown_or_potentially_used" in text
    assert "free region" not in text and "is free" not in text


def test_compare_two_reads(radio, tmp_path):
    before = fingerprint(radio)
    r = run(["compare", str(radio / "read1" / "q128.bin"), str(radio / "read2" / "q128.bin"),
             "--out", str(tmp_path / "o2")], tmp_path)
    assert r.returncode == 0, r.stderr
    assert fingerprint(radio) == before
    assert_no_secret(tmp_path / "o2", r.stdout + r.stderr)
    s = json.loads((tmp_path / "o2" / "summary.json").read_text(encoding="utf-8"))
    assert s["sector_changes"], "the planted change must show as a changed sector"
    assert b"CHANGED-REGION" not in (tmp_path / "o2" / "changes.csv").read_bytes()


def test_identical_reads(radio, tmp_path):
    same = radio / "read2" / "q128.bin"
    same.write_bytes((radio / "read1" / "q128.bin").read_bytes())
    r = run(["compare", str(radio / "read1" / "q128.bin"), str(same), "--out", str(tmp_path / "o")], tmp_path)
    assert r.returncode == 0, r.stderr
    s = json.loads((tmp_path / "o" / "summary.json").read_text(encoding="utf-8"))
    assert not s["sector_changes"]


def test_program_flash(radio, tmp_path):
    r = run(["analyze", str(radio / "progmem.bin"), "--out", str(tmp_path / "o3")], tmp_path)
    assert r.returncode == 0, r.stderr
    assert_no_secret(tmp_path / "o3", r.stdout + r.stderr)


@pytest.mark.parametrize("size,status", [(si.DATA_SIZE // 2, "truncated"), (si.DATA_SIZE + 4096, "oversized")])
def test_size_checks(tmp_path, size, status):
    f = tmp_path / "q128.bin"
    f.write_bytes(b"\xff" * size)
    sys.path.insert(0, str(TOOLS.parent))
    import storage_tools  # noqa: PLC0415
    assert storage_tools.check_input(str(f))["status"] == status


def test_unknown_file_is_raw(tmp_path):
    sys.path.insert(0, str(TOOLS.parent))
    import storage_tools  # noqa: PLC0415
    f = tmp_path / "mystery.dat"
    f.write_bytes(b"\x00" * 12345)
    r = storage_tools.check_input(str(f))
    assert r["status"] == "unexpected" and "raw" in r["en"]


def test_tools_have_no_write_or_network_path():
    for name in ("storage_tools.py", "analyze_backup.py", "ownership.py"):
        src = (TOOLS.parent / name).read_text(encoding="utf-8")
        for bad in ("import socket", "urllib.request", "import requests", "http.client", "serial", "os.remove(",
                    "os.unlink(", "shutil.rmtree(", "os.rename(", "os.replace("):
            assert bad not in src, (name, bad)
