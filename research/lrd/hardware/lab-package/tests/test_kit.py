# SPDX-License-Identifier: MIT
"""The package on simulated radios: the flasher's own FakeRadio, no port, no firmware running. HOST and SIMULATION.

Needs the built image and the pinned flasher, so it is started with both:
    LRD_IMAGE=.../rfoundry_dm32.bin LRD_FLASHER=RADIOFOUNDRY_CLONE LRD_PYSERIAL=....whl python3 -m pytest -q research/lrd/hardware/lab-package/tests"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PKG / "kit"), str(PKG)]
sys.dont_write_bytecode = True
os.environ["LRD_NO_HARDWARE"] = "1"
import build_package as BP  # noqa: E402
import flash as F  # noqa: E402
import lrd_kit as K  # noqa: E402
import simradio as R  # noqa: E402

IN = [os.environ.get(x) for x in ("LRD_IMAGE", "LRD_FLASHER", "LRD_PYSERIAL")]
pytestmark = pytest.mark.skipif(not all(IN), reason="LRD_IMAGE, LRD_FLASHER, LRD_PYSERIAL are not set")


def build(out, *more):
    a = ["--image", IN[0], "--flasher", IN[1], "--pyserial", IN[2], "--out", str(out), *more]
    assert BP.main(a) == 0
    return out / "LRD-LAB-PACKAGE-2"


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    return build(tmp_path_factory.mktemp("package"))


@pytest.fixture(scope="session")
def tool(built):
    return F.Tool(str(built / "flasher"), F.load_json(built / "manifests" / "flasher_pin.json"))


@pytest.fixture
def pkg(built, tmp_path):
    """A copy that a test may damage."""
    return Path(shutil.copytree(built, tmp_path / "pkg"))


class Bench:
    """One owner, one table: a kit, a simulated radio, answers typed as asked unless told otherwise."""

    def __init__(self, root, tool, tmp, label="A", seed=1, real_gates=False):
        self.kit = K.Kit(str(root), str(tmp / "work"))
        self.tmp, self.label, self.asked, self.opened = tmp, label, [], 0
        known = self.kit.known(label)
        self.images = R.fixture(known, seed)
        self.radio = R.SimRadio(tool, self.images, {"progmem": known["program_flash_jedec"], "q128": known["data_flash_jedec"]})
        e = self.kit.lab["expected_installed"]
        e["sha256"] = F.sha(self.images["progmem"][F.APP:F.APP + e["bytes"]])
        self.kit.tool, self.answer = tool, None
        self.kit.sim = None if real_gates else self.radio
        self.kit.ask = self.ask

    def ask(self, q):
        self.asked.append(q)
        return self.answer if self.answer is not None else q.split("  ")[1]

    def __call__(self, *argv):
        """-> (exit code, code of the refusal)"""
        try:
            return K.parse(argv).run(self.kit), None
        except K.Stop as e:
            return K.result(e), e.code

    def go(self, cmd, *more):
        return self(cmd, "--radio", self.label, "--port", "SIM", *more)

    def ready(self):
        """Two backups, bound, rehearsed: made once for each radio, then copied."""
        old = PREPARED.get(self.label)
        if old:
            for n in ("work", "copy"):
                shutil.copytree(old / n, self.tmp / n)
            j = self.tmp / "work/radio.json"
            j.write_text(j.read_text().replace(json.dumps(str(old / "copy")), json.dumps(str(self.tmp / "copy"))))
            self.sessions = self.radio.sessions
            return self
        self.prepare()
        PREPARED[self.label] = d = PREPARED["dir"] / self.label
        for n in ("work", "copy"):
            shutil.copytree(self.tmp / n, d / n)
        j = d / "work/radio.json"
        j.write_text(j.read_text().replace(json.dumps(str(self.tmp / "copy")), json.dumps(str(d / "copy"))))
        return self

    def prepare(self):
        for n in "12":
            assert self.go("backup", "--pass", n) == (0, None)
        assert self("bind", "--radio", self.label, "--copy", str(self.tmp / "copy")) == (0, None)
        assert self("rehearse") == (0, None)
        self.sessions = self.radio.sessions


PREPARED = {}


@pytest.fixture(autouse=True)
def tidy(tmp_path, tmp_path_factory):
    """Each test holds up to 140 MB of made-up backups."""
    PREPARED.setdefault("dir", tmp_path_factory.mktemp("prepared"))
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture
def bench(built, tool, tmp_path):
    return Bench(built, tool, tmp_path)


@pytest.fixture(params=["A", "B"])
def ready(request, built, tool, tmp_path):
    return Bench(built, tool, tmp_path, request.param).ready()


# ------------------------------------------------------------------ the package
def test_the_same_inputs_give_the_same_zip(built, tmp_path):
    build(tmp_path)
    assert (tmp_path / "LRD-LAB-PACKAGE-2.zip").read_bytes() == built.with_suffix(".zip").read_bytes()


def test_a_changed_missing_or_added_file_stops_everything(pkg, tool, tmp_path):
    k = K.Kit(str(pkg), str(tmp_path / "w"))
    assert k.problems() == []
    img = pkg / "firmware/m17link-lrd-lab.bin"
    good = img.read_bytes()
    img.write_bytes(good[:-1] + b"x")
    assert any("firmware/m17link-lrd-lab.bin" in p for p in k.problems())
    img.write_bytes(good)
    (pkg / "firmware" / "other.bin").write_bytes(good)
    assert k.problems() == ["not of this package: firmware/other.bin"]
    (pkg / "firmware" / "other.bin").unlink()
    (pkg / "flasher/stub/zlib.py").write_text("")
    assert any("zlib.py" in p for p in k.problems())
    (pkg / "flasher/stub/zlib.py").unlink()
    (pkg / "flash.py").rename(tmp_path / "gone")
    assert k.problems() == ["missing: flash.py"]
    with pytest.raises(K.Stop, match="PACKAGE"):
        K.parse(["backup", "--radio", "A", "--pass", "1", "--port", "SIM"]).run(k)


def relist(pkg):
    names = [n.split("  ", 1)[1] for n in (pkg / "SHA256SUMS").read_text().splitlines()]
    (pkg / "SHA256SUMS").write_text("".join(f"{F.sha((pkg / n).read_bytes())}  {n}\n" for n in names))


def edit(pkg, name, f):
    p = pkg / "manifests" / name
    d = json.loads(p.read_text("utf-8"))
    f(d)
    p.write_text(json.dumps(d), "utf-8")
    relist(pkg)


@pytest.mark.parametrize("what", ["production", "stock", "unmarked", "other_board", "same_as_recovery"])
def test_no_other_image_passes_as_the_laboratory_image(pkg, tmp_path, what):
    """Even with every hash in the package rewritten to fit."""
    p = pkg / "firmware/m17link-lrd-lab.bin"
    b = p.read_bytes()
    n = {"production": F.RF_WORD + b"RadioFoundry\0DM-32UV\0" + bytes(9000), "stock": F.MAKER_WORD + b[4:], "unmarked": b.replace(b"lrd-rx-only", b"xxx-xx-xxxx"),
         "other_board": b.replace(b"DM-32UV\0", b"DM-1701\0"), "same_as_recovery": b}[what]
    p.write_bytes(n)
    edit(pkg, "LAB_MANIFEST.json", lambda d: d["image"].update(sha256=F.sha(n), bytes=len(n)))
    if what == "same_as_recovery":
        edit(pkg, "RECOVERY_MANIFEST.json", lambda d: d["targets"]["fp31"].update(sha256=F.sha(n)))
    assert any("WRONG_IMAGE" in x for x in K.Kit(str(pkg), str(tmp_path / "w")).problems())


def test_the_builder_refuses_other_inputs(tmp_path):
    bad = tmp_path / "x.bin"
    bad.write_bytes(Path(IN[0]).read_bytes()[:-1] + b"\0")
    for a in (["--image", str(bad), "--pyserial", IN[2]], ["--image", IN[0], "--pyserial", str(bad)], ["--image", IN[0], "--pyserial", IN[2], "--fp31-image", str(bad)]):
        with pytest.raises(SystemExit, match="NOT BUILT"):
            BP.main([*a, "--flasher", IN[1], "--out", str(tmp_path / "o")])
    with pytest.raises(SystemExit, match="not inside the repository"):
        BP.main(["--image", IN[0], "--pyserial", IN[2], "--flasher", IN[1], "--out", str(PKG / "out")])
    assert not (PKG / "out").exists()


def test_what_is_shipped_cannot_install(built, tool, tmp_path):
    """The gates as they are in the repository. Even with everything else done and a radio waiting."""
    b = Bench(built, tool, tmp_path).ready()
    b.kit.sim = None
    n = b.radio.sessions
    assert b.go("install") == (K.REFUSED, "NOT_READY") and b.radio.sessions == n
    assert len(b.kit.open_gates()) == 4
    assert b("ready")[0] == K.REFUSED


def test_an_approval_is_for_one_image_and_one_radio(built, tool, tmp_path):
    b = Bench(built, tool, tmp_path).ready()
    b.kit.sim = None
    for g in b.kit.lab["gates"].values():
        g["status"] = "DONE"
    a = b.kit.lab["gates"]["owner_flash_approval"]
    a.update(radio="A", image_sha256="0" * 64)
    assert "another image" in b.kit.open_gates()[0]
    a.update(image_sha256=b.kit.lab["image"]["sha256"], radio="B")
    assert b.kit.open_gates() == [] and [n for n, w in K.checks(b.kit) if w] == ["approval is for this radio"]
    a["radio"] = "A"
    # the disk check of `bind` was not made here (one disk), everything else is ready; the real port is still shut by LRD_NO_HARDWARE
    assert [w for _, w in K.checks(b.kit) if w] == [] and b.go("install") == (K.REFUSED, "NO_HARDWARE")


def test_starting_it_alone_touches_nothing(built, tmp_path):
    r = subprocess.run([sys.executable, str(built / "lrd_kit.py")], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "LRD_WORK": str(tmp_path / "w")})
    assert r.returncode == 0 and "Records say it holds: own" in r.stdout and not (tmp_path / "w").exists()


def test_the_whole_way_from_the_command_line(built, tmp_path):
    r = subprocess.run([sys.executable, str(built / "lrd_kit.py"), "practice", "--radio", "B"], capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=tmp_path)
    assert r.returncode == 0 and "PRACTICE PASS (SIMULATION" in r.stdout and "Switch the radio" not in r.stdout, r.stdout + r.stderr


# ------------------------------------------------------------------ backup and binding
def test_wrong_radio_at_the_backup(built, tool, tmp_path):
    b = Bench(built, tool, tmp_path)
    assert b("backup", "--radio", "B", "--pass", "1", "--port", "SIM") == (K.REFUSED, "WRONG_RADIO")
    assert not (tmp_path / "work" / "backup1").exists()


def test_no_phrase_no_port(bench):
    bench.answer = "read a"
    assert bench.go("backup", "--pass", "1") == (K.REFUSED, "STOPPED") and bench.radio.sessions == 0


def test_a_reading_cut_short_is_no_backup(bench):
    bench.radio.fault = (R.READ_OP, 40, "unplugged")
    assert bench.go("backup", "--pass", "1")[0] == K.REFUSED and not (bench.tmp / "work" / "backup1").exists()
    bench.radio.fault = None
    assert bench.go("backup", "--pass", "1") == (0, None)
    assert bench.go("backup", "--pass", "1") == (K.REFUSED, "REFUSED")              # never written over


@pytest.mark.parametrize("what, code", [("settings", "BACKUPS_DIFFER"), ("same_session", "BACKUPS_SAME"), ("other_firmware", "UNEXPECTED_FIRMWARE"), ("maker", "UNEXPECTED_FIRMWARE"),
                                        ("no_codec", "NO_CODEC"), ("two_calibrations", "WRONG_RADIO"), ("earlier", "WRONG_RADIO"), ("damaged", "BACKUP_DAMAGED"), ("no_copy", "NO_COPY"), ("lab", "REFUSED")])
def test_binding_refuses(bench, what, code):
    b, pm, q = bench, bytearray(bench.images["progmem"]), bytearray(bench.images["q128"])
    if what == "other_firmware":
        pm[F.APP + 5000] ^= 1
    if what == "maker":
        pm[F.APP:F.APP + 4] = F.MAKER_WORD
    if what == "no_codec":
        pm[F.SLOT:F.SLOT + 200] = b"\xff" * 200
    if what == "lab":
        i = b.kit.image()
        pm[F.APP:F.APP + len(i)] = i
    b.radio.images = {"progmem": bytes(pm), "q128": bytes(q)}
    assert b.go("backup", "--pass", "1") == (0, None)
    if what == "settings":
        q[0xD0010] ^= 1
        b.radio.images["q128"] = bytes(q)
    assert b.go("backup", "--pass", "2") == (0, None)
    w, more = b.tmp / "work", ["--copy", str(b.tmp / "copy")]
    if what == "same_session":
        shutil.copyfile(w / "backup1/read.json", w / "backup2/read.json")
    if what == "two_calibrations":
        c = b.kit.known("A")["calibration_address"]
        for n in "12":
            q[0x50000:0x51000] = q[c:c + 0x1000]
            (w / f"backup{n}/q128.bin").write_bytes(q)
            r = json.loads((w / f"backup{n}/read.json").read_text())
            r["sha256"]["q128"] = F.sha(bytes(q))
            (w / f"backup{n}/read.json").write_text(json.dumps(r))
    if what == "earlier":
        e = b.tmp / "earlier"
        (e / "read1").mkdir(parents=True)
        (e / "cal_page.bin").write_bytes(b"\2" * 4096)
        (e / "read1/progmem.bin").write_bytes(b.images["progmem"])
        more += ["--earlier", str(e)]
    if what == "damaged":
        (w / "backup2/q128.bin").write_bytes(b"\0" * F.DATA)
    if what == "no_copy":
        more = []
    assert b("bind", "--radio", "A", *more) == (K.REFUSED, code) and not (w / "radio.json").exists()


def test_binding_compares_with_the_earlier_backup(bench):
    e, c = bench.tmp / "earlier", bench.kit.known("A")["calibration_address"]
    (e / "read1").mkdir(parents=True)
    (e / "cal_page.bin").write_bytes(bench.images["q128"][c:c + 4096])
    (e / "read1/progmem.bin").write_bytes(bench.images["progmem"][:F.APP] + F.MAKER_WORD)       # the maker's firmware, same bootloader
    for n in "12":
        bench.go("backup", "--pass", n)
    assert bench("bind", "--radio", "A", "--copy", str(bench.tmp / "copy"), "--earlier", str(e)) == (0, None)
    assert json.loads((bench.tmp / "work/radio.json").read_text())["compared_with_earlier_backup"] is True


def test_one_kit_one_radio(ready):
    other = "B" if ready.label == "A" else "A"
    for c in ("install", "recover"):
        assert ready(c, "--radio", other, "--port", "SIM") == (K.REFUSED, "WRONG_RADIO")
    assert ready("bind", "--radio", other, "--copy", "x") == (K.REFUSED, "WRONG_RADIO")
    assert ready.radio.sessions == ready.sessions


# ------------------------------------------------------------------ installation
def test_install_first_look_and_the_way_back(ready):
    b = ready
    assert b.go("recover") == (K.REFUSED, "REFUSED")                                   # nothing to undo yet
    assert b.go("install") == (0, None) and b.kit.state() == "lab"
    pm, img = b.radio.images["progmem"], b.kit.image()
    assert pm[F.APP:F.APP + len(img)] == img and b.radio.images["q128"] == b.images["q128"]
    assert pm[:F.APP] == b.images["progmem"][:F.APP] and pm[F.SLOT:] == b.images["progmem"][F.SLOT:]
    changed = [i for i in range(256) if pm[i * 4096:i * 4096 + 4096] != b.images["progmem"][i * 4096:i * 4096 + 4096]]
    assert changed == list(range(12, 12 + b.kit.lab["image"]["sectors"]))
    assert b.go("backup", "--pass", "2")[0] == K.REFUSED and b.go("install")[1] == "NOT_READY"
    assert b("first-boot", "--port", "SIM") == (K.REFUSED, "NO_HARDWARE")
    assert b.go("recover") == (0, None) and b.radio.images == b.images and b.kit.state() == "own"
    assert b.go("install") == (0, None)                                                # and again, from the same backup


def test_the_phrase_names_radio_and_image(ready):
    b = ready
    b.answer = "yes"
    assert b.go("install") == (K.REFUSED, "STOPPED") and b.radio.sessions == b.sessions
    assert f"INSTALL LAB {b.label} {b.kit.lab['image']['sha256'][:8]}" in b.asked[-1]
    b.answer = f"INSTALL LAB {'B' if b.label == 'A' else 'A'} {b.kit.lab['image']['sha256'][:8]}"
    assert b.go("install") == (K.REFUSED, "STOPPED")


@pytest.mark.parametrize("what, code", [("other_radio", "WRONG_RADIO"), ("same_kind", "WRONG_RADIO"), ("bootloader", "BOOTLOADER_DIFFERS"), ("settings", "BACKUP_OUTDATED"), ("firmware", "BACKUP_OUTDATED"),
                                        ("codec", "BACKUP_OUTDATED"), ("silent", "NO_ANSWER"), ("unplugged", "LINK_LOST")])
def test_installation_refuses_before_the_first_write(built, tool, tmp_path, what, code):
    b = Bench(built, tool, tmp_path).ready()
    pm, q, r = bytearray(b.images["progmem"]), bytearray(b.images["q128"]), b.radio
    c = b.kit.known("A")["calibration_address"]
    if what == "other_radio":
        r.ids["q128"] = bytes.fromhex("ef4018")
    elif what == "same_kind":
        q[c + 500] ^= 1
    elif what == "bootloader":
        pm[0x4000] ^= 1
    elif what == "settings":
        q[0xD0000] ^= 1
    elif what == "firmware":
        pm[F.APP + 700000] ^= 1
    elif what == "codec":
        pm[F.SLOT + 9000] ^= 1
    elif what == "silent":
        r.answers = False
    elif what == "unplugged":
        r.fault = (R.SUM_OP, 100, "unplugged")
    r.images = {"progmem": bytes(pm), "q128": bytes(q)}
    before = dict(r.images)
    assert b.go("install") == (K.REFUSED, code)
    assert r.images == before and b.kit.state() == "own" and R.WRITE_OP not in r.counts


@pytest.mark.parametrize("mode", ["power", "torn", "unplugged", "silent"])
@pytest.mark.parametrize("at", [1, 2, 40, 75])
def test_an_installation_cut_short_and_the_way_back(built, tool, tmp_path, mode, at):
    b = Bench(built, tool, tmp_path).ready()
    b.radio.fault = (R.WRITE_OP, at, mode)
    assert b.go("install")[0] == K.UNKNOWN and b.kit.state() == "unknown"
    b.radio.fault = None
    assert b.go("install")[1] == "NOT_READY"                                           # only the way back is open
    assert b.go("recover") == (0, None) and b.radio.images == b.images and b.kit.state() == "own"


def test_the_kit_dies_while_writing(ready):
    b = ready

    class Dead(BaseException):
        pass
    b.radio.fault = (R.WRITE_OP, 9, "silent")
    b.radio._break = lambda *a: (_ for _ in ()).throw(Dead())
    with pytest.raises(Dead):
        b.go("install")
    k = K.Kit(b.kit.root, b.kit.work)                                                  # a new process, knowing only the files
    assert k.state() == "unknown"
    with open(b.tmp / "work/journal.jsonl", "a") as f:
        f.write('{"at": "20')                                                          # and a line cut by the power failure
    assert k.state() == "unknown"
    b.radio.fault = None
    assert b.go("recover") == (0, None) and b.radio.images == b.images


def test_a_sector_that_reads_back_wrong_once_and_always(built, tool, tmp_path):
    b = Bench(built, tool, tmp_path).ready()
    b.radio.bad_write = 1
    code = b.go("install")[0]
    assert code in (K.OK, K.UNKNOWN)                                                   # the tool writes it again, or says so
    b.radio.bad_write = 0
    assert b.go("recover") == (0, None) and b.radio.images == b.images


def test_a_sector_that_never_takes(built, tool, tmp_path):
    b = Bench(built, tool, tmp_path).ready()
    orig = R.SimRadio.port

    def port(self, name=None):
        f = orig(self, name)
        step = f.step

        def worn():
            f.bad_write = 1
            return step()
        f.step = worn
        return f
    b.radio.port = lambda name=None: port(b.radio, name)
    assert b.go("install") == (K.UNKNOWN, "RADIO_SAID_NO") and b.kit.state() == "unknown"
    assert b.go("recover")[0] == K.UNKNOWN
    del b.radio.port
    assert b.go("recover") == (0, None) and b.radio.images == b.images


def test_the_process_is_killed_while_writing(ready):
    """A real process, ended by os._exit in the middle; its files are all that is left."""
    b, tests = ready, str(Path(__file__).resolve().parent)
    code = f"""
