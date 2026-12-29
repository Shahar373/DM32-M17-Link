# SPDX-License-Identifier: MIT
"""SIMULATION. st02_read.py with the pinned debug tool; every memory command is answered by the firmware's own C code (guard.c is Session 8's evidence).
M17LINK_DRAFT_TREE = the patched RadioFoundry tree of the image, with build/m17link-*/flags;
M17LINK_DRAFT_RF = a RadioFoundry clone (default: rf beside the tree). line_check.py against a made-up port."""
import argparse
import ctypes
import importlib.util
import json
import os
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


rd = load("st02_read", HERE.parent / "st02_read.py")
lc = load("line_check", HERE.parent / "line_check.py")
TREE = os.environ.get("M17LINK_DRAFT_TREE")
FLASH = bytes(range(256)) * 3000


@pytest.fixture(scope="module")
def fw(tmp_path_factory):
    if not TREE:
        pytest.skip("M17LINK_DRAFT_TREE is not set")
    t, d = Path(TREE), tmp_path_factory.mktemp("fw")
    flags = next(t.glob("build/m17link-*/flags")).read_text().replace("\\", "")
    defs = [f for f in flags.split() if re.match(r"-D(CONFIG_|M17|HAL)", f) and '"' not in f and "HAL_BOARD" not in f]
    assert "-DCONFIG_M17LINK_TX_GUARD=1" in defs
    (d / "board0.c").write_text("const char board[16384];")
    inc = [f"-I{t / p}" for p in ("core", ".", "hal", "drivers", "tests/host", "tests/host/stubs")]
    subprocess.run(["cc", "-shared", "-fPIC", "-std=gnu11", "-w", "-D__attribute__(x)=", *defs, "-DHAL_BOARD_HOST=1", *inc, "-o", str(d / "fw.so"),
                    str(HERE / "guard.c"), str(d / "board0.c"), str(t / "core/debuglink/debuglink_chipreg.c"), str(t / "core/debuglink/dl_mem.c")], check=True)
    (d / "tools").mkdir()
    tool = subprocess.run(["git", "-C", os.environ.get("M17LINK_DRAFT_RF") or str(t.parent / "rf"), "show", "56417e3e:tools/rfoundry_debug.py"], capture_output=True, check=True)
    (d / "tools/rfoundry_debug.py").write_bytes(tool.stdout)
    return ctypes.CDLL(str(d / "fw.so")), rd.st02.debug_tool(d)


class Radio:
    def __init__(self, fw, uid=0x11223344):
        self.lib, self.t = fw
        self.now, self.up, self.uid, self.codec, self.during, self.kinds, self.out, self.asked = 0.0, 20.0, uid, "049", None, set(), bytearray(), set()

    def sleep(self, s):
        self.now += s
        self.up += s
        if self.during:
            self.during(self)

    in_waiting = property(lambda self: len(self.out))

    def read(self, n=1):
        got, self.out = bytes(self.out[:n]), self.out[n:]
        return got

    def close(self):
        pass

    def write(self, f):
        import struct
        t, cmd, p = self.t, f[2], f[6:6 + (f[4] | f[5] << 8)]
        self.asked.add(cmd)
        if cmd == t.CHIP_REG:
            out = ctypes.create_string_buffer(400)
            n = self.lib.ask(p, len(p), out, ctypes.c_uint32(int(self.now * 1000) + 1))
            self.kinds.add(("read", "write", "set", "clear", "arm", "disarm", "pin")[p[1]])
            ans = out.raw[:n]
        elif cmd == t.VERSION:
            ans = b"\0" + f"features=DEBUGLINK\ngit=56417e3e\ncodec={self.codec}\nuptime_ms={int(self.up * 1000)}\n".encode()
        elif cmd == t.READ_MEM:
            addr, size = struct.unpack("<IH", p)
            ans = b"\0" + struct.pack("<I", addr) + FLASH[addr - rd.st02.APP_BASE:][:size]
        elif cmd == t.INFO_CHIP:
            ans = b"\0" + struct.pack("<IH3IIBBHBB", 0, 0, self.uid, 5, 6, 0, 0, 0, 0, 0, 0) + bytes([t.CHIP_HRC7000])
        elif cmd == t.REBOOT:
            self.up, ans = 0.0, b"\0"
        else:
            ans = b"\x01"
        self.out += t.frame(cmd | 0x80, f[3], ans)


def poke(lib, addr, value):
    """what a stray write by the modem or codec would do: it does not pass the cable"""
    lib.poke(ctypes.c_uint32(addr), ctypes.c_uint32(value))


