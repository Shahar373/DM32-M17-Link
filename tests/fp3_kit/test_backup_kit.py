# SPDX-License-Identifier: MIT
"""The radio backup kit: complete without any firmware, unable to install, and the FP3 kit accepts what it leaves (SIMULATION, SYNTHETIC)."""
import json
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