import os, sys
sys.path[:0] = [{tests!r}]
import test_kit as T
from pathlib import Path
root = Path({str(b.kit.root)!r})
b = T.Bench(root, T.F.Tool(str(root / "flasher"), T.F.load_json(root / "manifests/flasher_pin.json")), Path({str(b.tmp)!r}), {b.label!r})
b.radio.fault = (T.R.WRITE_OP, 9, "silent")
b.radio._break = lambda *a: os._exit(9)
b.go("install")
"""
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60).returncode == 9
    assert b.kit.state() == "unknown" and b.go("install")[1] == "NOT_READY"
    pm = b.radio.images["progmem"]
    b.radio.images["progmem"] = pm[:F.APP] + b.kit.image()[:8 * F.SECTOR] + pm[F.APP + 8 * F.SECTOR:]
    assert b.go("recover") == (0, None) and b.radio.images == b.images


def test_ctrl_c_while_writing_is_not_taken(ready, monkeypatch):
    import signal
    b, hit = ready, []
    orig = K.Bar.__call__

    def bar(self, what, x, n):
        if what == "writing" and x == 5:
            hit.append(x)
            signal.raise_signal(signal.SIGINT)
        orig(self, what, x, n)
    monkeypatch.setattr(K.Bar, "__call__", bar)
    assert b.go("install") == (0, None) and hit


# ------------------------------------------------------------------ recovery
def test_recovery_refuses_a_radio_that_is_not_the_one(ready):
    b = ready
    assert b.go("install") == (0, None)
    lab, c = dict(b.radio.images), b.kit.known(b.label)["calibration_address"]
    for a, mem, code in ((c + 9, "q128", "WRONG_RADIO"), (0x100, "progmem", "BOOTLOADER_DIFFERS")):
        x = bytearray(lab[mem])
        x[a] ^= 1
        b.radio.images = {**lab, mem: bytes(x)}
        before = dict(b.radio.images)
        assert b.go("recover") == (K.REFUSED, code) and b.radio.images == before
    b.radio.images = lab
    assert b.go("recover") == (0, None)


def test_recovery_leaves_the_data_memory_alone_and_says_what_changed(ready, capsys):
    b = ready
    b.go("install")
    q = bytearray(b.radio.images["q128"])
    q[0xD1000] ^= 1
    b.radio.images["q128"] = bytes(q)
    assert b.go("recover") == (0, None)
    out = capsys.readouterr().out
    assert "data memory differs from the backup in 1 sectors: 0x0D1000-0x0D1FFF" in out and "it was not touched" in out and "byte for byte" not in out.split("RECOVERY PASS")[1]
    assert b.radio.images["q128"] == bytes(q) and b.radio.images["progmem"] == b.images["progmem"]


def test_recovery_with_the_second_copy_and_from_garbage(ready):
    b = ready
    b.go("install")
    (b.tmp / "work/backup1/progmem.bin").write_bytes(b"lost")
    pm = b.radio.images["progmem"]
    b.radio.images["progmem"] = pm[:F.APP] + os.urandom(F.PROGMEM - F.APP)
    assert b.go("recover") == (0, None) and b.radio.images == b.images
    for n in ("work/backup2", "copy/backup1", "copy/backup2"):
        (b.tmp / n / "progmem.bin").write_bytes(b"lost")
    assert b.go("recover") == (K.REFUSED, "BACKUP_DAMAGED")


def test_recovery_without_records_must_be_asked_for(ready):
    assert ready.go("install") == (0, None)
    (ready.tmp / "work/journal.jsonl").unlink()
    assert ready.go("recover") == (K.REFUSED, "REFUSED") and ready.go("recover", "--no-install-record") == (0, None)
    assert ready.radio.images == ready.images


# ------------------------------------------------------------------ found by a review: installed, and then no way back
def test_new_backups_without_a_new_binding_cannot_be_installed_over(ready):
    b = ready
    w = b.tmp / "work"
    q = bytearray(b.images["q128"])
    q[0xD0000] ^= 1
    b.radio.images["q128"] = bytes(q)
    assert b.go("install") == (K.REFUSED, "BACKUP_OUTDATED")
    for n in "12":
        (w / f"backup{n}").rename(w / f"old{n}")
        assert b.go("backup", "--pass", n) == (0, None)
    assert b("ready")[0] == K.REFUSED and b.go("install") == (K.REFUSED, "NOT_READY") and b("rehearse") == (K.REFUSED, "BACKUP_NOT_BOUND")
    assert b("bind", "--radio", b.label, "--copy", str(b.tmp / "copy")) == (K.REFUSED, "NO_COPY")
    assert b("bind", "--radio", b.label, "--copy", str(b.tmp / "copy2")) == (0, None)
    assert b("ready")[0] == K.REFUSED and b("rehearse") == (0, None) and b.go("install") == (0, None)
    assert b.go("recover") == (0, None) and b.radio.images["progmem"] == b.images["progmem"] and b.radio.images["q128"] == bytes(q)


def test_the_copy_must_be_on_another_disk(built, tool, tmp_path):
    """S7's LK-1: nothing noticed when this rule was gone. A simulated radio skips it, so the binding itself, which opens no port, runs here as for a real one"""
    b = Bench(built, tool, tmp_path)
    for n in "12":
        assert b.go("backup", "--pass", n) == (0, None)
    b.kit.sim = None
    assert b("bind", "--radio", "A", "--copy", str(tmp_path / "copy")) == (K.REFUSED, "NO_COPY")
    assert not (tmp_path / "copy").exists() and not (tmp_path / "work/radio.json").exists()


