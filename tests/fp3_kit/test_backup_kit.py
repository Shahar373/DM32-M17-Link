# SPDX-License-Identifier: MIT
"""The radio backup kit: complete without any firmware, unable to install, and the FP3 kit accepts what it leaves (SIMULATION, SYNTHETIC)."""
import json
import os
import shutil
import subprocess
import sys
import zipfile

import conftest
import pytest
import simulate


@pytest.fixture(scope="module")
def backup_zip(rf, tmp_path_factory):
    z = tmp_path_factory.mktemp("zip") / "backup.zip"
    r = subprocess.run([sys.executable, str(conftest.KITDIR / "make_backup_kit.py"), "--rf-repo", str(rf), "--out", str(z)], capture_output=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
    return z


def test_backup_kit_holds_no_firmware(backup_zip):
    z = zipfile.ZipFile(backup_zip)
    assert not [n for n in z.namelist() if n.lower().endswith((".bin", ".elf", ".hex")) or "stubtool" in n or n.endswith("INSTALL_HE.md")]
    man = json.loads(z.read("M17Link-Radio-Backup-Kit/BUILD_MANIFEST.json"))
    assert man["release"]["backup_only"] and man["label"] == "NO FIRMWARE" and "candidate" not in man["release"]
    assert max(i.file_size for i in z.infolist()) < 300_000, "nothing of a firmware's or a codec's size"


@pytest.mark.parametrize("b", ["nrf-049", "nrfb-050"])
def test_backup_of_radio_b(backup_zip, kit_zip, rf, tmp_path, b):
    w, lines = simulate.World(backup_zip, tmp_path / "רדיו שני", rf, b, kit_zip), []
    before = {m: simulate.sha(w.flash("B", m).read_bytes()) for m in ("progmem", "q128")}
    assert simulate.backup_only(w, lines.append) == 0, "\n".join(lines)
    assert {m: simulate.sha(w.flash("B", m).read_bytes()) for m in before} == before, "the radio is as it was"

    copy = w.out / "another disk"           # a copy with one other byte, a missing file, or on the same place
    page = copy / "cal_page.bin"
    good = page.read_bytes()
    page.write_bytes(good[:-2] + b"\0\2")
    rc, out = w.run("backup", "B", "--copy", copy)
    assert rc == 1 and "BACKUP COPY FAIL" in out and "cal_page.bin" in out, out
    page.unlink()
    assert w.run("backup", "B", "--copy", copy)[0] == 1
    assert w.run("backup", "B", "--copy", w.root("B") / "backup")[0] == 1

    record = (w.root("B") / "fp3/device.json").read_bytes()
    w.use(1)                                # the FP3 kit, later: the same backup and the same record, without a new read
    rc, out = w.run("identify", "B")
    assert rc == 0 and "IDENTIFIED" in out and (w.root("B") / "fp3/device.json").read_bytes() == record, out
    rc, out = w.run("prepare", "B")
    assert rc == 0 and "SIMULATION PASS" in out, out


def test_backup_that_is_radio_as(backup_zip, rf, tmp_path):
    w = simulate.World(backup_zip, tmp_path / "w", rf)
    for what in ("read1", "read2"):
        assert w.read("A", what)[0] == 0
    shutil.copytree(w.root("A") / "backup", w.root("B") / "backup")
    rc, out = w.run("backup", "B")
    assert rc == 1 and "[FAIL] the calibration differs from radio A's backup" in out and "BACKUP PASS" not in out, out


def test_every_command_of_the_backup_kit_on_both_radios(backup_zip, rf, tmp_path):
    """HARDWARE found it: radio A, which already has its rollback file, crashed 'prereq' (KeyError 'merged'). Every command that the backup
    kit allows, on A and B as the owner's folders are, A's rollback checks included."""
    w = simulate.World(backup_zip, tmp_path / "רדיו שני", rf)
    for n in "AB":
        for what in ("read1", "read2"):
            assert w.read(n, what)[0] == 0
    for what in ("read1", "read2"):
        (w.root("A") / "backup" / what / "read.json").unlink()      # radio A's backup is an old one
    w.put("A", w.fp2)

    def run(*a, **kw):
        rc, out = w.run(*a, **kw)
        assert "Traceback" not in out, f"{a}:\n{out}"
        return rc, out

    assert run("verify")[0] == 0
    for n in "AB":
        assert run("identify", n)[0] == 0
        rollback = w.root(n) / "fw/app_from_dump.bin"
        for there in (False, True):
            if there:
                rollback.parent.mkdir(exist_ok=True)
                rollback.write_bytes((w.root(n) / "backup/read1/progmem.bin").read_bytes()[simulate.APP:])
            rc, out = run("prereq", n)
            assert rc == 0 and f"PREREQUISITES PASS - radio {n}" in out, out
            assert ("is this backup's own application area" in out) == there, out
            if sys.platform == "win32":                                 # as the owner starts it: Windows PowerShell 5.1
                r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(w.kit / "FP3.ps1"), "prereq", "--radio", n,
                                    "--root", str(w.root(n)), "--other-root", str(w.root("B" if n == "A" else "A"))],
                                   capture_output=True, env=dict(os.environ, FP3_PYTHON=sys.executable))
                out = (r.stdout + r.stderr).decode("utf-8", "replace")
                assert r.returncode == 0 and f"PREREQUISITES PASS - radio {n}" in out and "Traceback" not in out, out
        assert run("backup", n)[0] == 0
        rc, out = run("storage", n)     # the made-up radio has bytes of its own where the codeplug goes, and nothing where the settings go
        assert rc == 0 and f"STORAGE CHECK DONE - radio {n}: no storage claim needed" in out and "0x720000: AMBIGUOUS" in out, out
        assert run("read", n, "--what", "read1", "--port", "COM9")[0] == 1      # the backup exists: nothing is overwritten
    for n in "AB":                       # a factory radio's data where the settings go: said, and nothing is changed
        files = [w.root(n) / "backup" / x / "q128.bin" for x in ("read1", "read2")]
        good = files[0].read_bytes()
        for f in files:
            f.write_bytes(good[:0x711200] + b"maker" + good[0x711205:])
        (w.root(n) / "backup/SHA256SUMS.txt").unlink()
        assert run("identify", n)[0] == 0
        before = {f: simulate.sha(f.read_bytes()) for f in w.root(n).rglob("*") if f.is_file()}
        rc, out = run("storage", n)
        assert rc == 0 and "a storage claim WOULD BE REQUIRED" in out and "TX inhibit: a choice is NOT kept" in out, out
        assert {f: simulate.sha(f.read_bytes()) for f in w.root(n).rglob("*") if f.is_file()} == before
        for f in files:
            f.write_bytes(good)
        (w.root(n) / "backup/SHA256SUMS.txt").unlink()
        assert run("backup", n)[0] == 0
    # the rollback checks are as strict as before
    for path, text in ((w.root("A") / "fw/app_from_dump.bin", "is this backup's own application area"),
                       (w.root("B") / "fw/app_from_dump.bin", "is this backup's own application area"),
                       (w.root("A") / "m17link/M17Link-FP2_codec.bin", "is FP2, with radio A's own codec")):
        n = "B" if "dm32-b" in str(path) else "A"
        good = path.read_bytes()
        path.write_bytes(good[:0x2000] + bytes([good[0x2000] ^ 1]) + good[0x2001:])
        rc, out = run("prereq", n)
        assert rc == 1 and "[FAIL]" in out and "PREREQUISITES FAIL" in out, out
        path.write_bytes(good)
    for f in (w.root("A") / "m17link/M17Link-FP2_codec.bin", w.root("A") / "fw/app_from_dump.bin", w.root("B") / "backup/read1/progmem.bin",
              w.root("B") / "backup/read1/q128.bin", w.root("B") / "backup/cal_page.bin", w.root("B") / "stock/DM32_NRF_049_20251017.bin",
              w.kit / "NO_FIRMWARE.txt"):
        run("classify", None, "--file", f)
    for cmd in (("gateway", None, "--file", w.kit / "NO_FIRMWARE.txt"), ("app",), ("prepare", "A"), ("ready", "A"), ("before", "A", "--port", "COM9")):
        rc, out = run(*cmd)
        assert rc == 1 and "it holds no firmware" in out, out
