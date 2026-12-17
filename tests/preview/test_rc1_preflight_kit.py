# SPDX-License-Identifier: MIT
"""The RC1 offline preflight kit (HOST, SYNTHETIC fixtures): the generator refuses what it cannot tie to the build,
the kit checks itself, stage A (application image) and stage B (merged image) are judged separately, and no check
of the preflight is relaxed. Needs the pinned RadioFoundry tree (firmware/_work/pr) for the codec tool."""
import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys
import zipfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/preview"))
import rc1_kit_fixtures as fx  # noqa: E402

GEN = ROOT / "tools/phase27a/make_preflight_kit.py"
RF = ROOT / "firmware/_work/pr"
KITNAME = "M17Link-RC1-Offline-Preflight-Kit"


def _rf_pin():
    """the RadioFoundry pin of the RC1 source commit, or None in a checkout without that commit"""
    ev = json.loads(fx.evidence_path().read_text(encoding="utf-8"))
    lock = subprocess.run(["git", "-C", str(ROOT), "show", f"{ev['source']['commit']}:firmware/upstream.lock"],
                          capture_output=True, text=True).stdout
    return next((l.split("=", 1)[1].split()[0] for l in lock.splitlines() if l.startswith("RF_PR_SHA=")), None)


def _have_rf():
    pin = _rf_pin()
    return bool(pin) and (RF / ".git").exists() and subprocess.run(
        ["git", "-C", str(RF), "cat-file", "-e", pin + "^{commit}"], capture_output=True).returncode == 0


needs_rf = pytest.mark.skipif(not _have_rf(), reason="the RC1 source commit or the pinned RadioFoundry tree is not "
                              "in this checkout (git fetch the commit; firmware/scripts/fetch_radiofoundry.sh)")


def _gen(fix, out, extra=()):
    return subprocess.run([sys.executable, str(GEN), "--evidence", str(fix / "evidence.json"),
                           "--preview-dir", str(fix / "preview"), "--lean-dir", str(fix / "lean"),
                           "--rf-repo", str(RF), "--label", "SYNTHETIC", "--out", str(out)] + list(extra),
                          capture_output=True, text=True)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not _have_rf():
        pytest.skip("pinned RadioFoundry tree not fetched")
    t = tmp_path_factory.mktemp("kit")
    fix, img, ev = fx.make(t / "fix")
    z = t / f"{KITNAME}.zip"
    r = _gen(fix, z)
    assert r.returncode == 0, r.stdout + r.stderr
    return t, fix, img, ev, z


def _extract(built, sub):
    t, _, img, ev, z = built
    dest = t / sub / "תיקייה עם רווח"
    dest.mkdir(parents=True)
    zipfile.ZipFile(z).extractall(dest)
    kit = dest / KITNAME
    (kit / ev["image"]["file_name"]).write_bytes(img)
    return kit


def _run(kit, *args):
    p = subprocess.run([sys.executable, "-I", str(kit / "rc1_preflight_kit.py")] + list(args),
                       capture_output=True, text=True, cwd=str(kit.parent))
    return p.returncode, p.stdout + p.stderr


@needs_rf
def test_kit_contents_sources_and_no_image(built):
    t, fix, img, ev, z = built
    names = zipfile.ZipFile(z).namelist()
    assert all(n.startswith(KITNAME + "/") for n in names)
    assert not [n for n in names if n.lower().endswith((".bin", ".elf", ".hex"))], "no image or codec bytes in the kit"
    man = json.loads(zipfile.ZipFile(z).read(f"{KITNAME}/KIT_MANIFEST.json"))
    assert man["label"] == "SYNTHETIC" and man["rc1_image"]["included"] is False
    assert man["flashing_tool_included"] is False and man["public_release"] is False
    src = {f["path"]: f["source"] for f in man["files"]}
    assert src["firmware/rfoundry_dm32.map"]["same_folder_image_sha256"] == hashlib.sha256(img).hexdigest()
    assert src["m17link/tools/preflight/m17link_preflight.py"]["commit"] == ev["source"]["commit"]
    assert src["radiofoundry/tools/hrc7000_codec.py"]["commit"] == _rf_pin()
    sums = zipfile.ZipFile(z).read(f"{KITNAME}/SHA256SUMS.txt").decode().splitlines()
    for line in sums:
        h, n = line.split("  ", 1)
        assert hashlib.sha256(zipfile.ZipFile(z).read(f"{KITNAME}/{n}")).hexdigest() == h, n
    # the preflight in the kit is the one of the RC1 commit, byte for byte
    git = subprocess.run(["git", "-C", str(ROOT), "show", f"{ev['source']['commit']}:tools/preflight/m17link_preflight.py"],
                         capture_output=True).stdout
    assert zipfile.ZipFile(z).read(f"{KITNAME}/m17link/tools/preflight/m17link_preflight.py") == git