@pytest.mark.parametrize("which", ["work/backup1", "work/backup2", "copy/backup1", "copy/backup2"])
def test_every_copy_must_be_there_before_an_installation(built, tool, tmp_path, which):
    b = Bench(built, tool, tmp_path).ready()
    (tmp_path / which / "read.json").write_bytes(b"")
    assert b.go("install") == (K.REFUSED, "NOT_READY") and b.radio.sessions == b.sessions


@pytest.mark.parametrize("n", [1, 2, 3])
@pytest.mark.parametrize("how", ["gone", "zeroed_record", "other_bytes"])
def test_recovery_takes_any_copy_that_is_left(built, tool, tmp_path, how, n):
    b = Bench(built, tool, tmp_path).ready()
    assert b.go("install") == (0, None)
    for d in [b.tmp / x for x in ("work/backup1", "work/backup2", "copy/backup1", "copy/backup2")][:n]:
        if how == "gone":
            shutil.rmtree(d)
        elif how == "zeroed_record":
            (d / "read.json").write_bytes(bytes(300))
        else:
            (d / "progmem.bin").write_bytes(bytes(F.PROGMEM))
    assert b.go("recover") == (0, None) and b.radio.images == b.images


@pytest.mark.parametrize("how", ["gone", "zeroed", "whole_folder"])
def test_recovery_without_the_binding(built, tool, tmp_path, how):
    b = Bench(built, tool, tmp_path).ready()
    assert b.go("install") == (0, None)
    j, more = b.tmp / "work/radio.json", []
    if how == "whole_folder":
        shutil.rmtree(b.tmp / "work")
        more = ["--no-install-record"]
    elif how == "gone":
        j.unlink()
    else:
        j.write_bytes(bytes(500))
    assert b("status") == (0, None)
    assert b.go("recover", *more)[1] in ("NOT_BOUND", "RECORDS_DAMAGED")
    assert b("recover", "--radio", "B", "--port", "SIM", "--copy", str(b.tmp / "copy"), *more) == (K.REFUSED, "BACKUP_DAMAGED")
    assert b.go("recover", "--copy", str(b.tmp / "copy"), *more) == (0, None) and b.radio.images == b.images


