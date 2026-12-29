# SPDX-License-Identifier: MIT
"""The two bench packages (HOST, SIMULATION). M17_BENCH = the folder with both unpacked packages, as build_packages.py made them.
On Windows the packed Python and the .bat files are used as well. No port is ever opened: there is none."""
import hashlib
import html
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

sys.dont_write_bytecode = True          # as the launchers do (-B): a file that is not in the list makes the package refuse to run
ROOT = Path(os.environ["M17_BENCH"])
H, T = ROOT / "M17Link-FP31-HWG2-Cable-Check", ROOT / "M17Link-FP31-ST02-Read"
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="Windows only")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def pk(monkeypatch, tmp_path):
    """both programs with their own common.py, reports in tmp_path, 'on Windows', and a serial library that fails the test"""
    def go(kind):
        root = H if kind == "hwg2" else T
        monkeypatch.setitem(sys.modules, "common", load("common", root / "program/common.py"))
        m = load(kind, root / "program" / ("hwg2.py" if kind == "hwg2" else "st02run.py"))
        monkeypatch.setattr(m, "REAL", tmp_path / "real")
        monkeypatch.setattr(m, "DEMO", tmp_path / "demo")
        monkeypatch.setattr(m.c, "WINDOWS", True)
        return m
    yield go
    sys.path[:] = [p for p in sys.path if str(ROOT) not in p]


class Owner:
    """answers as the guide says; keeps every question"""

    def __init__(self, **say):
        self.asked, self.said, self.over, self.sign = [], [], say, "none"

    def say(self, t=""):
        self.said.append(t)
        for word, s in (("flashed red", "press"), ("WITHOUT END", "stuck"), ("did nothing", "none")):
            if t.startswith("[DEMO]") and "lamp" in t and word in t:
                self.sign = s

    def ask(self, q):
        self.asked.append(q)
        for k, v in self.over.items():
            if k.replace("_", " ") in q:
                return v.pop(0) if isinstance(v, list) else v
        for k, v in (("How many times", "10"), ("In EVERY run", "all ok"), ("The highest time", "3.1 2.4 5.0 6.2")):
            if k in q:
                return v
        if m := re.search(r"type exactly: (.+)", q):
            return m[1]
        if m := re.search(r"[Tt]ype '([^']+)'", q):
            return m[1]
        if m := re.search(r"Type (COM\d+)", q):
            return m[1]
        return self.sign if "What did the radio do" in q else "yes" if "tone too" in q else "ST02" if "ST02" in q else ""

    @property
    def text(self):
        return "\n".join(self.said)


# ── the packages ──
@pytest.mark.parametrize("root", [H, T])
def test_whole_and_nothing_that_does_not_belong(root):
    m = json.loads((root / "MANIFEST.json").read_text("utf-8"))
    files = {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file() and "reports" not in p.parts}
    assert set(files) == set(m["files"]) | {"MANIFEST.json", "SHA256SUMS.txt"}
    assert all(hashlib.sha256(files[n].read_bytes()).hexdigest() == f["sha256"] for n, f in m["files"].items())
    assert m["status"].startswith("NOT approved") and m["installs_firmware"] is False
    assert not [n for n, p in files.items() if p.suffix in (".bin", ".hex", ".elf") or p.stat().st_size in (764152, 714160, 689124, 764240, 1 << 20, 1 << 24)]
    real = [n for n in files if n.endswith(".bat") and re.search(r'" (real)\s', files[n].read_text("ascii"))]
    assert len(real) == 1 and real[0].startswith("ONLY_AFTER_APPROVAL/")
    assert not any("flash" in Path(n).name.lower() for n in files)


def test_the_reviewed_programs_are_the_reviewed_bytes():
    for root, n, want in ((H, "line_check.py", "5318795a"), (T, "st02_read.py", "3c21f6b3")):
        assert hashlib.sha256((root / "program/docs/fp31/bench-drafts" / n).read_bytes()).hexdigest().startswith(want)


def test_a_changed_missing_or_added_file_is_found(pk, tmp_path):
    c = pk("hwg2").c
    d = tmp_path / "p"
    (d / "reports").mkdir(parents=True)
    (d / "a").write_text("1")
    (d / "SHA256SUMS.txt").write_text(hashlib.sha256(b"1").hexdigest() + "  a\n")
    (d / "reports/x").write_text("mine")
    assert c.package_problems(d) == []
    (d / "b").write_text("2")
    assert c.package_problems(d) == ["not in the list: b"]
    (d / "a").write_text("x")
    assert "changed: a" in c.package_problems(d)
    (d / "a").unlink()
    assert "missing: a" in c.package_problems(d)


