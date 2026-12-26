# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""HOST: the CPS audit's statements (docs/fp31/s3/CPS_AUDIT.md) on the firmware's own codeplug, journal and transfer code and a simulated flash.
The reader is tools/fp3/radio_config.py; writes exist only here, against that simulated flash."""
from __future__ import annotations

import binascii
import ctypes
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import zlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/fp3"))
import radio_config as rc  # noqa: E402

TREE = pathlib.Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr"))
CC = shutil.which("gcc") or shutil.which("cc")
if CC is None or not (TREE / "core/cps/cps_fast.c").exists():
    pytest.skip("no C compiler or no prepared firmware tree", allow_module_level=True)

EE = 0x700000
UHF = 433_475_000
HEB = "בית"


def build(out, *flags, extra=()):
    h, c = TREE / "tests/host", TREE / "core"
    src = ["cps/cps_fast", "cps/cps_lz4", "cps/cps_openfw", "codeplug/codeplug", "codeplug/codeplug_kv", "codeplug/codeplug_tag", "codeplug/codeplug_records",
           "settings/settings", "storage/storage", "m17/m17_codeplug", "m17/m17_frame", "fec/conv", "fec/golay", *extra]
    r = subprocess.run([CC, "-shared", "-fPIC", "-std=gnu99", "-O1", "-g", "-U_FORTIFY_SOURCE", "-fgnu89-inline", "-D__attribute__(x)=", "-Wl,-z,defs", "-I", c, "-I", h,
                        "-I", h / "out/gen", "-I", TREE / "hal", "-I", TREE / "drivers", "-DCONFIG_AIR=1", "-DCONFIG_M17=1", "-DCONFIG_TFTP=0", "-DCONFIG_TFTP_IDDB=0", *flags,
                        "-o", out, ROOT / "tests/fp31_firmware/native/cps_core.c", h / "sim/sim_flash.c", *(c / f"{s}.c" for s in src)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]
    so = ctypes.CDLL(str(out))
    so.c_flash.restype = ctypes.c_void_p
    so.c_units.restype = ctypes.c_uint32
    return so


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    return build(tmp_path_factory.mktemp("cps") / "cps.so")


class Radio:
    def __init__(self, so, staged=False):
        self.so, self.now, self.ops, self.after = so, 1000, [], None
        so.c_boot(2 if staged else 1)

    def flash(self, a=0, n=0x1000000):
        return ctypes.string_at(self.so.c_flash() + a, n)

    def poke(self, a, b):
        ctypes.memmove(self.so.c_flash() + a, bytes(b), len(b))

    def cmd(self, body):
        out = ctypes.create_string_buffer(1024)
        self.now += 5
        self.so.c_clock(self.now & 0xFFFFFFFF)
        self.ops.append(body[0])
        n = self.so.c_cmd(bytes(body), len(body), out, self.now & 0xFFFFFFFF)
        return out.raw[:n]

    def exchange(self, q):
        """The debug link's framing around the real command."""
        assert binascii.crc_hqx(q[2:-2], 0xFFFF) == struct.unpack("<H", q[-2:])[0] and len(q) - 8 <= 64
        p = self.cmd(q[6:-2])
        body = bytes([q[2] | 0x80, q[3]]) + struct.pack("<H", len(p)) + p
        r = b"\xA5\x5A" + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF))
        if self.after:
            self.after(len(self.ops))
        return r

    def ch(self, n, name="Ch", hz=UHF, power=1, dmr=0, rx_only=0, bw25=0):
        return self.so.c_set_channel(n, name if isinstance(name, bytes) else name.encode("latin-1"), hz, hz, dmr, power, rx_only, bw25)

    def m17(self, n, name, power=1, can=0, dst="ALL"):
        return self.so.c_set_m17(n, name.encode(), UHF, power, can, dst.encode())

    def zone(self, i, name, chans):
        return self.so.c_set_zone(i, name.encode("latin-1"), (ctypes.c_uint16 * 80)(*chans), len(chans))

    def get(self, n):
        name, v = ctypes.create_string_buffer(17), (ctypes.c_uint32 * 10)()
        return (name.value, list(v)) if self.so.c_channel(n, name, v) else None

    def read(self):
        r = rc.Reader(self.exchange)
        return rc.decode(r.image()), r