def test_recovery_after_the_calibration_page_changed(ready):
    b = ready
    b.go("install")
    c = b.kit.known(b.label)["calibration_address"]
    q = bytearray(b.radio.images["q128"])
    q[c + 700] ^= 1
    lab = {**b.radio.images, "q128": bytes(q)}
    b.radio.images = dict(lab)
    assert b.go("recover") == (K.REFUSED, "WRONG_RADIO")
    for mem, a, code in (("q128", 0xD0000, "WRONG_RADIO"), ("progmem", F.SLOT + 50, "WRONG_RADIO"), ("progmem", 0x100, "BOOTLOADER_DIFFERS")):
        x = bytearray(lab[mem])
        x[a] ^= 1
        b.radio.images = {**lab, mem: bytes(x)}
        assert b.go("recover", "--calibration-changed") == (K.REFUSED, code)
    b.radio.images = dict(lab)
    assert b.go("recover", "--calibration-changed") == (0, None) and b.asked[-1].count("CALIBRATION CHANGED")
    assert b.radio.images == {"progmem": b.images["progmem"], "q128": bytes(q)}
    assert b.go("recover", "--calibration-changed") == (0, None)                       # program memory whole again: harmless
    b.radio.images["q128"] = b.images["q128"]
    assert b.go("recover", "--calibration-changed") == (K.REFUSED, "WRONG_RADIO")      # and not true: refused