@needs_rf
def test_generator_refuses_what_it_cannot_tie_to_the_build(built, tmp_path):
    _, fix, img, ev, _ = built
    import shutil
    bad = tmp_path / "fix"
    shutil.copytree(fix, bad)
    # 1. an image that is not the evidence's
    (bad / "preview/rfoundry_dm32.bin").write_bytes(img[:-1] + bytes([img[-1] ^ 1]))
    r = _gen(bad, tmp_path / "a.zip")
    assert r.returncode != 0 and "is not the evidence's" in r.stdout + r.stderr and not (tmp_path / "a.zip").exists()
    (bad / "preview/rfoundry_dm32.bin").write_bytes(img)
    # 2. a map of another build (different image size)
    m = (bad / "preview/rfoundry_dm32.map").read_text()
    (bad / "preview/rfoundry_dm32.map").write_text(m.replace(f"0x{0x0300C000 + len(img):08x}", f"0x{0x0300C000 + len(img) + 4:08x}"))
    r = _gen(bad, tmp_path / "b.zip")
    assert r.returncode != 0 and "__image_end" in r.stdout + r.stderr and not (tmp_path / "b.zip").exists()
    shutil.copy(fix / "preview/rfoundry_dm32.map", bad / "preview/rfoundry_dm32.map")
    # 3. a Lean built with another identity (another commit time)
    v = (bad / "lean/version").read_text()
    (bad / "lean/version").write_text(v.replace(str(ev["source"]["commit_time_unix"]), "1700000000"))
    r = _gen(bad, tmp_path / "c.zip")
    assert r.returncode != 0 and "build identity" in r.stdout + r.stderr and not (tmp_path / "c.zip").exists()


@needs_rf
def test_stage_a_pass_and_wrong_image_stops(built):
    kit = _extract(built, "a")
    rc, out = _run(kit, "verify")
    assert rc == 0 and "RESULT: KIT PASS" in out and "SYNTHETIC" in out
    rc, out = _run(kit, "app")
    assert rc == 0, out
    assert "RESULT: NO-GO (release files only" in out, "the preflight's own verdict is shown unchanged"
    assert "required features missing: DMR_IP_GATEWAY" in out and "RESULT: APP PASS" in out
    name = json.loads((kit / "evidence/FINAL_BUILD_EVIDENCE.json").read_text())["image"]["file_name"]
    b = bytearray((kit / name).read_bytes())
    b[100] ^= 1
    (kit / name).write_bytes(bytes(b))
    rc, out = _run(kit, "app")
    assert rc == 1 and "not the verified RC1 application image" in out and "M17Link preflight" not in out


@needs_rf
def test_other_profile_failures_are_not_excused(built, tmp_path):
    """the Lean exception covers only the network list: a preview whose TX guard proof fails is refused by the
    generator, and the runner's verdict turns any other FAIL or required SKIP into a FAIL"""
    import shutil
    _, fix, _, _, _ = built
    bad = tmp_path / "fix"
    shutil.copytree(fix, bad)
    m = bad / "preview/rfoundry_dm32.map"
    m.write_text(m.read_text().replace(".text.m17link_tx_menu_hold", ".text.something_else"))
    r = _gen(bad, tmp_path / "x.zip")
    assert r.returncode != 0 and "check_preview_preflight" in r.stdout + r.stderr and not (tmp_path / "x.zip").exists()
    kit = _extract(built, "b")
    rc, out = _run(kit, "app")
    assert rc == 0
    spec = importlib.util.spec_from_file_location("kitrunner", kit / "rc1_preflight_kit.py")
    kr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kr)
    rep = kit / "work/pf-rc1-app.json"
    good = json.loads(rep.read_text())
    assert kr.judge(str(rep), "OK", "BAD") == 0
    for extra in ({"area": "identity", "status": "FAIL", "check": "x", "required": True},
                  {"area": "backup", "status": "SKIP", "check": "y", "required": True},
                  {"area": "profile", "status": "FAIL", "check": "TX guard linked: missing z", "required": True}):
        rep.write_text(json.dumps(dict(good, items=good["items"] + [extra])))
        assert kr.judge(str(rep), "OK", "BAD") == 1, extra
    rep.write_text(json.dumps(good))
    assert kr.judge(str(rep), "OK", "BAD", need_areas=("codec",)) == 1, "a stage that needs codec PASS lines"


@needs_rf
def test_tampered_kit_file_stops(built):
    kit = _extract(built, "c")
    p = kit / "reference/pf-m17link-lean.json"
    p.write_text(p.read_text().replace("MDNS", "MDNX"))
    rc, out = _run(kit, "verify")
    assert rc == 1 and "KIT FAIL" in out and "reference/pf-m17link-lean.json" in out
    rc, out = _run(kit, "app")
    assert rc == 1 and "M17Link preflight" not in out


