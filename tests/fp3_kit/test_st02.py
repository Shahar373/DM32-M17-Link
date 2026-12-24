# SPDX-License-Identifier: MIT
"""The ST-02 program against a made-up radio (SIMULATION): the real RadioFoundry debug tool and its frames, a fake serial port behind it."""
import argparse
import hashlib
import importlib.util
import json
import struct
import subprocess

import pytest

import conftest

spec = importlib.util.spec_from_file_location("st02", conftest.ROOT / "tools/fp3-kit/st02/st02.py")
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)
MERGED = bytes(range(256)) * 3000
REAL_APP_SHA256 = st.APP_SHA256
st.APP_SHA256 = hashlib.sha256(MERGED[:st.APP_BYTES]).hexdigest()      # the made-up radio's application stands for the accepted one


@pytest.fixture(scope="module")
def tool(tmp_path_factory):
    rf = tmp_path_factory.mktemp("rf")
    (rf / "tools").mkdir()
    for repo in (conftest.RF, conftest.ROOT / "firmware/_work/rf", conftest.ROOT):
        p = subprocess.run(["git", "-C", str(repo), "show", "56417e3e:tools/rfoundry_debug.py"], capture_output=True) if repo.is_dir() else None
        if p and p.returncode == 0:
            (rf / "tools/rfoundry_debug.py").write_bytes(p.stdout)
            return st.debug_tool(rf)
    pytest.skip("RadioFoundry at 56417e3e is not in this clone")


class Radio:
    """RAM, program flash and the debug link's commands that st02 uses. Anything else it is asked is recorded in .odd"""

    def __init__(self, tool):
        self.tool, self.ram, self.odd, self.writes, self.now, self.up, self.armed = tool, {}, [], [], 0.0, 0.0, False
        self.flash, self.frames, self.during, self.out = MERGED, 0, None, bytearray()

    def sleep(self, seconds):
        self.now += seconds
        self.up += seconds
        if self.during:
            self.during(self)

    def byte(self, a):
        return self.ram.get(a, (a * 7) & 0xFF)

    # ── the port ──
    @property
    def in_waiting(self):
        return len(self.out)

    def read(self, n=1):
        got, self.out = bytes(self.out[:n]), self.out[n:]
        return got

    def close(self):
        pass

    def write(self, f):
        t = self.tool
        cmd, seq, n = f[2], f[3], f[4] | f[5] << 8
        p = f[6:6 + n]
        ok = b"\0"
        if cmd == t.VERSION:
            ans = ok + f"features=FM,DEBUGLINK,HOSTLINK\ngit=56417e3e\ncodec=049\nuptime_ms={int(self.up * 1000)}\n".encode()
        elif cmd == t.READ_MEM:
            addr, size = struct.unpack("<IH", p)
            off = addr - st.APP_BASE
            ans = ok + struct.pack("<I", addr) + self.flash[off:off + size]
        elif cmd == t.INFO_CHIP:
            ans = ok
        elif cmd == t.REBOOT:
            self.up = 0.0
            ans = ok
        elif cmd == t.CHIP_REG and p[1] == t.MEM_OP_ARM:
            self.armed, ans = True, ok
        elif cmd == t.CHIP_REG and p[1] == t.MEM_OP_DISARM:
            self.armed, ans = False, ok
        elif cmd == t.CHIP_REG and p[1] == t.MEM_OP_READ and self.armed:
            _, _, w, addr, count = struct.unpack("<BBBIB", p)
            ans = ok + bytes(self.byte(addr + i) for i in range(w * count))
        elif cmd == t.CHIP_REG and p[1] == t.MEM_WRITE_OPS["write"] and self.armed:
            _, _, w, addr, value = struct.unpack("<BBBII", p)
            self.writes.append((addr, w))
            self.ram.update({addr + i: b for i, b in enumerate(struct.pack("<I", value)[:w])})
            ans = ok + struct.pack("<I", value)
        else:
            self.odd.append((cmd, p))
            ans = b"\x01"
        self.out += t.frame(cmd | 0x80, seq, ans)