def test_a_torn_first_line_of_the_journal_counts_as_an_installation(ready):
    assert ready.go("install") == (0, None)
    (ready.tmp / "work/journal.jsonl").write_text('{"at": "2026-12-28T10:00:00Z", "eve')
    assert ready.kit.state() == "unknown" and ready.go("recover") == (0, None) and ready.radio.images == ready.images


# ------------------------------------------------------------------ what the operator reads last
def last(b, monkeypatch, capsys, *argv):
    monkeypatch.setattr(K, "Kit", lambda work=None: b.kit)
    capsys.readouterr()
    code = K.main([*argv, "--radio", b.label, "--port", "SIM"])
    return code, capsys.readouterr().out.strip().splitlines()[-1]


def test_a_refusal_does_not_call_a_half_written_radio_whole(ready, monkeypatch, capsys):
    b = ready
    b.radio.answers = False
    assert last(b, monkeypatch, capsys, "install") == (K.REFUSED, "NOTHING WAS WRITTEN.")
    b.radio.answers, b.radio.fault = True, (R.WRITE_OP, 20, "torn")
    code, t = last(b, monkeypatch, capsys, "install")
    assert code == K.UNKNOWN and t.startswith("WRITE INTERRUPTED")
    b.radio.answers = False
    code, t = last(b, monkeypatch, capsys, "recover")
    assert code == K.UNKNOWN and "NOT WHOLE" in t and "Run `recover`" in t and "NOTHING" not in t