# ── HW-G2 ──
@pytest.mark.parametrize("kind,code,word", [("good", 0, "PASS, for this cable"), ("flash", 1, None), ("stuck", 1, None)])
def test_demo_hwg2(pk, tmp_path, kind, code, word):
    m, o = pk("hwg2"), Owner()
    if code:
        with pytest.raises(m.c.Stop, match="work stops here"):
            m.demo(kind, o.ask, o.say)
    else:
        assert m.demo(kind, o.ask, o.say) == 0 and word in o.text
    r = json.loads(next((tmp_path / "demo").rglob("line-*.json")).read_text())
    assert r["radio"] == "DEMO" and r["verdict"] == ("FAIL" if code else "PASS")
    if not code:
        assert [s["step"] for s in r["steps"]] == m.c.CABLE_STEPS
    if kind == "flash":
        assert [s["step"] for s in r["steps"] if not s["as_wanted"]] == [m.c.CABLE_STEPS[5]] and len(r["steps"]) == 6


@pytest.mark.parametrize("root,name", [(H, "hwg2"), (T, "st02run")])
def test_demo_and_preflight_load_no_serial_library(root, name, tmp_path):
    """in a clean Python: on Windows the packed one, elsewhere without site-packages"""
    py = [str(root / "python/python.exe")] if os.name == "nt" else [sys.executable, "-S"]
    code = (f"import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import {name} as m; d = Path(sys.argv[2]); m.DEMO = d; m.c.ROOT = d\n"
            "for f in ('demo', 'preflight'):\n try: m.main([f])\n except m.c.Stop as e: print(e)\n except EOFError: print('END OF INPUT')\n"
            "print('LOADED', sorted(x for x in sys.modules if 'serial' in x), [p for p in sys.path if 'serial' in p])\n"
            "try: import serial; print('THERE')\nexcept ImportError: print('ABSENT')")
    good = "\n".join(GOOD) if name == "hwg2" else "ST02\n\n\n10\nall ok\n3 2 5 6\n\n\n"
    r = subprocess.run([*py, "-I", "-B", "-X", "utf8", "-c", code, str(root / "program"), str(tmp_path)], input=good + "\n", capture_output=True, text=True, timeout=120)
    assert "END OF THE DEMONSTRATION" in r.stdout and "PREFLIGHT" in r.stdout and "LOADED [] []" in r.stdout and "ABSENT" in r.stdout, r.stdout[-1500:] + r.stderr


def test_demo_tells_a_wrong_answer(pk):
    m, o = pk("hwg2"), Owner(What_did=["what", "none"])
    with pytest.raises(m.lc.Stop):
        m.demo("good", o.ask, o.say)
    assert "sign was 'press', you answered 'none'" in o.text and o.text.count("flashed red") == 2


class Line:
    """a made-up serial library for the real path"""

    def __init__(self, m, bad=""):
        self.sim, self.opened = m.Sim(bad), 0
        me = self

        def make(*a, **k):
            me.opened += 1
            return me.sim.serial.Serial(*a, **k)
        self.serial = types.SimpleNamespace(Serial=make, serial_for_url=make)


def real_hwg2(m, monkeypatch, bad="", ports=None, **over):
    line, o = Line(m, bad), Owner(**over)
    seen = iter(ports or [{"COM7"}, set()])
    monkeypatch.setattr(m.pick_port, "__defaults__", (lambda: next(seen),))
    monkeypatch.setattr(m.c, "load_serial", lambda: line.serial)
    monkeypatch.setattr(m.lc.time, "sleep", lambda s: None)
    monkeypatch.setattr(m.lc.run, "__defaults__", (input, print, lambda s: None))

    def ask(q):
        line.sim.before(q)
        if m.lc.SIGN in q:
            o.sign, line.sim.sign = line.sim.sign, "none"
        return o.ask(q)
    try:
        return m.real(ask, o.say), line, o
    except Exception as e:
        return e, line, o


def test_real_hwg2_with_a_made_up_line_and_restart(pk, monkeypatch, tmp_path):
    m = pk("hwg2")
    code, line, o = real_hwg2(m, monkeypatch)
    assert code == 2 and line.opened == 62
    f = next((tmp_path / "real").glob("line-A-*.json"))
    assert json.loads(f.read_text())["port"] == "COM7"
    monkeypatch.setattr(m.c, "seconds_since_start", lambda: 1e9)
    with pytest.raises(m.c.Stop, match="not restarted"):
        m.after_restart(o.ask, o.say)
    monkeypatch.setattr(m.c, "seconds_since_start", lambda: -5)
    o.sign = "none"
    assert m.after_restart(o.ask, o.say) == 0
    c = pk("st02").c
    assert c.check_cable_report(f)["port"] == "COM7" and abs(c.check_cable_report(f)["finished"] - time.time()) < 60
    assert "line_check.py --radio" not in o.text and "One step is left" in o.text
    guide(H, o.asked)