@pytest.fixture
def radio(lib):
    return Radio(lib)


def full(radio):
    for n in range(1, 13):
        assert radio.ch(n, f"FM {n}", hz=145_000_000 + n * 12_500, power=n % 5, bw25=n & 1, rx_only=n == 4)
    assert radio.m17(130, "M17 home", power=4, can=3, dst="N0AAA") and radio.m17(131, "M17 all")
    assert radio.ch(1024, "Last", dmr=1, power=255)
    assert radio.zone(0, "Home", [130, 131, 1]) and radio.zone(1, "FM", list(range(1, 13)))
    assert radio.so.c_set_contact(1, b"Group", 0, 9, 0) and radio.so.c_set_contact(5, b"Friend", 1, 1234567, 0)
    assert radio.so.c_set_contact(7, b"N0BBB", 0x86, 0x1234, 0x5678)
    assert radio.so.c_set_list(2, b"List", (ctypes.c_uint16 * 32)(1, 5), 2)
    assert radio.so.c_call(b"N0CALL") and radio.so.c_ident(1234567, b"RADIO")


def test_the_map_is_the_boards():
    board = (TREE / "boards/dm32/board.c").read_text()
    here = (ROOT / "tests/fp31_firmware/native/cps_core.c").read_text()
    for f in ("settings_addr", "settings_size", "journal_addr", "openfw_eeprom", "openfw_flash", "openfw_end", "native_addr", "native_size"):
        assert re.search(rf"\.{f} = (\w+)", board)[1] == re.search(rf"\.{f} = (\w+)", here)[1]
    assert ".staging_addr" not in board and '"500mW", "1W", "2.5W", "5W", "8W"' in board and '"5W", "9W"' in board and re.search(r"\.power_default = 1,", board)


def test_the_reader_says_what_the_radio_says_and_writes_nothing(radio):
    full(radio)
    before, units = radio.flash(), radio.so.c_units()
    d, r = radio.read()
    assert radio.flash() == before and radio.so.c_units() == units and set(radio.ops) == {rc.INFO, rc.SUMS, rc.READ}
    assert d["shown_by_radio"] and len(d["channels"]) == 15 and d["callsign"] == "N0CALL" and d["radio_name"] == "RADIO" and d["dmr_id"] == 1234567
    for c in d["channels"]:
        name, v = radio.get(c["number"])
        assert name == c["name"].encode("latin-1") and v[:2] == [c["rx_hz"], c["tx_hz"]]
        assert v[4] == (255 if c["power_level"] is None else c["power_level"]) and bool(v[5]) == c["rx_only"]
        assert (v[6] == 6) == (c["mode"] == "m17") and (c["mode"] == "m17" or v[2] == (c["mode"] == "dmr"))
    m = next(c for c in d["channels"] if c["number"] == 130)
    assert (m["can"], m["destination"], m["power_name"]) == (3, "N0AAA", "8W")
    assert [z["channels"] for z in d["zones"]] == [[130, 131, 1], list(range(1, 13))]
    assert [(c["index"], c["type"]) for c in d["contacts"]] == [(1, "group"), (5, "private"), (7, "m17")]
    assert d["rx_lists"][0]["contacts"] == [1, 5]
    json.dumps(d)
    # what it costs on the cable: 115200 baud, both ways, without the radio's own time
    print("read:", r.requests, "requests,", r.wire, "bytes,", round(r.wire * 10 / 115200, 2), "s")
    again = rc.Reader(radio.exchange)
    again.image(known=r_image(radio))
    assert again.requests < 12


def r_image(radio):
    return radio.flash(EE, rc.BLOCKS[-1] + rc.BLOCK)


def test_the_reader_cannot_ask_for_a_write():
    for op in range(3, 256):
        with pytest.raises(PermissionError):
            rc.request(op, b"", 0)


