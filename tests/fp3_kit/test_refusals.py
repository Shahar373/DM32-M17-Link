# SPDX-License-Identifier: MIT
"""What must stop the FP3 kit (SIMULATION, SYNTHETIC): the wrong radio, a copied backup, unknown hardware, an old image, a changed file."""
import hashlib
import json
import os
import re
import shutil

import pytest
import simulate


@pytest.fixture(scope="module")
def base(kit_zip, rf, tmp_path_factory):
    """both radios identified and prepared; A holds FP2, B its stock firmware"""
    w = simulate.World(kit_zip, tmp_path_factory.mktemp("w") / "w", rf)
    for n in "AB":
        for what in ("read1", "read2"):
            assert w.read(n, what)[0] == 0
    for cmd in ("identify", "prepare"):
        for n in "AB":
            rc, out = w.run(cmd, n)
            assert rc == 0, out
    w.put("A", w.fp2)
    return w


@pytest.fixture
def w(base):
    """the shared world; what a test changes under the radios' folders is put back"""
    small = {p: p.read_bytes() for n in "AB" for p in base.root(n).rglob("*") if p.is_file() and "RadioFoundry" not in str(p) and p.stat().st_size <= 1 << 20}
    dirs = {n: {p for p in base.root(n).rglob("*") if "RadioFoundry" not in str(p)} for n in "AB"}
    big = {p: p.stat().st_mtime_ns for n in "AB" for p in base.root(n).rglob("q128.bin")}
    yield base
    for n in "AB":
        for p in sorted(set(base.root(n).rglob("*")) - dirs[n], reverse=True):
            if "RadioFoundry" not in str(p):
                p.unlink() if p.is_file() else p.rmdir()
    for p, b in small.items():
        if not p.is_file() or p.read_bytes() != b:
            p.write_bytes(b)
    assert all(p.stat().st_mtime_ns == t for p, t in big.items()), "a test must not change the large files"


def fails(res, text):
    rc, out = res
    assert rc != 0 and text in out, out
    assert "--write-app" not in out, "no install command after a refusal"
    return out


@pytest.mark.parametrize("named,there", ["BA", "AB"])
def test_wrong_radio_on_the_cable(w, named, there):
    """The two have different chips and calibration addresses: at the named radio's address the other one has no page at all."""
    mine, other = w.root(named) / "on_cable", w.root(there) / "on_cable"
    for m in ("progmem.bin", "q128.bin", "chips.json"):
        (mine / m).rename(mine / (m + ".aside"))
        os.link(other / m, mine / m)
    try:
        assert w.read(named, "now")[0] == 0
    finally:
        for m in ("progmem.bin", "q128.bin", "chips.json"):
            (mine / m).unlink()
            (mine / (m + ".aside")).rename(mine / m)
    fails(w.run("connected", named), f"it is radio {there}: take it off the cable")


def test_radio_a_connected_holds_fp2(w):
    assert w.read("A", "now")[0] == 0
    rc, out = w.run("connected", "A")
    assert rc == 0 and "the radio holds FP2, commit 4720bd3" in out and "SIMULATION PASS" in out and "--write-app" not in out, out


def test_fp2_file_that_is_not_the_radios(w):
    p = w.root("A") / "m17link/M17Link-FP2_codec.bin"
    p.write_bytes(p.read_bytes()[:-1] + b"\x55")
    assert w.read("A", "now")[0] == 0
    fails(w.run("connected", "A"), "NO-GO")
    fails(w.run("ready", "A"), "protected files changed or missing: m17link/M17Link-FP2_codec.bin")


def test_unknown_content_and_changed_bootloader(w):
    p = w.flash("B")
    good = p.read_bytes()
    p.write_bytes(good[:0x30000] + bytes(4096) + good[0x31000:])
    assert w.read("B", "now")[0] == 0
    fails(w.run("connected", "B"), "something this kit does not know")
    shutil.rmtree(w.root("B") / "fp3/reads")
    p.write_bytes(bytes([good[0] ^ 1]) + good[1:])
    assert w.read("B", "now")[0] == 0
    fails(w.run("connected", "B"), "[FAIL] the whole program flash was read, and the bootloader")