@pytest.mark.parametrize("over,ports,why", [
    ({"type_exactly": "yes"}, None, "no approval"), ({"type_exactly": "I APPROVE HW-G2 RADIO A 2026-01-01"}, None, "no approval"),
    ({}, [set()], "Windows shows 0"), ({}, [{"COM1", "COM2"}], "Windows shows 2"), ({}, [{"COM7"}, {"COM7"}], "another cable"),
    ({"Type_COM7": "COM8"}, None, "not confirmed"), ({"dummy_load_above": "no"}, None, "not opened"), ({"What_did": "none"}, None, "Do not connect")])
def test_real_hwg2_stops_before_the_port(pk, monkeypatch, over, ports, why):
    e, line, _ = real_hwg2(pk("hwg2"), monkeypatch, ports=ports, **over)
    assert why in str(e) and line.opened == 0


def test_real_hwg2_a_flash_ends_it_and_it_is_not_repeated(pk, monkeypatch):
    m = pk("hwg2")
    e, line, _ = real_hwg2(m, monkeypatch, bad="flash")
    assert "work stops here" in str(e) and line.opened == 41          # control, 20 quiet ways, 20 that flash
    e, line, _ = real_hwg2(m, monkeypatch)
    assert "goes to review first" in str(e) and line.opened == 0


def test_a_fail_in_the_last_step_does_not_ask_for_the_restart(pk, monkeypatch):
    signs = ["press", "none", "none", "press"] + ["none"] * 6 + ["press"]
    e, _, o = real_hwg2(pk("hwg2"), monkeypatch, What_did=signs)
    assert "FAIL in the last step" in str(e) and "restart the PC" not in o.text.lower() + str(e).lower() and "RESTART" not in o.text


def test_an_interrupted_run_has_to_be_explained(pk, monkeypatch, tmp_path):
    m = pk("hwg2")
    monkeypatch.setattr(m.lc.time, "strftime", lambda f, *a, n=iter(range(100, 999)), s=time.strftime: s(f, *a) if "H%M%S" not in f else f"20261229-000{next(n)}")
    real = m.lc.run

    def cut(a, serial, ask, say, **k):
        def ask2(q):
            if "Put the USB end in" in q:
                raise KeyboardInterrupt
            return ask(q)
        return real(a, serial, ask=ask2, say=say, **k)
    monkeypatch.setattr(m.lc, "run", cut)
    line, o = Line(m), Owner(What_did=["press", "none"])
    seen = iter([{"COM7"}, set()] * 9)
    monkeypatch.setattr(m.pick_port, "__defaults__", (lambda: next(seen),))
    monkeypatch.setattr(m.c, "load_serial", lambda: line.serial)
    with pytest.raises(KeyboardInterrupt):
        m.real(o.ask, o.say)
    f = next((tmp_path / "real").glob("line-A-*.json"))
    assert json.loads(f.read_text())["verdict"] == "NOT FINISHED"
    for over, why in (({"by_itself": ""}, "no answer"), ({"by_itself": "no", "Why_was": ""}, "no answer")):
        with pytest.raises(m.c.Stop, match=why):
            m.real(Owner(**over).ask, print)
    assert not list((tmp_path / "real").glob("*.why.txt"))
    o = Owner(by_itself="no", Why_was="the phone rang", What_did=["press", "none"])
    with pytest.raises(KeyboardInterrupt):
        m.real(o.ask, o.say)
    guide(H, o.asked)
    assert f.with_suffix(".why.txt").read_text() == "no flash: the phone rang\n"
    o = Owner(by_itself="yes", Why_was="it flashed")
    with pytest.raises(m.c.Stop, match="counts as a FAIL"):
        m.real(o.ask, o.say)
    with pytest.raises(m.c.Stop, match="goes to review first"):
        m.real(Owner().ask, print)
    assert line.opened == 0