def session(tool, tmp_path, radio, parts=None, answers=None, merged=MERGED, minutes=10, monkeypatch=None):
    path = tmp_path / "M17Link-FP3-TRX-5ea1b0d-MERGED-RADIO-B.bin"
    path.write_bytes(merged)
    tool_link = tool.DebugLink
    if not hasattr(tool_link, "chip_stub"):
        tool_link.chip = lambda self: {"token": 0x12345678}
        tool_link.view = lambda self, sections=None: {"m17v.rx_frames": str(self.s.frames)}
        tool_link.chip_stub = True
    a = argparse.Namespace(report=False, parts=parts, port="COM4", merged=str(path), rf="", out=str(tmp_path / "out"), minutes=minutes)
    said = []
    code = st.run(a, open_link=lambda: tool_link(s=radio), ask=lambda q: "ST02" if "ST02" in q else (answers or {}).get(q.split()[0], "yes" if "yes" in q else ""),
                  say=said.append, sleep=radio.sleep, clock=lambda: radio.now)
    return code, "\n".join(said)


def inside_free(writes):
    return writes and all(any(lo <= a and a + w <= hi for lo, hi in st.FREE) for a, w in writes)


def test_the_parts_that_can_run_now_pass_and_the_verdict_stays_partial(tool, tmp_path):
    r = Radio(tool)
    code, said = session(tool, tmp_path, r)
    assert code == 2 and "ST-02: PARTIAL" in said and "hd_live_rx" in said and "hd_data_rx" in said
    assert inside_free(r.writes) and not r.odd
    assert st.verdict(tmp_path / "out")[1] == dict.fromkeys(st.NOW, "PASS")
    assert len(r.writes) == sum(hi - lo for lo, hi in st.FREE) // 4


@pytest.mark.parametrize("where", [st.FREE[0][0] + 5, st.FREE[1][1] - 1, st.SECTOR[0] + 100])
def test_one_changed_byte_stops_the_session(tool, tmp_path, where):
    r = Radio(tool)
    r.during = lambda x: x.ram.__setitem__(where, x.byte(where) ^ 1)
    code, said = session(tool, tmp_path, r)
    assert code == 1 and "ST-02: FAIL" in said and f"0x{where:08X}" in said
    assert "hd_selftest: PASS" not in said


def test_a_change_in_the_codec_tables_is_only_noted(tool, tmp_path):
    r = Radio(tool)
    r.during = lambda x: x.ram.__setitem__(st.CODEC[0] + 8, x.byte(st.CODEC[0] + 8) ^ 1)
    code, said = session(tool, tmp_path, r, parts="idle")
    assert code == 2 and "idle: PASS" in said and "codec tables" in said


def test_a_pattern_lost_in_the_restart_fails(tool, tmp_path):
    r = Radio(tool)
    r.during = lambda x: x.up == 8 and x.ram.clear()
    code, said = session(tool, tmp_path, r, parts="soft_reset")
    assert code == 1 and "after the restart" in said


def test_a_restart_by_itself_voids_the_session(tool, tmp_path):
    r = Radio(tool)
    r.during = lambda x: setattr(x, "up", 1.0)
    with pytest.raises(st.Stop, match="restarted"):
        session(tool, tmp_path, r, parts="idle")


def test_another_firmware_gets_no_write(tool, tmp_path):
    r = Radio(tool)
    r.flash = MERGED[:-1] + b"\x00"
    with pytest.raises(st.Stop, match="does not run this file"):
        session(tool, tmp_path, r)
    assert not r.writes


def test_another_application_is_refused_even_if_the_radio_runs_it(tool, tmp_path):
    r = Radio(tool)
    r.flash = bytes(MERGED[:100]) + b"\x00" + MERGED[101:]
    with pytest.raises(st.Stop, match="does not hold the application"):
        session(tool, tmp_path, r, merged=r.flash)
    assert not r.writes


def test_the_pinned_application_is_the_accepted_candidate():
    c = json.loads((conftest.ROOT / "tools/fp3-kit/candidate.json").read_text(encoding="utf-8"))["bidirectional"]
    assert c["image_sha256"] in (None, REAL_APP_SHA256)


def test_reception_without_a_frame_does_not_count_and_short_runs_do_not_count(tool, tmp_path):
    code, said = session(tool, tmp_path, Radio(tool), parts="m17_3200_rx")
    assert code == 2 and "decoded no M17 voice frame" in said
    r = Radio(tool)
    r.during = lambda x: setattr(x, "frames", x.frames + 500)
    code, said = session(tool, tmp_path, r, parts="m17_3200_rx")
    assert "m17_3200_rx: PASS" in said
    code, said = session(tool, tmp_path, Radio(tool), parts="idle", minutes=1)
    assert "idle: SHORT" in said and st.verdict(tmp_path / "out")[1]["idle"] == "SHORT"


def test_the_wrong_debug_tool_is_refused(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools/rfoundry_debug.py").write_text("print('x')\n")
    with pytest.raises(st.Stop, match="not the checked version"):
        st.debug_tool(tmp_path)