def test_other_chip_and_old_read(w):
    c = w.root("B") / "on_cable/chips.json"
    c.write_text(json.dumps({"progmem": "c84014", "q128": "684018"}))
    assert w.read("B", "now")[0] == 0
    fails(w.run("connected", "B"), "[FAIL] the same flash chips")
    rec = next((w.root("B") / "fp3/reads").glob("now-*/read.json"))
    d = json.loads(rec.read_text(encoding="utf-8"))
    rec.write_text(json.dumps(dict(d, finished="2026-01-01T00:00:00.000000Z")), encoding="utf-8")
    fails(w.run("connected", "B"), "[FAIL] it is less than 12 hours old")


def test_a_backup_of_the_other_radio(w, tmp_path):
    fake = tmp_path / "dm32-b"              # radio A's backup copied and called B's
    fake.mkdir()
    shutil.copytree(w.root("A") / "backup", fake / "backup")
    shutil.copy(w.root("A") / "SIMULATED_RADIO.txt", fake)
    fails(w.run("identify", "B", "--root", fake), "[FAIL] the calibration differs from radio A's backup")
    fails(w.run("identify", "B", "--root", w.root("A")), "two separate folders")
    fails(w.run("identify", "B", "--other-root", tmp_path / "none"), "cannot be ruled out")
    # B's record keeps another backup out, even when radio A's is not at hand to compare with
    shutil.copytree(w.root("B") / "fp3", fake / "fp3")
    fails(w.run("prepare", "B", "--root", fake), "FAIL")


def _backup(w, t, q=None, pm=None, chip=None, only=None):
    d = t / "dm32-b"
    shutil.copytree(w.root("B") / "backup", d / "backup")
    (d / "backup/SHA256SUMS.txt").unlink()
    (d / "backup/cal_page.bin").unlink()
    shutil.copy(w.root("B") / "SIMULATED_RADIO.txt", d)
    for r in ("read1", "read2"):
        for name, f in (("q128", q), ("progmem", pm)):
            if f and only in (None, r):
                p = d / "backup" / r / (name + ".bin")
                b = bytearray(p.read_bytes())
                f(b)
                p.write_bytes(b)
        if chip:
            p = d / "backup" / r / "read.json"
            p.write_text(p.read_text(encoding="utf-8").replace("JEDEC ef4018", "JEDEC " + chip), encoding="utf-8")
    return d


def two_pages(b):
    b[0x5000:0x6000] = b[0xA7000:0xA8000]


def no_page(b):
    b[0xA7FFF] = 0xFF


def bad_header(b):
    b[0xA7000] ^= 1