def test_a_flash_that_was_reported_never_ends_as_pass(pk, monkeypatch, tmp_path):
    """S8-91: a run to its end, RUN again, 'it flashed', and then AFTER_PC_RESTART"""
    m = pk("hwg2")
    e, _, o = real_hwg2(m, monkeypatch)
    f = next((tmp_path / "real").glob("line-A-*.json"))
    with pytest.raises(m.c.Stop, match="counts as a FAIL"):
        m.real(Owner(by_itself="yes", Why_was="it flashed").ask, print)
    monkeypatch.setattr(m.c, "seconds_since_start", lambda: 0)
    before = f.read_bytes()
    with pytest.raises(m.c.Stop, match="lamp flashed"):
        m.after_restart(Owner().ask, print)
    assert f.read_bytes() == before


def test_a_bad_self_test_stops_the_next_real_run(owner_files):
    m, d, _ = owner_files
    m.REAL.mkdir(parents=True, exist_ok=True)
    (m.REAL / "st02-read-1.json").write_text(json.dumps({"radio": {"radio": "A", "image": "installed", "uid": "0"}, "parts": {"hd_selftest": ["PASS", ""]}, "selftest": {"seen": "not good", "runs": 10}}))
    o = Owner()
    with pytest.raises(m.c.Stop, match="earlier self-test"):
        m.real(o.ask, o.say)


def test_times_with_a_comma_are_read(pk, tmp_path):
    m = pk("st02")
    for ms, seen in (("3,1 2,4 5,0 6,2", "good"), ("3.1, 2.4, 5.0, 6.2", "good"), ("3,2,5,6", "good"), ("20,1 2,4 5,0 6,2", "not good")):
        o = Owner(The_highest=ms)
        assert m.SelfTest(types.SimpleNamespace(ask=o.ask), tmp_path).questions()["seen"] == seen, ms


def test_no_byte_can_be_sent(pk):
    m = pk("hwg2")
    s = m.guarded(m.Sim().serial, lambda: None).Serial("X")
    with pytest.raises(m.c.Stop, match="no byte"):
        s.write(b"x")


def test_not_whole_or_not_windows_is_refused(pk, monkeypatch):
    m = pk("hwg2")
    monkeypatch.setattr(m.c, "package_problems", lambda: ["changed: program/hwg2.py"])
    e, line, _ = real_hwg2(m, monkeypatch)
    assert "not whole" in str(e) and not line.opened
    monkeypatch.setattr(m.c, "WINDOWS", False)
    e, line, _ = real_hwg2(m, monkeypatch)
    assert "Windows" in str(e) and not line.opened


# ── ST-02 ──
@pytest.mark.parametrize("kind,code,word", [("good", 0, "ALL PASS"), ("stray", 1, "without a signal: FAIL"), ("norestart", 2, "NOT COMPLETE")])
def test_demo_st02(pk, tmp_path, kind, code, word):
    m, o = pk("st02"), Owner()
    assert m.demo(kind, o.ask, o.say) == code and word in o.text
    assert json.loads(next((tmp_path / "demo").rglob("st02-read-*.json")).read_text())["radio"]["radio"] == "DEMO"


@pytest.mark.parametrize("over,word,seen", [
    ({"How_many": "0", "In_EVERY": "", "The_highest": ""}, "not run", "not run"), ({"How_many": "", "In_EVERY": "", "The_highest": ""}, "not run", "not run"), ({"How_many": "9"}, "only 9 of 10", "good"),
    ({"In_EVERY": "one row WRONG"}, "not good", "not good"), ({"The_highest": "3 2 41 6"}, "not good", "not good"), ({"The_highest": "3 2 5"}, "not good", "not good")])
def test_a_self_test_that_nobody_ran_or_that_was_not_good_does_not_count(pk, tmp_path, over, word, seen):
    m, o = pk("st02"), Owner(**over)
    assert m.demo("good", o.ask, o.say) == 2
    assert "hd_selftest: PASS" in o.text and "NOT COMPLETE" in o.text and "ALL PASS" not in o.text and word in o.text
    f = next((tmp_path / "demo").rglob("st02-read-*.json"))
    r = json.loads(f.read_text())
    assert r["selftest"]["seen"] == seen and r["parts"]["soft_reset"][0] == "PASS"
    del r["selftest"]                                       # the window closed before the answers
    f.write_text(json.dumps(r))
    assert m.selftest(f.parent, "DEMO", "demo") == "no answer" and m.three(f.parent, "DEMO", "demo", types.SimpleNamespace(say=lambda t: None)) == 2


