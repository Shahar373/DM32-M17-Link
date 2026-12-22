# SPDX-License-Identifier: MIT
"""The FP2.1 lab kit (HOST and SIMULATION, SYNTHETIC files; no port, no radio): the procedure for two radios from end to end,
and what must stop it. The checks shared with FP2 are in test_fp2_lab_kit.py. Needs the pinned RadioFoundry tree."""
import json
import os
import pathlib
import shutil
import sys
import zipfile

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_fp2_lab_kit as fp2  # noqa: E402
import fp21_kit_world as world  # noqa: E402

gen, RF, pytestmark = fp2.gen, fp2.RF, fp2.pytestmark
REL = gen.RELEASES["fp21"]
FRONT = '''"""a stand-in for DM32-Trunking's front end: it allows the first write over the stock firmware"""
def install(st, out=print):
    real = st.Radio.write_image
    st.Radio.write_image = lambda self, image, progress=None: real(self, image, progress=progress, replace_stage=True)
'''


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return fp2.make_fixture(tmp_path_factory.mktemp("fp21"), "fp21")


@pytest.fixture(scope="module")
def ready(made, tmp_path_factory):
    """both radios' files with the merge done; tests that change a file put it back or work on a copy"""
    t = tmp_path_factory.mktemp("רדיו שני")
    tools = t / "trunking"
    (tools / "tools").mkdir(parents=True)
    (tools / "tools/dm32-stubtool.py").write_text(FRONT)
    (tools / "Restore-Dm32Stock.ps1").write_text("# stand-in\n")
    w = world.World(made[3], t / "w", RF, RF, tools, own_tools=True)
    rc, out = w.merge()
    assert rc == 0, out
    return w


def test_contents(made):
    z = zipfile.ZipFile(made[3])
    names = [n[len(REL["root"]) + 1:] for n in z.namelist()]
    assert {"M17Link-FP2.1.bin", "7A_CHECK_CONNECTED.bat", "SHA256SUMS.txt", "BUILD_MANIFEST.json", *REL["doc_files"]} <= set(names)
    assert [n for n in names if n.endswith((".bin", ".elf", ".hex"))] == ["M17Link-FP2.1.bin"]
    assert not [n for n in names if "stubtool" in n], "no flashing tool in the kit"
    assert b"FP2.1 offline kit" in z.read(REL["root"] + "/1_VERIFY_KIT.bat")
    man = json.loads(z.read(REL["root"] + "/BUILD_MANIFEST.json"))
    assert man["profile"] == "m17link-preview-rc2-fp21" and man["public_release"] is False and man["flashed"] is False
    assert set(gen.FP21_FEATURES) <= set(man["features"])


@pytest.mark.parametrize("change,text", [
    (lambda f: (f / "b1/flags").write_text((f / "b1/flags").read_text().strip() + " -DCONFIG_M17LINK_FP21=0\n"), "kept preferences"),
    (lambda f: (f / "b1/rfoundry_dm32.map").write_text((f / "b1/rfoundry_dm32.map").read_text().replace(" .text.m17l_set_encode\n", "")), "m17l_set_encode"),
    (lambda f: (f / "build.log").write_text("             RAM:      179738 B     211456 B     85.00%\n"), "over the budget"),
])
def test_generator_refuses(made, tmp_path, change, text):
    fix = tmp_path / "fix"
    shutil.copytree(made[1], fix)
    change(fix)
    r = fp2._gen(fix, tmp_path / "x.zip", "fp21")
    assert r.returncode != 0 and text in r.stdout + r.stderr and not (tmp_path / "x.zip").exists(), r.stdout + r.stderr


def test_fp2_builds_do_not_make_an_fp21_kit(tmp_path):
    fix = fp2.make_fixture(tmp_path, "fp2")[1]
    r = fp2._gen(fix, tmp_path / "x.zip", "fp21")
    assert r.returncode != 0 and "is not m17link-preview-rc2-fp21" in r.stdout + r.stderr