def mirrored(b):
    b[len(b) // 2:] = b[:len(b) // 2]


def one_byte(b):
    b[0x20000] ^= 1


def not_stock(b):
    b[0xC000:0xC004] = bytes.fromhex("80c02070")


def other_codec(b):
    b[0xC7914 + 5000] ^= 1


@pytest.mark.parametrize("kw,text", [
    ({"q": one_byte, "only": "read2"}, "[FAIL] data flash: two reads"), ({"pm": one_byte, "only": "read2"}, "[FAIL] program flash: two reads"),
    ({"q": mirrored}, "[FAIL] data flash: not blank"), ({"q": two_pages}, "[FAIL] exactly one calibration page: 0x005000, 0x0A7000"),
    ({"q": no_page}, "none found"), ({"q": bad_header}, "[FAIL] calibration page at 0x0A7000"), ({"chip": "0b4018"}, "[FAIL] data flash chip 0b4018"),
    ({"pm": not_stock}, "not the maker's firmware"), ({"pm": other_codec}, "stock codec NOT recognised")])
def test_a_backup_that_cannot_be_trusted(w, tmp_path, kw, text):
    d = _backup(w, tmp_path, **kw)
    fails(w.run("identify", "B", "--root", d), text)
    assert not (d / "fp3/device.json").exists(), "nothing is recorded for a radio that was not identified"


def test_one_read_copied_is_not_two(w, tmp_path):
    d = _backup(w, tmp_path)
    shutil.copy(d / "backup/read1/read.json", d / "backup/read2/read.json")
    fails(w.run("identify", "B", "--root", d), "[FAIL] read2 was started after read1 had ended")
    (d / "backup/read2/read.json").unlink()
    fails(w.run("identify", "B", "--root", d), "a copied file is not a second read")


def test_changed_backup_after_identification(w):
    s = w.root("B") / "backup/SHA256SUMS.txt"
    s.write_text(s.read_text().replace("  read2/progmem.bin", "  x"))
    fails(w.run("ready", "B"), "SHA256SUMS.txt does not match: read2/progmem.bin")


def test_the_codec_must_be_this_radios(w):
    m = w.merged("B")
    b = m.read_bytes()
    m.write_bytes(b[:-1] + bytes([b[-1] ^ 1]))
    fails(w.run("ready", "B"), "[FAIL] the codec is radio B's own")
    m.write_bytes(b)
    j = m.with_name(m.name + ".json")
    j.write_text(json.dumps(dict(json.loads(j.read_text(encoding="utf-8")), radio="A")), encoding="utf-8")
    fails(w.run("ready", "B"), "[FAIL] the merged image was made for radio B")


def test_readback_finds_one_wrong_byte(w):
    assert w.read("B", "now")[0] == 0
    w.put("B", w.merged("B").read_bytes())
    p = w.flash("B")
    b = bytearray(p.read_bytes())
    b[0xFFFFF] ^= 1                         # after the image, where the older check only reported
    p.write_bytes(b)
    assert w.read("B", "after")[0] == 0
    fails(w.run("readback", "B"), "1 sectors differ, the first at 0x0FF000")
    fails(w.run("restored", "B"), "no finished 'restored' read")


def test_readback_needs_a_read_from_after_the_install(w):
    assert w.read("B", "after")[0] == 0
    assert w.read("B", "now")[0] == 0
    fails(w.run("readback", "B"), "[FAIL] it was made after the 'now' read")


def test_nothing_is_overwritten(w):
    fails(w.read("B", "read1"), "nothing is overwritten")
    before = w.merged("B").read_bytes()
    assert w.run("prepare", "B")[0] == 0 and w.merged("B").read_bytes() == before


def test_read_is_read_only_and_confirmed(w):
    rc, out = w.run("read", "B", "--what", "now", "--port", "COM9")
    assert rc == 0 and "Nothing was started" in out
    cmd = next(x for x in out.splitlines() if "stubtool.py" in x)
    assert set(re.findall(r"--[a-z0-9-]+", cmd)) == {"--board", "--slow-cable", "--probe", "--progmem", "--q128", "--q128-range"}
    fails(w.run("read", "B", "--what", "now", "--port", "COM9", "--run", stdin="READ A\n"), "not confirmed")
    fails(w.run("read", "B", "--what", "now", "--port", "COM9 --write-app x"), "must look like COM4")
    t = w.root("B") / "RadioFoundry/stub/stubtool.py"
    good = t.read_bytes()
    try:
        t.write_bytes(b"raise SystemExit('must not run')\n")
        out = fails(w.read("B", "now"), "not the tool that this kit was checked with")
        assert "must not run" not in out
    finally:
        t.write_bytes(good)


@pytest.mark.parametrize("folder,name", [("RadioFoundry", "tools/rfoundry/rfoundry/protect.py"), ("RadioFoundry", "tools/rfoundry/rfoundry/registry.json"),
                                         ("RadioFoundry", "boards/dm32/board.toml"), ("RadioFoundry-m17", "tools/rfoundry/rfoundry/boards.py")])
def test_what_the_tool_loads_is_compared_too(w, folder, name):
    """KIT-02: stubtool.py is pinned, and takes the protected flash regions and the radio's data from files beside it."""
    p = w.root("B") / folder / name
    good = p.read_bytes()
    assert w.read("B", "now")[0] == 0
    try:
        lf = good.replace(b"\r\n", b"\n")                      # git on Windows may have written CRLF already
        p.write_bytes(lf.replace(b"\n", b"\r\n") if lf == good else lf)       # the other line ends are the same revision
        rc, out = w.run("rehearse", "B")
        assert rc == 0, out
        p.write_bytes(good + b"\n")
        for cmd in ("rehearse", "ready", "connected"):
            out = fails(w.run(cmd, "B"), f"{folder}: not the files of revision")
            assert name in out and "--write-app" not in out
        if folder == "RadioFoundry":
            assert "nothing was started" in fails(w.read("B", "now"), "not the files of revision")
        p.unlink()
        fails(w.run("ready", "B"), "not the files of revision")
    finally:
        p.write_bytes(good)


def test_an_earlier_build_of_the_same_kind_is_known(w):
    """KIT-03: a repaired build follows. The earlier one stays beside it, is recognised on the radio, and is a way back."""
    old = w.merged("B")
    first = old.with_name("M17Link-FP3-RX-1111111-MERGED-RADIO-B.bin")
    m = bytearray(old.read_bytes())
    m[200] ^= 1
    rec = dict(json.loads(old.with_name(old.name + ".json").read_text(encoding="utf-8")), sha256=hashlib.sha256(m).hexdigest())
    first.write_bytes(m)
    first.with_name(first.name + ".json").write_text(json.dumps(rec), encoding="utf-8")
    assert w.run("prepare", "B")[0] == 0 and first.read_bytes() == m
    was = w.flash("B").read_bytes()
    try:
        w.put("B", bytes(m))
        assert w.read("B", "now")[0] == 0
        rc, out = w.run("connected", "B")
        assert rc == 0 and "exactly " + first.name in out, out
    finally:
        w.flash("B").write_bytes(was)
        first.unlink()
        first.with_name(first.name + ".json").unlink()
        w.read("B", "now")


def test_what_the_tool_asks_is_seen_at_once(w):
    """Radio B's first read looked like a hang on Windows: the tool's words stayed in its buffer. Here the tool waits until its request was read."""
    import subprocess
    import sys
    import threading
    wait = w.root("B") / "on_cable/wait"
    wait.write_bytes(b"")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}      # what the operator had to set by hand
    p = subprocess.Popen([sys.executable, "-u", "-X", "utf8", str(w.kit / "fp3_kit.py"), "read", "--radio", "B", "--root", str(w.root("B")), "--other-root", str(w.root("A")),
                          "--what", "now", "--port", "COM9", "--run"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    p.stdin.write(b"READ B\n")
    p.stdin.close()
    seen, got = threading.Event(), []

    def follow():
        for line in p.stdout:
            got.append(line)
            if b"SIMULATED: switch the radio on" in line:
                seen.set()
    t = threading.Thread(target=follow)
    t.start()
    in_time = seen.wait(20)
    wait.unlink()                           # the tool goes on, also when the test has failed
    assert p.wait(60) == 0
    t.join()
    assert in_time, "the request came only after the tool had ended"
    assert b"READ DONE" in b"".join(got)


def test_each_radio_is_checked_at_its_own_calibration_address(w):
    """HARDWARE: A has its page at 0x0B3000, B at 0x0A7000. Both get M17Link's preflight as well, each with its own address."""
    for n, at in (("A", "0x0B3000"), ("B", "0x0A7000")):
        rc, out = w.run("ready", n)
        assert rc == 0 and f"exactly one calibration page, at {at}" in out and "calibration pages found at" not in out, out
    assert "--q128-range 0xA7000:0xA8000" in w.run("read", "B", "--what", "now", "--port", "COM9")[1]
    assert "--q128-range 0xB3000:0xB4000" in w.run("read", "A", "--what", "now", "--port", "COM9")[1]
    rec = w.root("B") / "fp3/device.json"   # the other radio's address in B's record
    rec.write_text(rec.read_text(encoding="utf-8").replace("0x0A7000", "0x0B3000"), encoding="utf-8")
    fails(w.run("ready", "B"), "FAIL")


def test_radio_b_needs_the_makers_file_too(w):
    p = w.root("B") / "stock/DM32_NRF_049_20251017.bin"
    good = p.read_bytes()
    p.unlink()
    try:
        fails(w.run("ready", "B"), "[FAIL] the maker's file is in")
        fails(w.run("prereq", "B"), "[FAIL] the maker's file is in")
    finally:
        p.write_bytes(good)


@pytest.mark.parametrize("n,path,text", [
    ("B", "DM32-Trunking/tools/dm32-stubtool.py", "missing: "), ("B", "RadioFoundry-m17/tools/rfoundry/rfoundry/protect.py", "RadioFoundry-m17: not the files"),
    ("A", "m17link/M17Link-FP2_codec.bin", "the way back to FP2"), ("A", "RadioFoundry/stub/stubtool.py", "missing: ")])
def test_prerequisites(w, n, path, text):
    rc, out = w.run("prereq", n)
    assert rc == 0 and f"PREREQUISITES PASS - radio {n}" in out and "not an install approval" in out, out
    p = w.root(n) / path
    good = p.read_bytes()
    p.unlink()
    try:
        fails(w.run("prereq", n), text)
    finally:
        p.write_bytes(good)


def test_the_guided_command_stops_at_the_first_failure(w):
    p = w.root("B") / "stock/DM32_NRF_049_20251017.bin"
    good = p.read_bytes()
    p.unlink()
    try:
        rc, out = w.run("before", "B", "--port", "COM9", stdin="READ B\n")
    finally:
        p.write_bytes(good)
    assert rc == 1 and "STOPPED at step 2 of 6: prerequisites" in out and "===== step 3" not in out and "ALL STEPS PASSED" not in out, out
    rc, out = w.run("before", "B", "--port", "COM9", stdin="yes\n")      # the read is not confirmed: no preflight against an older read
    assert rc == 1 and "STOPPED at step 5 of 6" in out and "===== step 6" not in out, out


def test_classify(w, tmp_path):
    app = next(w.kit.glob("*APP-ONLY.bin"))
    cases = {app: "APPLICATION-ONLY IMAGE: FP3-RX-FIXTURE", w.merged("A"): "MERGED IMAGE: FP3-RX-FIXTURE", w.root("A") / "m17link/M17Link-FP2_codec.bin": "MERGED IMAGE: FP2,",
             w.flash("A"): "PROGRAM-FLASH READ: of a radio with a RadioFoundry image", w.flash("B", "q128"): "DATA-FLASH READ: calibration page at 0x0A7000",
             w.root("A") / "backup/cal_page.bin": "CALIBRATION PAGE", w.root("A") / "stock/DM32_NRF_049_20251017.bin": "STOCK FILE", w.root("A") / "fw/app_from_dump.bin": "STOCK APPLICATION AREA"}
    for p, text in cases.items():
        rc, out = w.run("classify", None, "--file", p)
        assert rc == 0 and text in out, out
    bad = tmp_path / "m.bin"
    b = w.merged("A").read_bytes()
    bad.write_bytes(b[:0xDC000 + 300] + b"\0" + b[0xDC000 + 301:])
    assert "codec slot is DAMAGED" in w.run("classify", None, "--file", bad)[1]


def test_return_to_an_fp3_image_that_is_not_this_radios(w):
    p = w.root("B") / "fp3/M17Link-FP3-TRX-FIXTURE-MERGED-RADIO-B.bin"
    p.write_bytes(w.merged("A").read_bytes())       # radio A's file, called B's, with radio A's record
    rec = json.loads((w.root("A") / "fp3" / (w.merged("A").name + ".json")).read_text(encoding="utf-8"))
    p.with_name(p.name + ".json").write_text(json.dumps(rec), encoding="utf-8")
    assert w.read("B", "restored")[0] == 0
    fails(w.run("restored", "B", "--to", "fp3", "--file", p), "[FAIL] it is an FP3 image made for this radio, unchanged")


def test_a_changed_kit_file_stops_everything(w):
    p = w.kit / "INSTALL_HE.md"
    good = p.read_bytes()
    try:
        p.write_bytes(good + b"x")
        fails(w.run("verify"), "KIT FAIL")
        fails(w.run("ready", "B"), "failed its own integrity check")
    finally:
        p.write_bytes(good)


def test_what_only_an_approved_candidate_may_do(w):
    """The mark of the made-up radio is taken away: these files then stand for a real radio's (still no port, still SYNTHETIC)."""
    assert w.read("B", "now")[0] == 0
    mark, man_p = w.root("B") / "SIMULATED_RADIO.txt", w.kit / "BUILD_MANIFEST.json"
    good, dev = man_p.read_text(encoding="utf-8"), w.root("B") / "fp3/device.json"
    pin_p = w.kit / "RELEASE_MANIFEST.json"
    pins_were = pin_p.read_text(encoding="utf-8")
    mark.unlink()
    merged = w.merged("B")
    try:
        # a fixture: every check passes, and still no GO, no command and no merged image
        out = fails(w.run("connected", "B"), "NOT INSTALLATION-READY - every file check passed, but this kit holds a FIXTURE")
        assert not [x for x in out.splitlines() if x.startswith("[FAIL]")], out
        merged.unlink()
        fails(w.run("prepare", "B"), "no merged image was made")
        assert not merged.exists()
    except BaseException:
        mark.write_text("SIMULATED\n")
        raise
    m = json.loads(good)
    ok = {"reproducible_build": {"result": "PASS", "evidence": "x"}}

    def as_(state, verification):
        m["label"], m["release"]["candidate"] = "PRIVATE", {"state": state, "verification": verification}
        man_p.write_text(json.dumps(m), encoding="utf-8")
        w.seal()
    try:
        for state, ver in (("UNVERIFIED", ok), ("APPROVED", {}), ("APPROVED", {"a": {"result": None}})):
            as_(state, ver)
            fails(w.run("prepare", "B"), "UNVERIFIED")
        as_("APPROVED", ok)
        m["release"]["candidate"]["undefined"] = ["HD LIVE transmission"]       # passed everything, but a part of its kind was never defined
        man_p.write_text(json.dumps(m), encoding="utf-8")
        w.seal()
        fails(w.run("prepare", "B"), "UNVERIFIED")
        as_("APPROVED", ok)
        fails(w.run("prepare", "B"), "UNVERIFIED")           # the firmware is approved, but nothing says which Gateway and interface belong to it
        whole = json.loads(pins_were)
        whole.update(state="APPROVED", gateway={"commit": "a" * 40}, firmware={"kind": "rx-only", "commit": m["source"]["commit"], "image_sha256": m["image"]["sha256"]})
        whole["host_interface"]["contract_revision"] = 3
        for bad in ({"firmware": dict(whole["firmware"], image_sha256="0" * 64)}, {"gateway": {"commit": None}}, {"findings": {"FW-01": {"what": "x", "closed_in": None}}}):
            pin_p.write_text(json.dumps(dict(whole, **bad)), encoding="utf-8")
            w.seal()
            fails(w.run("prepare", "B"), "UNVERIFIED")
        pin_p.write_text(json.dumps(whole), encoding="utf-8")
        w.seal()
        rel = w.kit.parent / "RELEASE"
        for rev, want in (("revision=aaaaaaa", 0), ("revision=aaaaaaa-dirty", 1), ("revision=bbbbbbb", 1), ("", 1)):
            rel.write_text(f"name=x\n{rev}\nweb=1\n", encoding="utf-8")
            rc, out = w.run("gateway", None, "--file", rel)
            assert rc == want and ("GATEWAY PASS" in out) == (not want), out
        rc, out = w.run("prepare", "B")
        assert rc == 0 and "RESULT: PREPARED" in out, out
        rc, out = w.run("connected", "B", "--port", "COM4")
        assert rc == 0 and "CONNECTED GO - radio B" in out, out
        cmd = [x for x in out.splitlines() if "--write-app" in x]
        assert len(cmd) == 1 and "COM4 --board dm32 --slow-cable --baud off" in cmd[0] and "MERGED-RADIO-B.bin" in cmd[0] and "--force" not in cmd[0]
        assert dev.exists()
    finally:
        man_p.write_text(good, encoding="utf-8")
        pin_p.write_text(pins_were, encoding="utf-8")
        w.seal()


def test_the_real_tool_refuses_the_fixture(w, rf, monkeypatch):
    """Outside the simulation the made-up image cannot be written, whatever anybody types: it carries no radio's name."""
    import importlib.util
    import subprocess
    import sys
    p = w.root("B") / "RadioFoundry/stub/real_stubtool.py"
    p.write_bytes(subprocess.run(["git", "-C", str(rf), "show", "a8941a69a2bf0f6846bae4a0739b6e55ff9772f4:stub/stubtool.py"], capture_output=True, check=True).stdout)
    try:
        monkeypatch.syspath_prepend(str(p.parent))
        spec = importlib.util.spec_from_file_location("real_stubtool", p)
        t = sys.modules["real_stubtool"] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(t)
        for f in (next(w.kit.glob("*APP-ONLY.bin")), w.merged("B")):
            assert "for another radio" in t.image_board_check(f.read_bytes(), "dm32")
    finally:
        p.unlink()