def test_only_reading_and_one_restart_reach_the_port(pk):
    m = pk("st02")
    t = m.rd.st02.debug_tool(m.RF)
    sim = m.Sim(t, "good")
    link = m.link_class(t)(s=sim)
    link.version(), link.mem_arm(), link.mem_read(0x18003E38), link.mem_disarm()
    n = len(sim.asked)
    stop = sys.modules["common"].Stop
    for bad in (lambda: link.mem_write(0x18003E38, 1), lambda: link.pin(1, "low"), lambda: link.reboot(1, 0), lambda: link.request(t.CRASH, b"\0")):
        with pytest.raises(stop, match="was not sent"):
            bad()
    names = {v: k for k, v in vars(t).items() if k.isupper() and isinstance(v, int) and v < 256}
    for cmd in range(256):
        for p in (b"", b"\1", b"\xfe\1" + bytes(9), b"\xfe\2" + bytes(9), b"\1\0" + bytes(5)):
            if m.allowed(t, cmd, p):
                assert cmd in (t.VERSION, t.READ_MEM, t.INFO_CHIP), names.get(cmd)
    assert len(sim.asked) == n


APP = b"\x80\xc0\x20\x70" + hashlib.shake_128(b"a").digest(764148)


def stamp(m, seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000000Z", time.gmtime(time.time() + seconds))


@pytest.fixture
def owner_files(pk, monkeypatch, tmp_path):
    m = pk("st02")
    want = hashlib.sha256(APP).hexdigest()
    monkeypatch.setattr(m.c, "RECOVERY", (len(APP), want))
    d = tmp_path / "הקבצים שלי"
    (d / "backup/read1").mkdir(parents=True)
    (d / "backup/read2").mkdir()
    (d / "app.dat").write_bytes(APP)
    pm = b"\1" * 0xC000 + APP + b"\xff" * ((1 << 20) - 0xC000 - len(APP))
    q = bytearray(b"\xff" * (1 << 24))
    q[0x0B3000:0x0B3008], q[0x0B3FFF] = m.c.CAL_HEAD, 2
    for r in ("read1", "read2"):
        (d / "backup" / r / "progmem.bin").write_bytes(pm)
        (d / "backup" / r / "q128.bin").write_bytes(q)
    for r, a, b in (("read1", -3000, -2000), ("read2", -1900, -900)):
        (d / "backup" / r / "read.json").write_text(json.dumps({"radio": "A", "what": r, "started": stamp(m, a), "finished": stamp(m, b),
            "sha256": {n: hashlib.sha256((d / "backup" / r / n).read_bytes()).hexdigest() for n in ("progmem.bin", "q128.bin")}}))
    rep = {"radio": "A", "port": "COM7", "started": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 7200)), "finished": stamp(m, -3600), "verdict": "PASS",
           "steps": [{"step": s, "sign": "none", "as_wanted": True} for s in m.c.CABLE_STEPS]}
    (d / "line-A-20261229-120000.json").write_text(json.dumps(rep))
    return m, d, rep


def st02_answers(d, **more):
    return {"1._The_FP3": f'"{d / "app.dat"}"', "2._The_report": str(d / "line-A-20261229-120000.json"), "3._The_folder": str(d), **more}


def test_real_st02_with_a_made_up_radio(owner_files, monkeypatch, tmp_path):
    m, d, _ = owner_files
    t = m.rd.st02.debug_tool(m.RF)
    sim = m.Sim(t, "good")
    sim.IMAGE = APP
    monkeypatch.setitem(m.rd.IMAGES, "installed", m.c.RECOVERY)
    monkeypatch.setattr(m.c, "load_serial", lambda: None)
    made = m.link_class
    monkeypatch.setattr(m, "link_class", lambda tool: lambda port: made(tool)(s=sim))
    monkeypatch.setattr(m.rd.run, "__defaults__", (None, input, print, sim.sleep, lambda: sim.now))
    o = Owner(**st02_answers(d))
    assert m.real(o.ask, o.say, cables=lambda: {"COM7"}) == 0 and "ALL PASS" in o.text
    assert {k for k, _ in sim.asked} == {t.VERSION, t.READ_MEM, t.INFO_CHIP, t.CHIP_REG, t.REBOOT}
    assert m.result(o.ask, o.say) == 0
    guide(T, o.asked)
    sim2 = m.Sim(t, "stray")
    sim2.IMAGE = APP
    monkeypatch.setattr(m, "link_class", lambda tool: lambda port: made(tool)(s=sim2))
    monkeypatch.setattr(m.rd.run, "__defaults__", (None, input, print, sim2.sleep, lambda: sim2.now))
    assert m.real(o.ask, o.say, cables=lambda: {"COM7"}) == 1
    with pytest.raises(m.c.Stop, match="goes to review first"):
        m.real(o.ask, o.say, cables=lambda: {"COM7"})