@pytest.fixture
def session(fw, tmp_path, monkeypatch):
    import hashlib
    monkeypatch.setitem(rd.IMAGES, "installed", (len(FLASH), hashlib.sha256(FLASH).hexdigest()))

    def go(radio, name="M17Link-FP3-X-MERGED-RADIO-A.bin", which="A", **k):
        (tmp_path / name).write_bytes(FLASH)
        a = argparse.Namespace(radio=which, image="installed", report=False, parts=k.get("parts"), port="X", merged=None if k.get("app") else str(tmp_path / name), app=str(tmp_path / name) if k.get("app") else None, rf="", out=str(tmp_path / "o"), minutes=k.get("minutes", 10))
        said = []
        code = rd.run(a, open_link=lambda: fw[1].DebugLink(s=radio), ask=lambda q: "ST02" if "ST02" in q else k.get("answer", ""), say=said.append, sleep=radio.sleep, clock=lambda: radio.now)
        return code, "\n".join(said)
    return go


def test_the_three_parts_pass_against_the_real_guard_and_nothing_is_written(fw, session):
    r = Radio(fw)
    code, said = session(r)
    assert code == 2 and "idle            PASS" in said and "soft_reset      PASS" in said and "fm_rx           NOT RUN" in said
    assert r.kinds == {"read", "arm", "disarm"}
    assert r.asked == {fw[1].VERSION, fw[1].READ_MEM, fw[1].INFO_CHIP, fw[1].CHIP_REG, fw[1].REBOOT} | (r.asked & {fw[1].GET_VIEW, fw[1].LINK_HOLD})


@pytest.mark.parametrize("addr,word", [(0x18003E38, "FAIL"), (0x18007EEC, "FAIL"), (0x180057A8, "FAIL"), (0x180067A4, "FAIL"), (0x180055A8, "PASS"), (0x18000EA8, "PASS")])
def test_one_changed_word_is_found_and_judged_by_its_range(fw, session, addr, word):
    r, done = Radio(fw), []

    def stray(radio):
        if not done and radio.now > 200:
            done.append(1)
            poke(fw[0], addr, int(addr * 2654435761) & 0xFFFFFFFF | 1)
    r.during = stray
    code, said = session(r, parts="idle")
    assert f"idle: {word}" in said and f"0x{addr:08X}"[:9] in said and code == (1 if word == "FAIL" else 2)


def test_a_writing_part_of_the_old_program_is_still_refused(fw):
    r = Radio(fw)
    link = fw[1].DebugLink(s=r)
    link.mem_arm()
    with pytest.raises(fw[1].DebugLinkError, match="refused"):
        link.mem_write(0x18003E38, 1)


def test_wrong_radio_codec_late_start_restart_and_short_run(fw, session):
    with pytest.raises(rd.Stop, match="own merged file"):
        session(Radio(fw), name="M17Link-FP3-X-MERGED-RADIO-B.bin")
    r = Radio(fw); r.codec = "050"
    with pytest.raises(rd.Stop, match="codec"):
        session(r)
    r = Radio(fw); r.up = 1000
    with pytest.raises(rd.Stop, match="on for more"):
        session(r)
    with pytest.raises(rd.Stop, match="serial number"):
        pass
        session(type("Z", (Radio,), {"write": lambda s, f: zero_uid(s, f)})(fw, uid=0))
    r = Radio(fw); r.during = lambda x: setattr(x, "up", 1.0)
    with pytest.raises(rd.Stop, match="restarted"):
        session(r, parts="idle")
    assert "idle            SHORT" in session(Radio(fw), parts="idle", minutes=1)[1]


def test_a_restart_that_did_not_happen_is_no_pass(fw, session):
    class Deaf(Radio):
        def write(self, f):
            up = self.up
            Radio.write(self, f)
            self.up = up if f[2] == self.t.REBOOT else self.up
    said = session(Deaf(fw), parts="soft_reset")[1]
    assert "soft_reset      NOT RUN" in said and "did not restart" in said


def test_the_bare_application_and_the_sector_buffers_hint(fw, session, tmp_path):
    r = Radio(fw)
    r.during = lambda x: poke(fw[0], 0x180057A8, int(x.now) | 1)
    said = session(r, name="app.bin", app=True, parts="idle")[1]
    assert "idle            FAIL" in said and "Do not repeat it" in said
    rec = json.loads(next((tmp_path / "o").glob("*.json")).read_text())
    assert rec["radio"]["codec_bytes"].startswith("NOT compared") and "stray write" in rd.PARTS["hd_selftest"][2]
    bad = Radio(fw)
    bad.write = lambda f, w=bad.write: w(f) if f[2] != fw[1].READ_MEM else bad.out.extend(fw[1].frame(f[2] | 0x80, f[3], b"\0" + f[6:10] + bytes(f[10] | f[11] << 8)))
    with pytest.raises(rd.Stop, match="does not run this file"):
        session(bad, name="app.bin", app=True)


