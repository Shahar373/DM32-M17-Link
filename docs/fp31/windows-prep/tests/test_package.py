# SPDX-License-Identifier: MIT
"""The preparation package's tools on made-up files (HOST, SYNTHETIC). On Windows with both PowerShells, elsewhere with pwsh.

    M17_PREP=<unpacked package> python -m pytest -q docs/fp31/windows-prep/tests

No firmware is needed: the expected digest is replaced by that of a made-up image, except in the test that reads known_files.json."""
import hashlib
import json
import os
import pathlib
import random
import re
import shutil
import subprocess
import sys
import zipfile

import pytest

PKG = pathlib.Path(os.environ.get("M17_PREP") or pathlib.Path(__file__).resolve().parents[1] / "package")
ENGINES = [e for e in (("powershell", "pwsh") if os.name == "nt" else (os.environ.get("PWSH", "pwsh"),)) if shutil.which(e)]
SIZE, REGION = 764152, 901120
APP = bytes.fromhex("80c02070") + random.Random(1).randbytes(SIZE - 4)
VENDOR = bytes.fromhex("2c1101c0")
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="Windows only")


def test_there_is_a_powershell():
    assert ENGINES and (os.name != "nt" or len(ENGINES) == 2)


@pytest.fixture(params=ENGINES)
def ps(request, tmp_path):
    def run(script, *args):
        r = subprocess.run([request.param, "-NoProfile", *(["-ExecutionPolicy", "Bypass"] if os.name == "nt" else []), "-File",
                            str(PKG / "tools" / script), *map(str, args), "-NoOpen", "-ReportDir", str(tmp_path / "rep")],
                           capture_output=True, timeout=120)
        reports = sorted((tmp_path / "rep").glob("*.html"), key=lambda p: p.stat().st_mtime) if (tmp_path / "rep").exists() else []
        return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace"), \
            reports[-1].read_text("utf-8-sig") if reports else ""
    return run


@pytest.fixture
def known(tmp_path):
    k = json.loads((PKG / "tools" / "known_files.json").read_text("utf-8-sig"))
    k["recovery"]["sha256"] = hashlib.sha256(APP).hexdigest()
    p = tmp_path / "known.json"
    p.write_text(json.dumps(k))
    return p