def redo(d, r, **change):
    """the read.json of one read, made to fit its files again"""
    p = d / "backup" / r / "read.json"
    j = json.loads(p.read_text())
    j["sha256"] = {n: hashlib.sha256((d / "backup" / r / n).read_bytes()).hexdigest() for n in j["sha256"]}
    p.write_text(json.dumps({**j, **change}))


def wrong(name, d, rep):
    line = d / "line-A-20261229-120000.json"
    beside = lambda v, day: (d / "line-A-other.json").write_text(json.dumps({**rep, "verdict": v, "started": day}))
    if name == "newer unfinished":
        beside("NOT FINISHED", "2099-01-01T00:00:00")
    elif name == "a fail beside":
        beside("FAIL", "2000-01-01T00:00:00")
    elif name == "flash noted":
        line.with_suffix(".why.txt").write_text("FLASH: seen")
    elif name == "no finish":
        line.write_text(json.dumps({k: v for k, v in rep.items() if k != "finished"}))
    elif name == "no record":
        (d / "backup/read2/read.json").unlink()
    elif name == "copied read":
        (d / "backup/read2/read.json").write_bytes((d / "backup/read1/read.json").read_bytes())
    elif name == "overlap":
        redo(d, "read2", started=json.loads((d / "backup/read1/read.json").read_text())["started"])
    elif name == "changed since":
        redo(d, "read1", sha256={"progmem.bin": "0", "q128.bin": "0"})
    elif name == "one file twice":
        (d / "backup/read2/q128.bin").unlink()
        os.link(d / "backup/read1/q128.bin", d / "backup/read2/q128.bin")
    elif name == "two pages":
        for r in ("read1", "read2"):
            f = d / "backup" / r / "q128.bin"
            b = bytearray(f.read_bytes())
            b[0x0A7000:0x0A8000] = b[0x0B3000:0x0B4000]
            f.write_bytes(b)
            redo(d, r)
    q, p = d / "backup/read2/q128.bin", d / "backup/read2/progmem.bin"
    if name == "image":
        (d / "app.dat").write_bytes(APP[:-1] + b"\0" if APP[-1] else APP[:-1] + b"\1")
    elif name in ("DEMO", "B"):
        line.write_text(json.dumps({**rep, "radio": name}))
    elif name == "verdict":
        line.write_text(json.dumps({**rep, "verdict": "RESTART MISSING"}))
    elif name == "steps":
        line.write_text(json.dumps({**rep, "steps": rep["steps"][:-1]}))
    elif name == "not json":
        line.write_text("[]")
    elif name == "differ":
        q.write_bytes(b"\0" + q.read_bytes()[1:])
    elif name == "short":
        p.write_bytes(p.read_bytes()[:-1])
    elif name == "old":
        redo(d, "read1", started="2020-01-01T00:00:00.000000Z", finished="2020-01-01T00:10:00.000000Z")
    elif name == "radio B":
        for r in ("read1", "read2"):
            f = d / "backup" / r / "q128.bin"
            b = bytearray(f.read_bytes())
            b[0x0A7000:0x0A8000], b[0x0B3000:0x0B4000] = b[0x0B3000:0x0B4000], b"\xff" * 4096
            f.write_bytes(b)
            redo(d, r)


@pytest.mark.parametrize("name,why", [("image", "not the installed FP3"), ("DEMO", "radio DEMO"), ("B", "radio B"), ("verdict", "RESTART MISSING"), ("steps", "11 of 12"),
                                      ("not json", "not a report"), ("differ", "differ"), ("short", "bytes, not"), ("old", "older than"), ("radio B", "not radio A"),
                                      ("newer unfinished", "NOT FINISHED"), ("a fail beside", "other.json: FAIL"), ("flash noted", "lamp flashed"), ("no finish", "not a report"), ("no record", "no right read.json"),
                                      ("copied read", "not a second read"), ("overlap", "not two reads"), ("changed since", "about another read"), ("one file twice", "are one file"), ("two pages", "not where radio A")])
def test_real_st02_needs_right_files(owner_files, name, why):
    m, d, rep = owner_files
    wrong(name, d, rep)
    o = Owner(**st02_answers(d))
    m.c.load_serial = lambda: pytest.fail("the serial library was loaded")
    with pytest.raises(m.c.Stop, match="no port was opened"):
        m.real(o.ask, o.say, cables=lambda: {"COM7"})
    assert why in o.text


