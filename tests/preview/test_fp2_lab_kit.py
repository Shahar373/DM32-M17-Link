# SPDX-License-Identifier: MIT
"""The FP2 lab kit (HOST and SIMULATION, SYNTHETIC fixtures; no port, no radio): what the generator refuses, what the runner
accepts, and the install, resume and rollback rehearsal on RadioFoundry's own simulated radio. Needs the pinned tree."""
import hashlib
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import zipfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/preview"))
sys.path.insert(0, str(ROOT / "tools/fp2"))
import make_lab_kit as gen  # noqa: E402
import rc1_kit_fixtures as fx  # noqa: E402

RF = pathlib.Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr"))
PIN = next(l.split("=")[1].split()[0] for l in (ROOT / "firmware/upstream.lock").read_text().splitlines() if l.startswith("RF_PR_SHA="))
HAVE = (RF / ".git").exists() and subprocess.run(["git", "-C", str(RF), "cat-file", "-e", PIN + "^{commit}"], capture_output=True).returncode == 0
pytestmark = pytest.mark.skipif(not HAVE, reason="the pinned RadioFoundry tree is not here (firmware/scripts/fetch_radiofoundry.sh)")


def _build(d, seed=1, rel="fp2"):
    """a stand-in build of a release: every flag and function the generator looks for"""
    t = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%ct"], capture_output=True, text=True, check=True).stdout.strip()
    img = fx.build_dir(d, seed, 200_000, f"{PIN[:8]}-dirty  {t} fork Shahar373/DM32-M17-Link")
    rel = gen.RELEASES[rel]
    flags = {k: v for want, _ in rel["features"].values() for k, v in want.items()}
    (d / "flags").write_text((d / "flags").read_text().strip() + f' -DM17LINK_PROFILE_NAME=\\"{rel["profile"]}\\" '
                             + " ".join(f"-DCONFIG_{k}={v}" for k, v in flags.items()) + "\n")
    m = d / "rfoundry_dm32.map"
    m.write_text(m.read_text() + "".join(f" .text.{s}\n                0x03014000       0x40 build/synthetic/x.o\n"
                                         for _, syms in rel["features"].values() for s in syms))
    return img


def _gen(fix, out, rel="fp2"):
    return subprocess.run([sys.executable, str(ROOT / "tools/fp2/make_lab_kit.py"), "--build1", str(fix / "b1"), "--build2", str(fix / "b2"),
                           "--lean-dir", str(fix / "lean"), "--stack1", str(fix / "stack.txt"), "--build-log", str(fix / "build.log"),
                           "--rf-repo", str(RF), "--label", "SYNTHETIC", "--release", rel, "--out", str(out)], capture_output=True, encoding="utf-8", errors="replace")


def make_fixture(t, rel):
    """(folder, build folders, image, kit zip) of a SYNTHETIC release"""
    fix = t / "fix"
    img = _build(fix / "b1", 1, rel)
    _build(fix / "b2", 1, rel)
    _build(fix / "lean", 2)
    floors = json.loads((ROOT / "firmware/stack_floors.json").read_text())["floors"][gen.RELEASES[rel]["profile"]]
    (fix / "stack.txt").write_text("".join(f"  {k} ok   stack  9000  deepest  100  free  {v + 32}  (synthetic)\n" for k, v in floors.items()) + "stack check dm32: every task fits\n")
    (fix / "build.log").write_text("             RAM:      170000 B     211456 B     80.4%\n")
    z = t / "kit.zip"
    r = _gen(fix, z, rel)
    assert r.returncode == 0, r.stdout + r.stderr
    return t, fix, img, z


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return make_fixture(tmp_path_factory.mktemp("fp2"), "fp2")


@pytest.fixture
def kit(made, tmp_path):
    d = tmp_path / "תיקייה עם רווח"
    d.mkdir()
    zipfile.ZipFile(made[3]).extractall(d)
    return d / gen.ROOT


@pytest.fixture
def owner(made, tmp_path):
    """SYNTHETIC owner's files: backup, R1 file, merged image"""
    b = tmp_path / "backup"
    pm = fx.backup(b)
    (tmp_path / "app_from_dump.bin").write_bytes(pm[0xC000:])
    (tmp_path / "merged.bin").write_bytes(fx.merged(made[2]))
    return tmp_path, pm


def _run(kit, *args):
    p = subprocess.run([sys.executable, "-I", str(kit / "fp2_kit.py")] + [str(a) for a in args], capture_output=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr


def _runner(kit):
    spec = importlib.util.spec_from_file_location("fp2_kit_under_test", kit / "fp2_kit.py")
    k = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k)
    return k