def test_a_private_kit_needs_the_approved_commit(made, tmp_path):
    """no other commit can be packed as FP2.1, whatever the builds say"""
    src = tmp_path / "src"
    fp2.subprocess.run(["git", "init", "-q", str(src)], check=True)
    fp2.subprocess.run(["git", "-C", str(src), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    args = ["--release", "fp21", "--source", str(src), "--out", str(tmp_path / "x.zip")]
    for o in ("--build1", "--build2", "--lean-dir", "--stack1", "--build-log", "--rf-repo"):
        args += [o, "x"]
    real = gen.git
    try:
        gen.git = lambda *a, **k: "" if a[0] == "status" else real(*a, **k)
        with pytest.raises(SystemExit, match="not at the approved commit"):
            gen.main(args)
    finally:
        gen.git = real


def test_the_whole_procedure_for_both_radios(ready):
    lines = []
    assert world.procedure(_fresh(ready), lines.append) == 0, "\n".join(lines)
    assert len(lines) == 18


def _fresh(w):
    """the same files with both radios back on the stock firmware, and no merged image"""
    w.merged.unlink(missing_ok=True)
    for n in "AB":
        w.radios[n] = (w.out / n / "backup/read1/progmem.bin").read_bytes()
    return w


@pytest.fixture
def w(ready):
    if not ready.merged.exists():
        assert ready.merge()[0] == 0
    for n in "AB":
        ready.radios[n] = (ready.out / n / "backup/read1/progmem.bin").read_bytes()
    return ready


def _connected(w, name, **other):
    args = w.files(name, *w.ALL, "cal") + ["--progmem", w.flash(name)]
    for k, v in other.items():
        args += ["--" + k.replace("_", "-"), v]             # the last one counts
    return w.run("connected", *args)


def test_a_radio_must_be_named(w):
    rc, out = w.run("rollback", "--backup", w.out / "A/backup")
    assert rc == 2 and "say which radio" in out


def test_one_radios_files_never_serve_the_other(w, tmp_path):
    a, b = w.out / "A", w.out / "B"
    # B named, A's backup given; and a copy of A's folder passed off as B's
    rc, out = w.run("rollback", *w.files("B", "stock", "restore"), "--backup", a / "backup")
    assert rc == 1 and "[FAIL] radio B's calibration differs" in out, out
    shutil.copytree(a / "backup", tmp_path / "copy")
    rc, out = w.run("rollback", *w.files("B", "stock", "restore"), "--backup", tmp_path / "copy")
    assert rc == 1 and "[FAIL] radio B's calibration differs" in out, out
    # B without A's backup beside it: cannot be told apart
    rc, out = w.run("rollback", *w.files("B", "stock", "restore"), "--other-backup", tmp_path / "none")
    assert rc == 1 and "cannot be ruled out" in out
    # A is on the cable while B was named, before and after the install
    rc, out = _connected(w, "B", cal=a / "cal_now.bin")
    assert rc == 1 and "it is the OTHER radio" in out and "--write-app" not in out
    rc, out = w.run("readback", "--readback", w.flash("B", w.merged), *w.files("B", "stock", "merged", "trunking-kit"), "--cal", a / "cal_now.bin")
    assert rc == 1 and "READBACK FAIL" in out
    assert b.exists()


def test_a_backup_not_on_the_recorded_stock_firmware_is_refused(w, tmp_path):
    d = tmp_path / "backup"
    shutil.copytree(w.out / "B/backup", d)
    pm = bytearray((d / "read1/progmem.bin").read_bytes())
    pm[0x20000] ^= 1
    for r in ("read1", "read2"):
        (d / r / "progmem.bin").write_bytes(pm)
    (d / "SHA256SUMS.txt").write_text(world.sha(bytes(pm)))
    rc, out = w.run("rollback", *w.files("B", "stock", "restore"), "--backup", d)
    assert rc == 1 and "[FAIL] radio B's backup holds exactly this stock firmware" in out


def test_connected_stops_on_an_unknown_or_unmatched_flash(w):
    w.radios["B"] = w.radios["B"][:0x30000] + b"\0" * 4096 + w.radios["B"][0x31000:]
    rc, out = _connected(w, "B")
    assert rc == 1 and "something this kit does not know" in out and "--write-app" not in out
    pm = (w.out / "B/backup/read1/progmem.bin").read_bytes()
    w.radios["B"] = b"\0" + pm[1:]
    rc, out = _connected(w, "B")
    assert rc == 1 and "[FAIL] program flash as read now" in out
    w.radios["B"] = pm


def test_the_way_back_to_fp2_must_be_the_real_one(w, tmp_path):
    w.flash("A", w.previous)
    p = tmp_path / "prev.bin"
    good = w.previous.read_bytes()
    for at in (1000, len(good) - 1):        # the application; the codec slot
        p.write_bytes(good[:at] + bytes([good[at] ^ 1]) + good[at + 1:])
        rc, out = _connected(w, "A", previous=p)
        assert rc == 1 and "NO-GO" in out and "--write-app" not in out, out
        rc, out = w.run("rehearse", *w.files("A", "merged", "upstream", "install-upstream", "trunking-kit"), "--previous", p)
        assert rc == 1 and "REHEARSAL FAIL" in out
    rc, out = w.run("app", "--image", w.previous)
    assert rc == 1 and "the FP2 image, the release before this one" in out


def test_other_install_tools_are_not_run(w, tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools/dm32-stubtool.py").write_text("raise SystemExit('must not run')\n")
    rc, out = w.run("rehearse", *w.files("B", "merged", "upstream", "install-upstream"), "--trunking-kit", tmp_path)
    assert rc == 1 and "not the ones this kit was rehearsed with" in out and "must not run" not in out


def test_the_fp2_kit_refuses_the_fp21_image(tmp_path, made):
    m = fp2.make_fixture(tmp_path, "fp2")
    zipfile.ZipFile(m[3]).extractall(tmp_path / "k")
    p = tmp_path / "fp21.bin"
    p.write_bytes(made[2] + b"x")
    rc, out = fp2._run(tmp_path / "k" / gen.ROOT, "app", "--image", p)
    assert rc == 1 and "not M17Link-FP2.bin" in out


if os.name == "nt":
    def test_the_new_launcher(ready):
        env = dict(os.environ, M17_NOPAUSE="1")
        p = fp2.subprocess.run(["cmd.exe", "/d", "/c", str(ready.kit / "7A_CHECK_CONNECTED.bat"), "--help"], capture_output=True, env=env, stdin=fp2.subprocess.DEVNULL)
        assert p.returncode == 0 and b"--progmem" in p.stdout, p.stdout + p.stderr