@pytest.mark.parametrize("text", ["COM7", "com4", " COM4 ", '"COM4"', "COM4:", "COM4.json", "C:COM4", "c: com4.txt", r"C:\x\COM12", "C:/x/com3.txt", r"\\.\COM12", r"\\?\COM12", "//./COM3", r"\??\COM3", "NUL", "con", "LPT1", r"C:\AUX\a.json", "COM\u00b2"])
def test_a_ports_name_is_never_a_file(owner_files, monkeypatch, text):
    m, d, _ = owner_files
    touched = []
    for n in ("check_image", "check_cable_report", "check_backups"):
        monkeypatch.setattr(m.c, n, lambda *a, n=n: touched.append(n))
    o = Owner(**{"1._The_FP3": text, "2._The_report": text, "3._The_folder": text})
    rows, got = m.files(m.c.Talk(d / "t", "x", o.ask, o.say))
    assert not touched and not got and all("not opened" in r[1] for r in rows)


def test_ordinary_paths_are_taken(pk):
    c = pk("st02").c
    for t in (r"C:\Users\me\COMPANY\line-A-1.json", r"D:\com port\x", r"C:\console\nullable.bin", r"\\server\share\a.bin"):
        assert str(c.typed_path(f'"{t}"')) == str(Path(t))


def test_real_st02_stops_for_words_and_port(owner_files):
    m, d, _ = owner_files
    m.c.load_serial = lambda: pytest.fail("the serial library was loaded")
    for over, ports, why in (({"type_exactly": "ok"}, {"COM7"}, "no approval"), ({"Was_anything": "a channel"}, {"COM7"}, "not fresh"), ({}, {"COM9"}, "Windows shows COM9"), ({}, set(), "no cable")):
        o = Owner(**st02_answers(d, **over))
        with pytest.raises(m.c.Stop, match=why):
            m.real(o.ask, o.say, cables=lambda: ports)


def test_preflight_st02_without_files_and_with(owner_files, monkeypatch):
    m, d, _ = owner_files
    monkeypatch.setattr(m.c, "this_computer", lambda: [(True, "made up")])
    monkeypatch.setattr(m.c, "ROOT", d)
    o = Owner()
    assert m.preflight(o.ask, o.say) == 2 and o.text.count("[MISSING]") == 3
    o = Owner(**st02_answers(d))
    assert m.preflight(o.ask, o.say) == 0 and "no approval" in o.text


# ── the guides ──
def guide(root, asked):
    codes = [html.unescape(x) for x in re.findall(r"<td><code>([^<]+)</code>", (root / "START_HERE_HE.html").read_text("utf-8"))]
    missing = [q for q in asked if not any(k in q for k in codes)]
    assert not missing, missing


@pytest.mark.parametrize("root", [H, T])
def test_every_launcher_and_file_in_the_guide_is_there(root):
    t = (root / "START_HERE_HE.html").read_text("utf-8")
    names = {p.name for p in root.rglob("*.bat")}
    assert set(re.findall(r"\w+\.bat", t)) == names


# ── the packed Python and the launchers ──
def bat(p, answers="", **env):
    r = subprocess.run(["cmd", "/c", str(p)], input=answers.encode(), capture_output=True, timeout=180, env={**os.environ, "M17_NOPAUSE": "1", **env})
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")


GOOD = ["dummy load", "inhibit on", "lamp filmed", "approved", "", "press", "yes", "", "none", "", "none", "press", "none", "none", "none", "", "none", "", "none", "", "none", "", "none", "none"]


@WINDOWS
def test_windows_launchers():
    code, out = bat(H / "2_DEMO.bat", "\n".join(GOOD) + "\n")
    assert code == 0 and "PASS, for this cable" in out, out
    code, out = bat(H / "2b_DEMO_BAD_CABLE.bat", "\n".join(GOOD[:12] + ["none", "press"] + ["none"] * 9) + "\n")
    assert code == 1 and "work stops here" in out, out
    code, out = bat(H / "2c_DEMO_STUCK_LINE.bat", "\n".join(GOOD[:8] + ["stuck"] * 3) + "\n")
    assert code == 1 and "work stops here" in out, out
    code, out = bat(H / "3_PREFLIGHT.bat")
    assert code == 0 and "ready" in out and "MISSING]" not in out and "plugged in now: none" in out, out
    for n, want in (("2_DEMO.bat", 0), ("2b_DEMO_STRAY_WRITE.bat", 1), ("2c_DEMO_NO_RESTART.bat", 2)):
        code, out = bat(T / n, "ST02\n\n\n10\nall ok\n3.1 2.4 5.0 6.2\n")
        assert code == want and "END OF THE DEMONSTRATION" in out, out
    code, out = bat(T / "3_PREFLIGHT.bat", "\nCOM4\n\\\\.\\COM4\n")
    assert code == 2 and "[OK] the package is whole" in out and out.count("[MISSING]") == 3 and out.count("not opened") == 2, out
    for root in (H, T):
        code, out = bat(root / "1_CHECK_PACKAGE.bat", M17_PREP_ARGS="-NoOpen")
        assert code == 0 and "0 problem(s)" in out, out