def state(d):
    return {str(p.relative_to(d)): (p.stat().st_size, p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(d.rglob("*")) if p.is_file()}


def test_finds_by_content_and_changes_nothing(ps, known, tmp_path):
    d = tmp_path / "התיקייה שלי" / "x"
    d.mkdir(parents=True)
    region = APP + b"\xff" * (REGION - SIZE)
    wrong = APP[:-1] + bytes([APP[-1] ^ 1])
    bad_pad = bytearray(region + b"\x11" * 5000)
    bad_pad[SIZE + 9] = 0
    for n, data in {"renamed.dat": APP, "M-RADIO-A.bin": region + b"\x11" * 50000, "x.app-region.bin": region,
                    "progmem.bin": b"\x22" * 0xC000 + region + b"\x33" * (0x100000 - 0xE8000),
                    "stock.bin": b"\x22" * 0xC000 + VENDOR + b"\1" * (0x100000 - 0xC004),
                    "M17Link-FP3-TRX-5ea1b0d.bin": wrong, "5ea1b0d-pad.bin": bytes(bad_pad), "broken.zip": b"PK nonsense"}.items():
        (d / n).write_bytes(data)
    with zipfile.ZipFile(d / "kit.zip", "w", 8) as z:
        z.writestr("a/app.bin", APP)
    with zipfile.ZipFile(d / "outer.zip", "w", 8) as z:
        z.write(d / "kit.zip", "kit.zip")
    before = state(tmp_path / "התיקייה שלי")
    code, out, html = ps("find_recovery.ps1", d.parent, "-Known", known)
    assert code == 0, out
    kinds = re.findall(r"^  ([A-Z]+) ", out, re.M)
    assert sorted(kinds) == sorted(["EXACT"] * 3 + ["MERGED", "REGION", "DUMP", "VENDOR"] + ["LOOKALIKE"] * 2), out
    assert "3 exact (1 loose file(s) on 1 drive(s)), 3 that contain it, 1 not read" in out
    assert "renamed.dat" in html and "רק בכונן אחד" in html and "התיקייה שלי" in html
    assert state(tmp_path / "התיקייה שלי") == before


def test_nothing_and_only_containing(ps, known, tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "M17Link-FP3-TRX-5ea1b0d.bin").write_bytes(APP[:-1])
    code, out, html = ps("find_recovery.ps1", tmp_path / "a", "-Known", known)
    assert code == 4 and "לא קובץ השחזור" in html, out
    (tmp_path / "a" / "m.bin").write_bytes(APP + b"\xff" * (REGION - SIZE) + b"\x11" * 9)
    assert ps("find_recovery.ps1", tmp_path / "a", "-Known", known)[0] == 3


def test_a_whole_copy_of_the_wrong_program_is_not_accepted_with_the_real_pin(ps, tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "app.bin").write_bytes(APP)
    assert ps("find_recovery.ps1", tmp_path / "a")[0] == 4
    k = json.loads((PKG / "tools" / "known_files.json").read_text("utf-8-sig"))["recovery"]
    assert k["sha256"] == "b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be" and k["size"] == SIZE


def backup(root, cal, seed, change=False):
    q = bytearray(random.Random(seed).randbytes(1 << 20) + b"\xff" * (15 << 20))
    for x in range(0x1000, 0xC9000, 4096):
        q[x + 4095] = 0
    q[cal:cal + 8], q[cal + 4095] = bytes.fromhex("00400047ffffffff"), 2
    pm = b"\1" * 0xC000 + VENDOR
    pm += b"\xff" * ((1 << 20) - len(pm))
    for n in ("read1", "read2"):
        d = root / "backup" / n
        d.mkdir(parents=True)
        if change and n == "read2":
            q[5] ^= 1
        (d / "q128.bin").write_bytes(q)
        (d / "progmem.bin").write_bytes(pm)
    return root


def test_backups(ps, tmp_path):
    a, b, bad = backup(tmp_path / "a", 0xB3000, 1), backup(tmp_path / "b", 0xA7000, 2), backup(tmp_path / "c", 0xA7000, 3, True)
    code, out, html = ps("check_backup.ps1", "-FolderA", a, "-FolderB", b)
    assert code == 0 and "קושחת היצרן" in html, out
    assert ps("check_backup.ps1", "-FolderA", a, "-FolderB", bad)[0] == 3
    assert ps("check_backup.ps1", "-FolderA", b, "-FolderB", b)[0] == 3
    assert ps("check_backup.ps1", "-FolderA", tmp_path / "none", "-FolderB", b)[0] == 3


def test_computer(ps):
    code, out, html = ps("check_computer.ps1")
    assert "הבדיקה לא פתחה את הכבל" in html and (os.name != "nt" or code == 0), out


def test_the_tools_open_no_port_and_change_no_file():
    """By reading: none of the scripts names a way to a serial port, a flasher, or to change the owner's files."""
    for p in (PKG / "tools").glob("*.ps1"):
        t = p.read_text("utf-8-sig")
        for word in ("SerialPort", "Remove-Item", "Move-Item", "Copy-Item", "Rename-Item", "Set-Content", "Out-File", "WriteAllBytes",
                     "stubtool", "mode com", "Invoke-WebRequest", "::Delete", "[IO.FileAccess]::Write"):
            assert word not in t, (p.name, word)
        assert t.count("WriteAllText") == (1 if p.name == "common.ps1" else 0)
    for p in PKG.glob("*.bat"):
        assert not re.search(r"\b(COM\d|del|move|copy|stubtool)\b", p.read_text("ascii"), re.I), p.name


@pytest.mark.skipif(not os.environ.get("M17_PREP"), reason="needs the built package")
class TestBuilt:
    def test_every_file_is_listed_and_damage_is_seen(self, ps, tmp_path):
        code, out, _ = ps("check_package.ps1")
        assert code == 0, out
        assert not [p for p in PKG.rglob("*") if p.is_file() and p.suffix.lower() in (".bin", ".elf", ".hex")]
        assert not [p for p in PKG.rglob("*") if "serial" in p.name.lower() and "UpdaterDemo" in str(p) and "pyserial" in p.name.lower()]

    def test_damage(self, tmp_path):
        d = tmp_path / "חבילה"
        shutil.copytree(PKG, d, ignore=shutil.ignore_patterns("apps", "installer", "reports"))
        keep = [x for x in (PKG / "SHA256SUMS.txt").read_text("utf-8").splitlines(True) if "  apps/" not in x and "  installer/" not in x]
        (d / "SHA256SUMS.txt").write_bytes("".join(keep).encode())
        run = [ENGINES[0], "-NoProfile", *(["-ExecutionPolicy", "Bypass"] if os.name == "nt" else []), "-File",
               str(d / "tools" / "check_package.ps1"), "-NoOpen"]
        assert subprocess.run(run, timeout=60).returncode == 0
        (d / "extra.txt").write_text("x")
        assert subprocess.run(run, timeout=60).returncode == 3
        (d / "extra.txt").unlink()
        with open(d / "MANIFEST.json", "ab") as f:
            f.write(b" ")
        assert subprocess.run(run, timeout=60).returncode == 3

    @WINDOWS
    def test_the_programs(self, tmp_path):
        d = tmp_path / "תיקייה עם רווח"
        shutil.copytree(PKG / "apps", d)
        r = subprocess.run([str(d / "M17LinkStudio" / "M17LinkStudio.exe"), "--check", "--demo", "--data", str(tmp_path / "data")], timeout=120)
        assert r.returncode == 0
        for extra in ([], ["--fault"]):
            res = tmp_path / "result.txt"
            r = subprocess.run([str(d / "UpdaterDemo" / "UpdaterDemo.exe"), "--check", "--result", str(res), *extra,
                                "--shot", os.path.join(os.environ.get("M17_SHOTS", str(tmp_path)), f"updater{len(extra)}.png")], timeout=180)
            assert r.returncode == 0 and res.read_text("utf-8").strip() == "OK", res.read_text("utf-8") if res.exists() else r.returncode

    @WINDOWS
    def test_the_updater_demo_with_its_program_and_its_data_on_two_drives(self, tmp_path):
        other = next((d for d in (os.environ["SystemDrive"], "D:") if d.lower() != PKG.drive.lower() and os.path.isdir(d + "\\")), None)
        if not other:
            pytest.skip("one drive only")
        tmp = os.path.join(other + "\\", "m17-two-drives")
        os.makedirs(tmp, exist_ok=True)
        r = subprocess.run([str(PKG / "apps" / "UpdaterDemo" / "UpdaterDemo.exe"), "--check"], env=dict(os.environ, TEMP=tmp, TMP=tmp), timeout=180)
        assert r.returncode == 0

    @WINDOWS
    def test_the_launchers(self, tmp_path):
        env = dict(os.environ, M17_NOPAUSE="1", M17_PREP_ARGS=f"-NoOpen -ReportDir {tmp_path}")
        (tmp_path / "a b").mkdir()
        (tmp_path / "a b" / "app.bin").write_bytes(APP)
        for name, args, want in (("3_CHECK_PACKAGE.bat", [], 0), ("4_CHECK_THIS_COMPUTER.bat", [], 0),
                                 ("5_FIND_RECOVERY_FILE.bat", [str(tmp_path / "a b"), str(tmp_path)], 4), ("6_CHECK_OLD_BACKUP.bat", [], 3)):
            r = subprocess.run([str(PKG / name), *args], env=env, capture_output=True, timeout=120)
            assert r.returncode == want, (name, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace"))
        out = subprocess.run([str(PKG / "5_FIND_RECOVERY_FILE.bat"), str(tmp_path / "a b"), str(tmp_path)], env=env, capture_output=True).stdout
        assert out.count(b"Searching:") == 2


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