@pytest.mark.parametrize("event", ["install_begin", "install_done", "install_mismatch"])
def test_a_full_disk(ready, monkeypatch, capsys, event):
    b, orig = ready, K.Kit.journal

    def journal(self, e, **kw):
        if e == event:
            raise OSError(28, "No space left on device")
        return orig(self, e, **kw)
    monkeypatch.setattr(K.Kit, "journal", journal)
    if event == "install_mismatch":
        crcs = F.Session.crcs
        monkeypatch.setattr(F.Session, "crcs", lambda s, m, p=None: [x ^ (s.writing and i == 200) for i, x in enumerate(crcs(s, m, p))])
    code, t = last(b, monkeypatch, capsys, "install")
    if event == "install_begin":
        assert code == K.REFUSED and t == "NOTHING WAS WRITTEN." and b.radio.images == b.images
    else:
        assert code == K.UNKNOWN and "Run `recover`" in t
    monkeypatch.undo()
    if event != "install_begin":
        assert b.go("recover") == (0, None) and b.radio.images == b.images


def test_ctrl_c_right_after_the_last_sector(ready, monkeypatch, capsys):
    import signal
    b, orig = ready, K.Kit.journal

    def journal(self, e, **kw):
        signal.raise_signal(signal.SIGINT)
        return orig(self, e, **kw)
    monkeypatch.setattr(K.Kit, "journal", journal)
    code, _ = last(b, monkeypatch, capsys, "install")
    assert code == 0 and b.kit.state() == "lab"