def test_the_reader_notices_a_change_a_damaged_buffer_and_a_busy_radio(radio):
    full(radio)
    radio.after = lambda n: n == 20 and radio.ch(1, "Changed")
    with pytest.raises(rc.ReadError):
        radio.read()
    radio.after = None
    ok = radio.cmd

    def damaged(body):              # what a modem that writes into the sector buffer would do: READ is wrong, SUMS is not
        p = ok(body)
        return p[:8] + b"\0\0\0\0" + p[12:] if body[0] == rc.READ else p
    radio.cmd = damaged
    with pytest.raises(rc.ReadError, match="buffer"):
        radio.read()
    radio.cmd = ok
    assert radio.so.c_buffer(1)
    with pytest.raises(rc.ReadError, match="busy"):
        radio.read()
    radio.so.c_buffer(0)
    radio.read()


def test_five_power_levels(radio):
    for lvl in range(5):
        assert radio.ch(lvl + 1, power=lvl) and radio.flash(EE + 0x3790 + 56 * lvl + 0x19, 1)[0] == rc.power_byte(lvl) == (1, 3, 6, 8, 10)[lvl]
    assert radio.ch(6, power=255) and radio.flash(EE + 0x3790 + 56 * 5 + 0x19, 1) == b"\0"
    seen = []
    for byte in range(256):
        radio.poke(EE + 0x3790 + 0x19, [byte])
        v = radio.get(1)[1][4]
        assert v == (255 if rc.power_level(byte) is None else rc.power_level(byte))
        seen.append(v)
    assert seen[:11] == [255, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4] and set(seen[11:]) == {4}      # an unknown byte is full power


def test_tones_are_the_radios(radio):
    assert radio.ch(1)
    words = [*range(0x0000, 0x10000, 37), 0x1230, 0x0670, 0x2541, 0x3000, 0x3001, 0x0299, 0x0300, 0x8023, 0xC023, 0x8754, 0xC754, 0x8088, 0xFFFF]
    kinds = set()
    for w in words:
        radio.poke(EE + 0x3790 + 0x20, struct.pack("<HH", w, w ^ 0x4000))
        v = (ctypes.c_uint32 * 4)()
        assert radio.so.c_tones(1, v)
        for k, t in ((0, rc.tone(w)), (2, rc.tone(w ^ 0x4000))):
            want = [None, f"{v[k + 1] / 10:.1f}", f"D{v[k + 1]:03o}N", f"D{v[k + 1]:03o}I"][v[k]]
            assert t == want, hex(w)
            kinds.add(v[k])
    assert kinds == {0, 1, 2, 3}
    radio.poke(EE + 0x3790 + 0x20, struct.pack("<HH", 0x1230, 0x8023))
    c = radio.read()[0]["channels"][0]
    assert (c["rx_tone"], c["tx_tone"]) == ("123.0", "D023N") and bytes.fromhex(c["record"]) == radio.flash(EE + 0x3790, 56)


def test_the_digest_follows_the_configuration_and_nothing_else(radio):
    full(radio)
    first = radio.read()[0]["digest"]
    assert radio.so.c_kv(0x0301, b"SECRETSECRET", 12)           # another entry of the settings area
    radio.poke(EE + 0x7590, b"\x11" * 56)                       # the live VFO
    assert radio.read()[0]["digest"] == first
    assert radio.ch(2, "FM 2", hz=145_025_000, power=3) and radio.read()[0]["digest"] != first
    second = radio.read()[0]["digest"]
    assert radio.m17(131, "M17 all", can=7) and radio.read()[0]["digest"] != second


def test_the_radio_takes_equal_names(radio):
    """So a number, and not a name, is the reference."""
    assert radio.ch(1, "Same") and radio.ch(2, "Same") and radio.zone(0, "Z", [2, 1]) and radio.zone(1, "Z", [1])
    assert radio.so.c_set_contact(1, b"Same", 0, 9, 0) and radio.so.c_set_contact(2, b"Same", 0, 10, 0)
    radio.so.c_boot(0)
    d, _ = radio.read()
    assert d["shown_by_radio"] and [c["name"] for c in d["channels"][:2]] == ["Same"] * 2 and d["zones"][0]["channels"] == [2, 1] and len(d["contacts"]) == 2


def stored_name(radio, raw):
    radio.poke(EE + 0x3790, raw.ljust(16, b"\xFF"))
    radio.so.c_boot(0)