def test_contents(made):
    z = zipfile.ZipFile(made[3])
    names = [n[len(gen.ROOT) + 1:] for n in z.namelist()]
    assert {"M17Link-FP2.bin", "SHA256SUMS.txt", "BUILD_MANIFEST.json", *gen.DOC_FILES} <= set(names)
    assert [n for n in names if n.endswith((".bin", ".elf", ".hex"))] == ["M17Link-FP2.bin"]
    assert not [n for n in names if "stubtool" in n], "no flashing tool in the kit"
    man = json.loads(z.read(gen.ROOT + "/BUILD_MANIFEST.json"))
    assert man["image"]["sha256"] == hashlib.sha256(made[2]).hexdigest() and man["label"] == "SYNTHETIC"
    src = z.read(gen.ROOT + "/fp2_kit.py").decode()
    assert "import serial" not in src and "pyserial" not in src


@pytest.mark.parametrize("what,change,text", [
    ("builds differ", lambda f: (f / "b2/rfoundry_dm32.bin").write_bytes((f / "b2/rfoundry_dm32.bin").read_bytes()[:-1] + b"\x55"), "builds differ"),
    ("another commit", lambda f: (f / "b1/version").write_text("56417e3e-dirty 1 fork Shahar373/DM32-M17-Link\n"), "build identity"),
    ("DATA ONLY on", lambda f: (f / "b1/flags").write_text((f / "b1/flags").read_text().strip() + " -DCONFIG_M17LINK_DATAONLY=1\n"), "DATAONLY is on"),
    ("DATA ONLY linked", lambda f: (f / "b1/rfoundry_dm32.map").write_text((f / "b1/rfoundry_dm32.map").read_text() + " .text.aplm_rx_put\n"), "linked"),
    ("a capability off", lambda f: (f / "b1/flags").write_text((f / "b1/flags").read_text().strip() + " -DCONFIG_M17LINK_RELIABLE=0\n"), "reliable"),
    ("a task below its floor", lambda f: (f / "stack.txt").write_text((f / "stack.txt").read_text().replace("free  640", "free  600")), "stack gate"),
])
def test_generator_refuses(made, tmp_path, what, change, text):
    fix = tmp_path / "fix"
    shutil.copytree(made[1], fix)
    change(fix)
    r = _gen(fix, tmp_path / "x.zip")
    assert r.returncode != 0 and text in r.stdout + r.stderr and not (tmp_path / "x.zip").exists(), (what, r.stdout + r.stderr)


def test_verify_and_app(kit):
    rc, out = _run(kit, "verify")
    assert rc == 0 and "KIT PASS" in out, out
    rc, out = _run(kit, "app")
    assert rc == 0 and "APP PASS" in out and "NOT SUPPORTED BY DESIGN" in out and "GENUINE FAILURE" not in out, out
    rc, out = _run(kit, "verify")
    assert rc == 0, "the reports in work/ do not spoil the kit"
    (kit / "extra.bin").write_bytes(b"x")
    assert _run(kit, "verify")[0] == 1
    (kit / "extra.bin").unlink()
    p = kit / "M17Link-FP2.bin"
    p.write_bytes(p.read_bytes()[:-1] + b"\x01")
    assert _run(kit, "verify")[0] == 1 and _run(kit, "app")[0] == 1


def test_other_images_are_named_and_refused(kit, made, owner):
    t, pm = owner
    img = made[2]
    cases = {"merged.bin": "a MERGED image", "pm.bin": "a whole program-flash read", "stock.bin": "a stock-format", "old.bin": "another RadioFoundry image",
             "junk.bin": "not a firmware image", "empty.bin": "an empty file"}
    (t / "pm.bin").write_bytes(pm)
    (t / "stock.bin").write_bytes(b"BFUV32-V2" + bytes(1000))
    (t / "old.bin").write_bytes(img[:4] + bytes(1000))
    (t / "junk.bin").write_bytes(b"junk" * 100)
    (t / "empty.bin").write_bytes(b"")
    for name, text in cases.items():
        rc, out = _run(kit, "app", "--image", t / name)
        assert rc == 1 and text in out and "preflight output" not in out, (name, out)
    # the application-only image where the merged one belongs
    rc, out = _run(kit, "merged", "--merged", kit / "M17Link-FP2.bin", "--backup", t / "backup")
    assert rc == 1 and "[FAIL] it is a merged image" in out


def test_merge_needs_the_recorded_stock_file(kit, tmp_path):
    s = tmp_path / "s.bin"
    s.write_bytes(b"BFUV32-V2" + bytes(873964 - 9))
    out_p = tmp_path / "out/m.bin"
    rc, out = _run(kit, "merge", "--stock", s, "--out", out_p)
    assert rc == 1 and "nothing was written" in out and not out_p.exists()


def test_synthetic_codec_and_stock_are_no_go(kit, owner):
    t, _ = owner
    rc, out = _run(kit, "merged", "--merged", t / "merged.bin", "--backup", t / "backup")
    assert rc == 1 and "RESULT: NO-GO" in out and "GENUINE FAILURE, codec" in out and "GENUINE FAILURE, recovery" in out, out
    rc, out = _run(kit, "ready", "--merged", t / "merged.bin", "--backup", t / "backup", "--restore", t / "app_from_dump.bin", "--upstream", RF)
    assert rc == 1 and "RESULT: NO-GO" in out and "--write-app" not in out, "no command is printed on a NO-GO"