def test_a_port_that_cannot_be_closed_loses_no_result(ready, monkeypatch):
    orig = ready.radio.port

    def port(name=None):
        p = orig(name)
        p.close = lambda: (_ for _ in ()).throw(OSError(5, "gone"))
        return p
    monkeypatch.setattr(ready.radio, "port", port)
    assert ready.go("install") == (0, None) and ready.kit.state() == "lab"


def test_a_drive_that_is_not_there(monkeypatch, tmp_path):
    import ntpath
    monkeypatch.setattr(K.os, "path", ntpath)
    monkeypatch.setattr(ntpath, "exists", lambda p: False)
    with pytest.raises(K.Stop, match="NO_COPY"):
        K.same_disk("E:\\lrd\\a", str(tmp_path))


def test_status_says_when_the_package_was_changed(pkg, tmp_path, capsys):
    (pkg / "flash.py").write_text((pkg / "flash.py").read_text() + "\n")
    k = K.Kit(str(pkg), str(tmp_path / "w"))
    assert K.parse([]).run(k) == K.REFUSED and "PACKAGE FAIL" in capsys.readouterr().out


# ------------------------------------------------------------------ the way to FP3.1
def test_fp31_is_refused_until_it_is_frozen(ready):
    ready.go("install")
    n = ready.radio.sessions
    assert ready.go("recover", "--to", "fp31") == (K.REFUSED, "NO_TARGET") and ready.radio.sessions == n


def freeze(pkg, b):
    (pkg / "recovery").mkdir(exist_ok=True)
    (pkg / "recovery/fp31.bin").write_bytes(b)
    with open(pkg / "SHA256SUMS", "a") as f:
        f.write(f"{F.sha(b)}  recovery/fp31.bin\n")
    edit(pkg, "RECOVERY_MANIFEST.json", lambda d: d["targets"]["fp31"].update(status="FROZEN", sha256=F.sha(b), bytes=len(b)))