def zero_uid(s, f):
    if f[2] == s.t.INFO_CHIP:
        s.out += s.t.frame(f[2] | 0x80, f[3], b"\0" + bytes(30) + bytes([s.t.CHIP_HRC7000]))
    else:
        Radio.write(s, f)


def test_one_radios_pass_does_not_complete_the_others(fw, session, tmp_path):
    assert "idle            PASS" in session(Radio(fw), parts="idle")[1]
    said = session(Radio(fw, uid=0x99), name="M17Link-FP3-X-MERGED-RADIO-B.bin", which="B", parts="soft_reset")[1]
    assert "idle            NOT RUN" in said and "soft_reset      PASS" in said
    with pytest.raises(rd.Stop, match="different radios"):
        session(Radio(fw, uid=0x99), parts="idle")


# ── line_check.py ──
class Port:
    log = []

    def __init__(self, port=None, baud=0, **k):
        self.__dict__.update(port=port, dtr=True, rts=True)
        if port:
            self.open()

    def open(self):
        Port.log.append(("open", self.dtr, self.rts))

    def close(self):
        Port.log.append(("close",))

    def write(self, b):
        raise AssertionError("no byte may be sent")

    def __setattr__(self, k, v):
        self.__dict__[k] = v
        if k == "break_condition":
            Port.log.append(("low", v))


GOOD = ["press", "none", "none", "press"] + ["none"] * 7
ALL = ("dummy load", "inhibit on", "lamp filmed", "approved")


def line(tmp_path, signs, promises=ALL):
    Port.log.clear()
    seen, words, low = iter(signs), iter(promises), []
    ser = types.SimpleNamespace(Serial=Port, serial_for_url=Port)

    def ask(q):
        return next(words) if "Type '" in q else next(seen) if lc.SIGN in q else "yes" if "tone too" in q else ""
    code = lc.run(argparse.Namespace(port="X", radio="A", out=str(tmp_path)), ser, ask=ask, say=lambda s: None,
                  sleep=lambda s: low.append(s) if Port.log and Port.log[-1] == ("low", True) else None)
    assert next(seen, None) is None
    return code, low, record(tmp_path)


def record(p):
    return json.loads(next(p.glob("line-*.json")).read_text())


def test_line_check_good_and_every_bad_step(tmp_path):
    code, low, rec = line(tmp_path / "g", GOOD)
    assert code == 2 and rec["verdict"] == "RESTART MISSING" and low == [0.2] and rec["tone_heard_in_control_by_hand"] is True
    opens = [e[1:] for e in Port.log if e[0] == "open"]
    assert opens == [(False, False)] * 21 + [(True, True)] * 40 + [(False, False)] and Port.log.count(("close",)) == 62
    for i in [i for i, s in enumerate(GOOD) if s == "none"]:
        for sign in ("press", "stuck"):
            bad = list(GOOD)
            bad[i] = sign
            code, _, rec = line(tmp_path / f"{i}{sign}", bad)
            assert code == 1 and rec["verdict"] == "FAIL" and rec["steps"][i]["sign"] == sign


def test_no_setting_is_asked_for():
    assert not any("tone is on" in q or "volume" in q for _, q in lc.PROMISES)


def test_line_check_after_the_restart(tmp_path):
    for sign, want in (("none", "PASS"), ("press", "FAIL"), ("stuck", "FAIL")):
        d = tmp_path / sign
        line(d, GOOD)
        Port.log.clear()
        a = argparse.Namespace(radio="A", after_restart=str(next(d.glob("line-*.json"))))
        assert lc.after_restart(a, ask=lambda q: sign, say=lambda s: None) == (want != "PASS") and record(d)["verdict"] == want and not Port.log
        with pytest.raises(lc.Stop):
            lc.after_restart(a, ask=lambda q: "none")


def test_line_check_without_its_controls_or_promises(tmp_path):
    with pytest.raises(lc.Stop, match="Do not connect"):
        line(tmp_path / "a", ["none"])
    assert not Port.log and record(tmp_path / "a")["verdict"] == "CANNOT JUDGE"
    with pytest.raises(lc.Stop, match="cannot judge"):
        line(tmp_path / "b", ["press", "none", "none", "none"])
    assert record(tmp_path / "b")["verdict"] == "CANNOT JUDGE"
    with pytest.raises(lc.Stop, match="not opened"):
        line(tmp_path / "c", [], promises=("dummy load", "no"))
    assert not Port.log


@pytest.mark.skipif(os.name == "nt", reason="the refusal is for other systems")
def test_line_check_is_for_windows_only(capsys):
    assert lc.main(["--port", "X", "--radio", "A"]) == 1 and "Windows" in capsys.readouterr().err