def test_what_blocks_hebrew_names(radio):
    assert radio.ch(1) and not radio.so.c_foreign()              # the first edit also stores the radio's six built-in channels
    assert all(radio.so.c_delete(n) for n in range(2, 7))
    ok = {t: bool(radio.so.c_name_ok(t.encode().ljust(16, b"\xFF"))) for t in (chr(c) for c in range(0x5D0, 0x5EB))}
    assert [t for t, v in ok.items() if v] == list("נסעףפץצקרשת")                      # 11 of 27: the others' second byte is 0x90..0x9F
    for raw in (HEB.encode(), HEB.encode("iso8859-8"), "Café".encode("latin-1"), "中文".encode(), b"\x89\x8a"):
        assert bool(radio.so.c_name_ok(raw.ljust(16, b"\xFF"))) == rc.name_ok(raw.ljust(16, b"\xFF"))
    stored_name(radio, HEB.encode())            # UTF-8: a radio with this one channel shows none
    assert radio.so.c_foreign() and radio.so.c_source() == 1 and not radio.read()[0]["shown_by_radio"]
    raw = "בית ספר תיכון א".encode("iso8859-8")                # one byte a letter: 15 letters, kept, and never hidden
    stored_name(radio, raw)
    assert not radio.so.c_foreign() and radio.get(1)[0] == raw and radio.read()[0]["shown_by_radio"]
    assert all(radio.so.c_name_ok(bytes([a, b, c]).ljust(16, b"\xFF")) for a in range(0xE0, 0xFB) for b in range(0xE0, 0xFB, 5) for c in (0xE0, 0xFA))


def test_the_radio_itself_hides_the_codeplug_after_hebrew_utf8_names(radio):
    """The firmware's own editor call does not check a name either: the check comes at the next start."""
    for n in range(1, 9):
        assert radio.ch(n)
    for n in range(1, 3):
        assert radio.ch(n, HEB.encode())
    radio.so.c_boot(0)
    assert radio.so.c_foreign()
    assert radio.ch(3) == 0                     # and it writes nothing until the owner decides


@pytest.mark.parametrize("bad,hidden", [(2, False), (3, True)])
def test_the_quarter_rule(radio, bad, hidden):
    for n in range(1, 8 + bad + 1):
        assert radio.ch(n, HEB.encode() if n <= bad else "ok")
    radio.so.c_boot(0)
    assert bool(radio.so.c_foreign()) == hidden == (not radio.read()[0]["shown_by_radio"])


def test_both_zone_layouts(radio):
    for n in range(1, 21):
        assert radio.ch(n)
    assert radio.zone(0, "New", range(1, 21)) and radio.so.c_zone_capacity() == 80 and radio.flash(EE + 0x806F, 1)[0] <= 4
    old = b"".join(n.ljust(16, b"\xFF") + struct.pack("<16H", *c) for n, c in ((b"A", range(1, 17)), (b"B", [3, 4] + [0] * 14)))
    radio.poke(EE + 0x8010, b"\x03" + b"\0" * 31 + old + b"\xFF" * 200)      # the 16-channel records; byte 0x806F is then a name's padding
    radio.so.c_boot(0)
    assert radio.so.c_zone_capacity() == 16
    d, _ = radio.read()
    assert d["zone_channels_max"] == 16 and [z["channels"] for z in d["zones"]] == [list(range(1, 17)), [3, 4]]
    assert not radio.zone(0, "A", range(1, 18)) and radio.zone(0, "A", [1, 2])     # 17 refused; the layout never changes by itself


def test_how_many_m17_channels_fit(radio):
    n = 0
    while radio.m17(n + 1, f"M {n}"):
        n += 1
    assert n == 255 == 4080 // 16
    d, _ = radio.read()
    assert d["settings_area"] == {"state": "valid", "bytes": 4080, "max": 4080, "secrets": 0} and sum(c["mode"] == "m17" for c in d["channels"]) == 255


def test_a_renamed_base_record_loses_its_m17_part(radio):
    """The tag is tied to the name: a writer that changes one of the two leaves a channel that only receives."""
    assert radio.m17(1, "Both")
    stored_name(radio, b"Renamed")
    c = radio.read()[0]["channels"][0]
    assert c["mode"] == "dmr" and c["rx_only"] and c["stale_tag"] and radio.get(1)[1][5:7] == [1, 0]