def test_the_way_to_a_frozen_fp31_image(pkg, tool, tmp_path):
    """A stand-in, or the image that LRD_FP31_IMAGE names. The radio keeps its own codec and everything in the data memory."""
    p = os.environ.get("LRD_FP31_IMAGE")
    new = Path(p).read_bytes() if p else F.RF_WORD + b"RadioFoundry\0DM-32UV\0" + os.urandom(689000)
    freeze(pkg, new)
    b = Bench(pkg, tool, tmp_path).ready()
    assert b.kit.problems() == []
    assert b.go("install") == (0, None)
    b.radio.fault = (R.WRITE_OP, 100, "torn")
    assert b.go("recover", "--to", "fp31")[0] == K.UNKNOWN
    b.radio.fault = None
    assert b.go("recover", "--to", "fp31") == (0, None)
    pm = b.radio.images["progmem"]
    assert pm[F.APP:F.APP + len(new)] == new and set(pm[F.APP + len(new):F.SLOT]) == {0xFF}
    assert pm[:F.APP] == b.images["progmem"][:F.APP] and pm[F.SLOT:] == b.images["progmem"][F.SLOT:] and b.radio.images["q128"] == b.images["q128"]
    assert b.go("recover") == (0, None) and b.radio.images == b.images                 # and from there to its own again


def test_a_superseded_or_marked_image_is_no_target(pkg, tmp_path):
    lab = (pkg / "firmware/m17link-lrd-lab.bin").read_bytes()
    freeze(pkg, lab + b"\0")
    k = K.Kit(str(pkg), str(tmp_path / "w"))
    assert any("laboratory's marks" in x for x in k.problems())
    b = F.RF_WORD + b"RadioFoundry\0DM-32UV\0" + bytes(5000)
    (pkg / "recovery/fp31.bin").write_bytes(b)
    edit(pkg, "RECOVERY_MANIFEST.json", lambda d: (d["targets"]["fp31"].update(sha256=F.sha(b), bytes=len(b)), d["refused_sha256"].update({F.sha(b): "t"})))
    assert any("superseded" in x for x in K.Kit(str(pkg), str(tmp_path / "w")).problems())


# ------------------------------------------------------------------ the port, without one
def test_no_way_to_a_real_port_from_here(built, tool, tmp_path):
    b = Bench(built, tool, tmp_path, real_gates=True)
    assert b.go("backup", "--pass", "1") == (K.REFUSED, "NO_HARDWARE") and b.asked == []


def test_a_port_that_another_program_holds_is_refused(built, tool, tmp_path, monkeypatch):
    """The lease of FP3.1 on a made-up name: nothing is opened."""
    monkeypatch.delenv("LRD_NO_HARDWARE")
    monkeypatch.setenv("M17LINK_RUN_DIR", str(tmp_path))
    sys.path.insert(0, str(built / "python"))
    try:
        from m17link.lease import hold_port
        b, opened = Bench(built, tool, tmp_path, real_gates=True), []
        st = tool.modules()[0]
        monkeypatch.setattr(st, "open_port", lambda *a: opened.append(a) or b.radio.port())
        name = str(tmp_path / "ttyLRDTEST")
        with hold_port(name, "gateway", "test"):
            assert b("backup", "--radio", "A", "--pass", "1", "--port", name) == (K.REFUSED, "PORT") and opened == []
        assert b("backup", "--radio", "A", "--pass", "1", "--port", name) == (0, None) and len(opened) == 1
        with hold_port(name, "gateway", "test"):                                       # and it was given back
            pass
    finally:
        sys.path.remove(str(built / "python"))


# ---------------------------------------------------------------- the launcher
def test_the_launcher_reads_only_its_own_variables():
    text = (PKG / "kit/LRD.ps1").read_text()
    assert set(re.findall(r"\$env:(\w+)", text)) == {"LRD_PYTHON"} and text.isascii()


@pytest.mark.skipif(not os.environ.get("LRD_PWSH"), reason="LRD_PWSH (a PowerShell 7) is not set")
def test_the_launcher_hands_over_arguments_and_exit_codes(pkg, tmp_path):
    at = tmp_path / "a folder"
    shutil.copytree(pkg, at)
    env = {**os.environ, "LRD_NO_HARDWARE": "1", "LRD_PYTHON": sys.executable, "LRD_WORK": str(tmp_path / "עבודה"), "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1", "POWERSHELL_TELEMETRY_OPTOUT": "1"}

    def run(*a):
        r = subprocess.run([os.environ["LRD_PWSH"], "-NoProfile", "-File", str(at / "LRD.ps1"), *a], env=env, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr
    code, out = run()
    assert code == 0 and "NEXT:" in out and "עבודה" in out
    code, out = run("verify")
    assert code == 0 and "PACKAGE PASS" in out
    assert run("nonsense")[0] == 2
    code, out = run("install", "--radio", "A", "--port", "COM4")
    assert code == 1 and "NOTHING WAS WRITTEN" in out
    code, out = run("capture", str(tmp_path / "c 1"), "--port", "COM4", "--hz", "433475000", "--mode", "quiet", "--seconds", "5")
    assert code == 1 and "laboratory image is installed" in out