@needs_rf
def test_stage_b_synthetic_is_no_go_and_names_the_codec(built, tmp_path):
    """SYNTHETIC backup, stock and merged image: the merged layout is checked against the verified application
    image, and the codec, backup and stock checks fail as they must (no real NRF-049 bytes here)."""
    kit = _extract(built, "d")
    _, _, img, ev, _ = built
    bdir = tmp_path / "backup"
    fx.backup(bdir)
    stock = tmp_path / "stock.bin"
    stock.write_bytes(b"BFUV32-V2" + bytes(873964 - 9))
    mg = tmp_path / "merged.bin"
    mg.write_bytes(fx.merged(img))
    rc, out = _run(kit, "merged", "--merged", str(mg), "--backup", str(bdir), "--stock", str(stock))
    assert rc == 1 and "RESULT: NO-GO - stop" in out
    assert "[PASS] its first 200,000 bytes are the verified RC1 application image" in out
    assert "[PASS] 0xFF padding" in out
    assert "merged image: stock codec code at slot 0xE8000 is the NRF-049 one" in out
    assert "[PASS] calibration exactly one calibration page, at 0x0B3000" in " ".join(out.split())
    # an application part that is not the verified image
    bad = bytearray(mg.read_bytes())
    bad[10] ^= 1
    mg.write_bytes(bytes(bad))
    rc, out = _run(kit, "merged", "--merged", str(mg), "--backup", str(bdir), "--stock", str(stock))
    assert rc == 1 and "[FAIL] its first 200,000 bytes are the verified RC1 application image" in out
    # the merge command refuses a stock file that is not the recorded NRF-049 one, and writes nothing
    out_p = tmp_path / "out" / "m.bin"
    rc, out = _run(kit, "merge", "--stock", str(stock), "--out", str(out_p))
    assert rc == 1 and "not the DM32.NRF.01.049 file" in out and not out_p.exists()


@needs_rf
def test_readback_file_check_synthetic(built, tmp_path):
    kit = _extract(built, "e")
    _, _, img, _, _ = built
    bdir = tmp_path / "backup"
    pm = fx.backup(bdir)
    m = fx.merged(img)
    (tmp_path / "merged.bin").write_bytes(m)
    rb = pm[:0xC000] + m + b"\xff" * ((1 << 20) - 0xC000 - len(m))
    (tmp_path / "rb.bin").write_bytes(rb)
    args = ["readback", "--merged", str(tmp_path / "merged.bin"), "--readback", str(tmp_path / "rb.bin"),
            "--backup", str(bdir), "--stock", str(tmp_path / "none.bin")]
    rc, out = _run(kit, *args)
    assert "[PASS] readback    bootloader 0x0000-0xBFFF unchanged from the backup" in out
    assert "[PASS] readback    program flash from 0xC000 equals the merged image" in out
    assert rc == 1 and "READBACK FAIL" in out, "synthetic codec bytes can never give a PASS"
    bad = bytearray(rb)
    bad[0x100] ^= 1
    (tmp_path / "rb.bin").write_bytes(bytes(bad))
    rc, out = _run(kit, *args)
    assert "[FAIL] readback    bootloader 0x0000-0xBFFF unchanged from the backup" in out and rc == 1


@needs_rf
def test_pinned_codec_tool_layout_and_expected_merged_size(built):
    """the pinned tool's merge puts the application, 0xFF, then the slot at +0xDC000; with the public NRF-049 codec
    map the slot is 95,748 bytes, so a merged RC1 image is 996,868 bytes (as Phase 12.1's was)"""
    kit = _extract(built, "f")
    tool = kit / "radiofoundry/tools/hrc7000_codec.py"
    spec = importlib.util.spec_from_file_location("hrc7000_codec_kit", tool)
    hc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hc)
    prof = hc.PROFILES["aff6b4dc09dcce45847173defba26e94157cc628af86826e21e5af227bdc52dd"]
    real = hc.codecmap.load_maps()["dm32-nrf-049"]
    n_rel = len(hc.codecmap.relocations(real))
    slot = 128 + ((prof["code"][1] + 3) & ~3) + ((prof["tables"][1] + 3) & ~3) + 4 * n_rel
    assert slot == 95_748 and 0xDC000 + slot == 996_868
    # a synthetic codec through the real merge(): layout only, no codec bytes of any radio
    _, _, img, _, _ = built
    import random
    rnd = random.Random(5)
    code = bytearray(rnd.getrandbits(8) for _ in range(prof["code"][1]))
    code[:8] = b"\0" * 8
    tables = bytes(rnd.getrandbits(8) for _ in range(prof["tables"][1]))
    maps = hc.synthetic_map(prof, bytes(code))
    try:
        merged = hc.merge(img, prof, bytes(code), tables, maps)
    except hc.ExtractError as e:          # the synthetic code may not satisfy the tool's own checks
        pytest.skip(f"synthetic codec refused by the pinned tool: {e}")
    assert merged[:len(img)] == img and merged[len(img):0xDC000] == b"\xff" * (0xDC000 - len(img))
    assert merged[0xDC000:0xDC004] != b"\xff\xff\xff\xff"