def test_judge_excuses_only_the_designed_absence(kit):
    k = _runner(kit)
    _run(kit, "app")
    rep = kit / "work/pf-fp2-app.json"
    good, man = json.loads(rep.read_text()), k.manifest()
    assert k.judge(str(rep), man)
    for extra in ({"area": "backup", "status": "SKIP", "check": "y", "required": True}, {"area": "profile", "status": "FAIL", "check": "TX guard", "required": True}):
        rep.write_text(json.dumps(dict(good, items=good["items"] + [extra])))
        assert not k.judge(str(rep), man)
    rep.write_text(json.dumps(good).replace("MDNS", "MDNS, GPS"))
    assert not k.judge(str(rep), man), "a feature missing beyond Lean's list"


def test_child_tools_write_utf8_whatever_the_code_page(kit, tmp_path):
    """found on Windows CI: -I ignores PYTHONIOENCODING, and a Hebrew path stopped the preflight on a cp1252 console"""
    k = _runner(kit)
    t = tmp_path / "t.py"
    t.write_text("import sys\nprint(sys.flags.utf8_mode, sys.stdout.encoding.lower(), '\\u05e9')\n")
    assert k.run([str(t)]) == (0, "1 utf-8 \u05e9" + os.linesep)


def test_rollback_files(kit, owner):
    t, pm = owner
    args = ["rollback", "--backup", t / "backup", "--restore", t / "app_from_dump.bin"]
    assert _run(kit, *args)[0] == 0
    (t / "app_from_dump.bin").write_bytes(pm[0xC000:-1] + bytes([pm[-1] ^ 1]))
    assert _run(kit, *args)[0] == 1
    (t / "app_from_dump.bin").unlink()
    assert _run(kit, *args)[0] == 1
    (t / "app_from_dump.bin").write_bytes(pm[0xC000:])
    (t / "backup/read2/progmem.bin").write_bytes(pm[:-1] + bytes([pm[-1] ^ 1]))
    assert _run(kit, *args)[0] == 1


def test_rehearsal_on_the_simulated_radio(kit, owner, tmp_path):
    t, _ = owner
    rc, out = _run(kit, "rehearse", "--merged", t / "merged.bin", "--backup", t / "backup", "--upstream", RF)
    assert rc == 0 and out.count("[PASS] rollback from") == 2 and "bootloader identical" in out and "REHEARSAL PASS (SIMULATION" in out, out
    other = tmp_path / "rf/stub"
    other.mkdir(parents=True)
    (other / "stubtool.py").write_text("raise SystemExit('must not run')\n")
    rc, out = _run(kit, "rehearse", "--merged", t / "merged.bin", "--backup", t / "backup", "--upstream", tmp_path / "rf")
    assert rc == 1 and "must not run" not in out


def test_rehearsal_catches_a_bad_write(kit, owner):
    """the rehearsal is not blind: a write path that misses a sector, or touches the bootloader, fails it"""
    t, pm = owner
    k = _runner(kit)
    spec = importlib.util.spec_from_file_location("st_bad", RF / "stub/stubtool.py")
    st = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(st)
    m, real = (t / "merged.bin").read_bytes(), k.sim_write
    assert k.rehearse(st, pm, m, pm[0xC000:])
    for at in (0x0100, 0xE8000):
        def bad(*a, **kw):
            f, s, o, d = real(*a, **kw)
            p = bytearray(f["progmem"])
            p[at] ^= 1
            return dict(f, progmem=bytes(p)), s, o, d
        k.sim_write = bad
        assert not k.rehearse(st, pm, m, pm[0xC000:])


def test_restored(kit, owner):
    t, pm = owner
    (t / "rb.bin").write_bytes(pm)
    assert _run(kit, "restored", "--readback", t / "rb.bin", "--backup", t / "backup")[0] == 0
    (t / "rb.bin").write_bytes(b"\0" + pm[1:])
    rc, out = _run(kit, "restored", "--readback", t / "rb.bin", "--backup", t / "backup")
    assert rc == 1 and "BOOTLOADER" in out


if os.name == "nt":
    def test_launchers(kit):
        """the operator's .bat files, from a path with a space and Hebrew letters"""
        env = dict(os.environ, M17_NOPAUSE="1")
        for bat, text in (("1_VERIFY_KIT.bat", "KIT PASS"), ("2_CHECK_APP.bat", "APP PASS")):
            p = subprocess.run(["cmd.exe", "/d", "/c", str(kit / bat)], capture_output=True, env=env, stdin=subprocess.DEVNULL)
            assert p.returncode == 0 and text in p.stdout.decode("ascii", "replace"), p.stdout + p.stderr
        assert len(list(kit.glob("*.bat"))) == 9
