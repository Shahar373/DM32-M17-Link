# SPDX-License-Identifier: MIT
"""Phase 18B.2: storage_tools.py (backup analyzer v2), tested only on SYNTHETIC images built by synth_images.py."""
import hashlib
import json
import os
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(ROOT, "tools", "storage-analysis")
sys.path.insert(0, HERE)
sys.path.insert(0, TOOL)

import storage_tools as st  # noqa: E402
import synth_images as si  # noqa: E402


@pytest.fixture(autouse=True)
def private_reports_root(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "REPORTS_ROOT", str(tmp_path / "reports-root"))


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def snap(path):
    s = os.stat(path)
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest(), s.st_size, s.st_mtime_ns, stat.S_IMODE(s.st_mode)


def all_output(out):
    blob = b""
    for fn in os.listdir(out):
        with open(os.path.join(out, fn), "rb") as fh:
            blob += fh.read()
    return blob


def test_analyze_writes_all_outputs_and_leaves_input(tmp_path):
    p = write(str(tmp_path / "גיבוי רדיו" / "read1" / "q128.bin"), bytes(si.data_image()))
    before = snap(p)
    rc, out, rep = st.run([p], out=str(tmp_path / "out"), quiet=True)
    assert rc == 0
    assert snap(p) == before
    assert sorted(os.listdir(out)) == ["memory_map.svg", "regions.csv", "report.html", "sectors.csv",
                                       "summary.json"]
    f = rep["files"][0]
    assert f["input_check"]["status"] == "ok" and f["kind"] == "data"
    assert len(f["utilization_per_mib"]) == 16
    assert sum(u["not_erased"] for u in f["utilization_per_mib"]) == sum(
        v for k, v in f["observed_sectors"].items() if k != "erased")
    ET.parse(os.path.join(out, "memory_map.svg"))   # well-formed SVG
    with open(os.path.join(out, "report.html"), encoding="utf-8") as fh:
        h = fh.read()
    assert "lang='he'" in h and "lang='en'" in h and "setLang" in h
    with open(os.path.join(out, "sectors.csv"), encoding="utf-8-sig") as fh:
        assert sum(1 for _ in fh) == 4096 + 1


def test_no_private_text_reaches_any_output(tmp_path):
    p = write(str(tmp_path / "q128.bin"), bytes(si.data_image()))
    rc, out, rep = st.run([p], out=str(tmp_path / "out"), quiet=True)
    blob = all_output(out)
    for marker in (si.FAKE_CALLSIGN, si.FAKE_NAME, si.FAKE_PIN):
        assert marker not in blob
    pv = rep["files"][0]["privacy"]
    assert pv["likely_personal_data"] is True
    assert pv["totals"]["callsign_like"] >= 1 and pv["totals"]["hebrew_runs"] >= 1


def test_truncated_file_is_reported_and_analysed(tmp_path):
    p = write(str(tmp_path / "q128.bin"), bytes(si.data_image())[:0x800000 + 100])
    rc, out, rep = st.run([p], out=str(tmp_path / "out"), quiet=True)
    assert rc == 0
    c = rep["files"][0]["input_check"]
    assert c["status"] == "truncated" and "8388708 of 16777216" in c["en"]
    assert any("partial" in w["en"] for w in c["warnings"])
    assert rep["files"][0]["kind"] == "data"


@pytest.mark.parametrize("data,status", [(b"", "empty"), (None, "missing")])
def test_missing_or_empty_writes_nothing(tmp_path, data, status):
    p = str(tmp_path / "q128.bin")
    if data is not None:
        write(p, data)
    out = str(tmp_path / "out")
    assert st.check_input(p)["status"] == status
    rc, _, _ = st.run([p], out=out, quiet=True)
    assert rc == 4 and not os.path.exists(out)


def test_oversized_and_unknown(tmp_path):
    p = write(str(tmp_path / "q128.bin"), b"\xff" * (si.DATA_SIZE + 4096))
    assert st.check_input(p)["status"] == "oversized"
    q = write(str(tmp_path / "dump.bin"), b"\xff" * 12345)
    assert st.check_input(q)["status"] == "unexpected"


def test_compare_identical(tmp_path):
    a = bytes(si.data_image())
    p1, p2 = write(str(tmp_path / "read1" / "q128.bin"), a), write(str(tmp_path / "read2" / "q128.bin"), a)
    rc, out, rep = st.run([p1, p2], out=str(tmp_path / "out"), quiet=True)
    assert rc == 0 and rep["comparison"]["identical"] and rep["sector_changes"] == []
    with open(os.path.join(out, "changes.csv"), encoding="utf-8-sig") as fh:
        assert len(fh.read().strip().splitlines()) == 1


def test_compare_classifies_each_sector_change(tmp_path):
    a = bytearray(si.data_image())
    b = bytearray(a)
    b[0x711000 + 256 * 5:0x711000 + 256 * 5 + 4] = b"OSET"            # programmed only (append to the ring)
    b[0x7B0000:0x7B1000] = b"\xff" * 4096                            # erased (a whole sector of dense data)
    b[0x720000:0x720008] = b"OpenGD78"                                # rewritten (needs 0 -> 1 somewhere)
    b[0x7F0000:0x7F0010] = b"\x01" * 16                               # written into an erased sector
    p1, p2 = write(str(tmp_path / "1" / "q128.bin"), a), write(str(tmp_path / "2" / "q128.bin"), b)
    rc, out, rep = st.run([p1, p2], out=str(tmp_path / "out"), quiet=True)
    kinds = {r["address"]: r["change"] for r in rep["sector_changes"]}
    assert kinds["0x711000"].startswith("programmed only")
    assert kinds["0x7B0000"] == "erased"
    assert kinds["0x7F0000"] == "written (was erased)"
    assert any(v.startswith("rewritten") for v in kinds.values())
    assert rep["sector_changes"][0]["region"]
    assert sum(rep["comparison"]["changes_by_kind"].values()) == len(rep["sector_changes"])