@WINDOWS
def test_windows_a_cable_is_found_in_the_registry(pk):
    """the same two trees as Windows keeps them, made under this user's own key"""
    import winreg as w
    c, top = pk("hwg2").c, r"Software\M17BenchTest"
    made = [top + x for x in ("", r"\ports", r"\usb", r"\usb\VID_1A86&PID_7523", r"\usb\VID_1A86&PID_7523\5&1", r"\usb\VID_1A86&PID_7523\5&1\Device Parameters",
                              r"\usb\VID_1A86&PID_7523\5&2", r"\usb\VID_1A86&PID_7523\5&2\Device Parameters", r"\usb\VID_1A86&PID_7523\5&3",
                              r"\usb\VID_0403&PID_6001", r"\usb\VID_0403&PID_6001\A", r"\usb\VID_0403&PID_6001\A\Device Parameters")]
    look = lambda: c.cables(w.HKEY_CURRENT_USER, top + r"\ports", top + r"\usb")
    assert look() == set()
    try:
        for k in made:
            w.CreateKey(w.HKEY_CURRENT_USER, k).Close()
        for k, name in ((made[5], "COM7"), (made[7], "COM8"), (made[11], "COM9")):
            with w.OpenKey(w.HKEY_CURRENT_USER, k, 0, w.KEY_WRITE) as h:
                w.SetValueEx(h, "PortName", 0, w.REG_SZ, name)
        with w.OpenKey(w.HKEY_CURRENT_USER, made[1], 0, w.KEY_WRITE) as h:
            assert look() == set()                          # known, and none plugged in
            w.SetValueEx(h, r"\Device\Serial2", 0, w.REG_SZ, "COM7")
            w.SetValueEx(h, r"\Device\VCP0", 0, w.REG_SZ, "COM9")
            assert look() == {"COM7"}                       # COM8 is not plugged in, COM9 is another maker's
    finally:
        for k in reversed(made):
            w.DeleteKey(w.HKEY_CURRENT_USER, k)


@WINDOWS
def test_windows_the_real_launchers_stop_without_approval_and_without_a_cable():
    day = time.strftime("%Y-%m-%d")
    code, out = bat(H / "ONLY_AFTER_APPROVAL/RUN_HW_G2_RADIO_A.bat", "yes\n")
    assert code == 1 and "no approval; no port was opened" in out, out
    code, out = bat(H / "ONLY_AFTER_APPROVAL/RUN_HW_G2_RADIO_A.bat", f"I APPROVE HW-G2 RADIO A {day}\n\n")
    assert code == 1 and "Windows shows 0" in out, out
    code, out = bat(H / "ONLY_AFTER_APPROVAL/AFTER_PC_RESTART.bat")
    assert code == 1 and "no report" in out, out
    code, out = bat(T / "ONLY_AFTER_APPROVAL/RUN_ST02_READ_RADIO_A.bat", f"I APPROVE ST-02-READ RADIO A {day}\n\n\n\n")
    assert code == 1 and "something is missing; no port was opened" in out, out
    code, out = bat(T / "ONLY_AFTER_APPROVAL/SHOW_RESULT.bat")
    assert code == 2 and "NOT COMPLETE" in out, out


@WINDOWS
def test_windows_the_packed_python_is_signed_and_its_serial_library_works():
    ps = f"$s = Get-AuthenticodeSignature -LiteralPath '{H / 'python/python.exe'}'; [string]$s.Status; $s.SignerCertificate.Subject"
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}      # PowerShell 7's, when the tests run under it
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, env=env)
    sig = r.stdout + r.stderr
    assert "Valid" in sig and "Python Software Foundation" in sig, sig
    code = "import sys; sys.path.insert(0, sys.argv[1]); import common as c; s = c.load_serial(); print(s.VERSION, 'cables', c.cables(), c.seconds_since_start() > 1)\ntry:\n s.Serial('COM77')\nexcept s.SerialException as e: print('no port', 'COM77' in str(e))"
    r = subprocess.run([str(H / "python/python.exe"), "-I", "-B", "-X", "utf8", "-c", code, str(H / "program")], capture_output=True, text=True)
    assert r.stdout.split("\n")[:2] == ["3.5 cables set() True", "no port True"], r.stdout + r.stderr