def test_a_damaged_tag_is_read_as_the_radio_reads_it(radio):
    """S8-16. Every length to 17, the low six flag bits, five kinds, right and wrong name check, on every shape of base record. The radio is the judge."""
    shapes = [(0, 0), (0, 1), (1, 0), (1, 1)]                           # (DMR, receive only)
    wrong, seen, cut = [], 0, set()
    for dmr, only in shapes:
        assert radio.ch(1, "Tagged", dmr=dmr, rx_only=only)
        base, check = radio.get(1)[1], rc.name_check(b"Tagged")
        for kind in (0, 1, 5, 6, 0xFF):
            for flags in range(64):
                for ok in (True, False):
                    whole = bytes([kind, 0xFF]) + struct.pack("<H", check ^ (not ok)) + bytes([flags]) + bytes(range(1, 13))
                    for n in range(1, 18):
                        assert radio.so.c_kv(0x0400, whole[:n], n)
                        v, sec = radio.get(1)[1], radio.flash(EE + 0xE000, 0x1000)
                        image = bytearray(r_image(radio)) if not seen else image
                        image[0xE000:0xF000] = sec
                        image[0x3780 + 16:0x3780 + 72] = radio.flash(EE + 0x3780 + 16, 56)
                        c = rc.decode(bytes(image))["channels"][0]
                        seen += 1
                        if (bool(v[5]), v[6]) != (c["rx_only"], c.get("kind", 0)):
                            wrong.append((dmr, only, kind, flags, ok, n, v[5], c["rx_only"]))
                        if ok and kind == 6 and flags & 4 and 5 <= n < 9:       # a fallback is announced and cut off: no tag at all
                            cut.add((v == base, c.get("stale_tag"), c["mode"] == ("dmr" if dmr else "fm")))
    assert seen == 4 * 5 * 64 * 2 * 17 and cut == {(True, True, True)} and not wrong, (len(wrong), wrong[:5])


def test_secrets_are_counted_and_not_shown(radio):
    assert radio.ch(1) and radio.so.c_kv(0x0301, b"SECRETSECRET", 12) and radio.so.c_kv(0x1900, b"\0\1\1\0\0TRAFFICKEY", 15)
    d, _ = radio.read()
    assert d["settings_area"]["secrets"] == 2
    assert "SECRET" not in json.dumps(d) and "TRAFFIC" not in json.dumps(d) and b"SECRET".hex() not in json.dumps(d)


# ---- writes, on the simulated flash only ----