def test_compare_different_sizes(tmp_path):
    a = bytes(si.data_image())
    p1, p2 = write(str(tmp_path / "1" / "q128.bin"), a), write(str(tmp_path / "2" / "q128.bin"), a[:-8192])
    rc, out, rep = st.run([p1, p2], out=str(tmp_path / "out"), quiet=True)
    assert rc == 0
    assert rep["files"][1]["input_check"]["status"] == "truncated"
    assert rep["sector_changes"][-1]["change"] == "size differs from here"


def test_find_pair_any_case_and_fallback(tmp_path):
    write(str(tmp_path / "READ1" / "Q128.BIN"), b"\xff")
    write(str(tmp_path / "Read2" / "q128.bin"), b"\xff")
    a, b = st.find_pair(str(tmp_path))
    assert a.endswith(os.path.join("READ1", "Q128.BIN")) and b.endswith(os.path.join("Read2", "q128.bin"))
    empty = tmp_path / "empty"
    empty.mkdir()
    a, b = st.find_pair(str(empty))
    assert not os.path.exists(a) and not os.path.exists(b)   # reported as missing by the caller
    assert st.main(["compare", "--folder", str(empty), "--out", str(tmp_path / "o")]) == 4


def test_backup_inside_a_git_tree_is_warned(tmp_path):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    p = write(str(tmp_path / "repo" / "backups" / "q128.bin"), b"\xff" * si.DATA_SIZE)
    assert any("git" in w["en"] for w in st.check_input(p)["warnings"])


def test_output_folder_may_not_contain_an_input(tmp_path):
    p = write(str(tmp_path / "out" / "q128.bin"), b"\xff" * si.DATA_SIZE)
    rc, _, _ = st.run([p], out=str(tmp_path / "out"), quiet=True)
    assert rc == 2


def test_unknown_region_data_and_repeated_structures(tmp_path):
    img = bytearray(si.data_image(oset_records=14))
    img[0x14A000:0x14A100] = bytes(range(256))                        # data in an UNKNOWN gap
    img[0x200000:0x201000] = img[0x7AF000:0x7B0000]                   # an identical copy of a sector
    p = write(str(tmp_path / "q128.bin"), img)
    rc, out, rep = st.run([p], out=str(tmp_path / "out"), quiet=True)
    mc = rep["files"][0]["map_conflicts"]
    assert any(u["start"] == "0x14A000" and u["class"] == "UNKNOWN" for u in mc["data_in_unknown_or_potentially_used"])
    rp = rep["files"][0]["repeated"]
    assert rp["identical_sector_groups"] >= 1
    assert any(r["stride"] == 256 for r in rp["record_layouts"])   # the settings ring: 256-byte slots


def test_program_flash(tmp_path):
    p = write(str(tmp_path / "progmem.bin"), bytes(si.prog_image()))
    rc, out, rep = st.run([p], out=str(tmp_path / "out"), quiet=True)
    assert rc == 0 and rep["files"][0]["kind"] == "program"
    assert rep["files"][0]["map_conflicts"] == {"applies": False}


def test_latest_pointer_and_open(tmp_path):
    p = write(str(tmp_path / "q128.bin"), b"\xff" * si.DATA_SIZE)
    rc, out, _ = st.run([p], quiet=True)
    assert rc == 0 and out.startswith(st.REPORTS_ROOT)
    assert st.latest_report() == os.path.join(out, "report.html")
    assert st.main(["open", "--print-only"]) == 0


def test_selftest_does_not_touch_the_latest_pointer():
    assert st.selftest() == 0
    assert st.latest_report() is None


def test_cli_runs_as_a_script(tmp_path):
    p = write(str(tmp_path / "q128.bin"), bytes(si.data_image()))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, os.path.join(TOOL, "storage_tools.py"), "analyze", p, "--out",
                        str(tmp_path / "o")], capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "PRIVACY" in r.stdout and "report:" in r.stdout
    with open(str(tmp_path / "o" / "summary.json"), encoding="utf-8") as fh:
        assert json.load(fh)["schema"] == "m17link-storage-report/2"


def test_launchers():
    bats = ["INSTALL_STORAGE_TOOLS.bat", "ANALYZE_BACKUP.bat", "COMPARE_BACKUPS.bat", "OPEN_STORAGE_REPORT.bat",
            "TEST_STORAGE_TOOLS.bat", "RUN_MESSENGER_DEMO.bat"]
    for b in bats:
        with open(os.path.join(TOOL, b), "rb") as fh:
            raw = fh.read()
        assert raw.startswith(b"@echo off\r\n"), b
        assert raw.count(b"\n") == raw.count(b"\r\n"), b                # CRLF only
        assert b"storage_tools.py" in raw or b"run_messenger_demo.py" in raw, b
        assert b'\\"' not in raw, b                                      # cmd.exe misreads escaped quotes
    for sh in ["install_storage_tools.sh", "analyze_backup_v2.sh", "compare_backups.sh", "open_storage_report.sh",
               "test_storage_tools.sh", "run_messenger_demo.sh"]:
        with open(os.path.join(TOOL, sh), "rb") as fh:
            assert fh.read().startswith(b"#!"), sh
        if os.name != "nt":                                              # Windows has no execute bit
            mode = os.stat(os.path.join(TOOL, sh)).st_mode
            assert mode & stat.S_IXUSR, sh