def write(radio, blocks, staged=0):
    """The existing write. Returns the first status that was not OK."""
    st = radio.cmd(bytes([3, staged]))[0]
    for a, data in blocks:
        s = b"\xF0" + b"".join([b"\xFF"] * ((rc.BLOCK - 15) // 255)) + bytes([(rc.BLOCK - 15) % 255]) + data        # one run of literals
        st = st or radio.cmd(b"\4" + struct.pack("<IBHI", a, 1, len(s), zlib.crc32(data)))[0]
        for i in range(0, len(s), 61):
            st = st or radio.cmd(b"\5" + struct.pack("<H", i) + s[i:i + 61])[0]
        st = st or radio.cmd(b"\6")[0]
        if st:
            return st
    st = radio.cmd(b"\7")[0]
    for _ in range(80 if staged else 0):
        radio.so.c_tick(radio.now)
    return st


def changed(radio):
    """A rename of an M17 channel and a zone: blocks 0x3000, 0x8000 and 0xE000, as (address, old, new)."""
    assert radio.m17(1, "Old") and radio.ch(2) and radio.zone(0, "Old", [1, 2])
    old = r_image(radio)
    assert radio.m17(1, "New", can=5) and radio.zone(0, "New", [2])
    new = r_image(radio)
    radio.poke(EE, old)
    radio.so.c_boot(0)
    return [(a, old[a:a + 4096], new[a:a + 4096]) for a in range(0, 0x10000, 4096) if old[a:a + 4096] != new[a:a + 4096]]


def test_without_the_gate_writes_are_open_and_there_is_no_staged_one(radio):
    ch = changed(radio)
    assert rc.Reader(radio.exchange).info() == {"staging": False, "writable": True, "image_end": 0x800000, "stage_blocks": 0}
    assert radio.cmd(bytes([3, 1])) == b"\7\3"          # staged: refused, no staging area
    assert write(radio, [(a, n) for a, _, n in ch]) == 0       # nobody was asked on the radio
    assert radio.get(1)[0] == b"New"


def test_a_cut_leaves_whole_blocks_but_a_mixed_configuration(radio):
    ch = changed(radio)
    assert [a for a, _, _ in ch] == [0x3000, 0x8000, 0xE000]
    before = radio.flash()
    start = radio.so.c_units()
    assert write(radio, [(a, n) for a, _, n in ch]) == 0
    total, mixed, states = radio.so.c_units() - start, 0, set()
    for cut in [*range(1, total, max(1, total // 400)), total]:
        radio.poke(0, before)
        radio.so.c_boot(0)
        radio.so.c_cut(cut)
        write(radio, [(a, n) for a, _, n in ch])
        radio.so.c_boot(0)
        got = tuple(0 if radio.flash(EE + a, 4096) == o else 1 if radio.flash(EE + a, 4096) == n else 2 for a, o, n in ch)
        assert 2 not in got, (cut, got)                 # a block is old or new
        states.add(got)
        mixed += len(set(got)) > 1
    assert states == {(0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, 1)} and mixed
    # in the middle state the renamed M17 channel is a receive-only DMR one: it cannot transmit by mistake, and it does not work
    radio.poke(0, before)
    radio.poke(EE + ch[0][0], ch[0][2])
    radio.so.c_boot(0)
    assert radio.get(1)[1][5:7] == [1, 0]
    # writing the same blocks again finishes it: whole blocks, so a repeat is harmless
    assert write(radio, [(a, n) for a, _, n in ch]) == 0 and radio.get(1)[1][5:8] == [0, 6, 5]


def test_a_staging_area_makes_the_whole_write_old_or_new(lib):
    """PROPOSAL: the existing staged mode, with the map this board does not have today."""
    radio = Radio(lib, staged=True)
    ch = changed(radio)
    i = rc.Reader(radio.exchange).info()
    assert i["staging"] and i["stage_blocks"] == 63 >= len(rc.BLOCKS)
    before, start = radio.flash(), radio.so.c_units()
    assert write(radio, [(a, n) for a, _, n in ch], staged=1) == 0 and radio.get(1)[1][5:8] == [0, 6, 5]
    total, states = radio.so.c_units() - start, set()
    for cut in [*range(1, total, max(1, total // 400)), total]:
        radio.poke(0, before)
        radio.so.c_boot(0)
        radio.so.c_cut(cut)
        write(radio, [(a, n) for a, _, n in ch], staged=1)
        radio.so.c_boot(0)
        states.add(tuple(radio.flash(EE + a, 4096) == n for a, _, n in ch))
    assert states == {(False,) * 3, (True,) * 3}


def test_a_host_that_goes_silent_ends_the_session(radio):
    ch = changed(radio)
    assert radio.cmd(bytes([3, 0]))[0] == 0
    assert radio.cmd(b"\4" + struct.pack("<IBHI", 0x3000, 1, 100, 0))[0] == 0
    assert not radio.so.c_buffer(1)                     # meanwhile no setting can be saved through the shared buffer
    radio.so.c_tick(radio.now + 10_001)
    assert radio.so.c_buffer(1) and radio.flash(EE + 0x3000, 4096) == ch[0][1]


def test_the_published_numbers_are_these():
    d = json.loads((ROOT / "docs/fp31/s3/data/cps_limits.json").read_text())
    assert d["power_levels"]["stored_bytes"]["levels"] == [rc.power_byte(i) for i in range(5)] and d["power_levels"]["uhf"] == list(rc.POWER)
    assert d["power_levels"]["vhf"] == list(rc.POWER_VHF) and d["m17_channel"]["max"] == 255


def test_a_short_answer_is_a_read_error(radio):
    """S7's finding S3-4: a well-formed READ answer that is too short ends as ReadError, whatever its length."""
    full(radio)
    for n in range(13):
        def exchange(q, n=n):
            r = radio.exchange(q)
            if q[6] != rc.READ:
                return r
            body = r[2:4] + struct.pack("<H", 1 + n) + r[6:7 + n]
            return b"\xA5\x5A" + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF))
        with pytest.raises(rc.ReadError):
            rc.Reader(exchange).image()
