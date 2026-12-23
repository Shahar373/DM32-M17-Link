# SPDX-License-Identifier: MIT
"""The offline storage check against the firmware's own code (HOST, SYNTHETIC): RadioFoundry's storage.c, codeplug.c and codeplug_kv.c at the
pinned revision, with this tree's overlays of those files, compiled for this computer and started on the same 16 MiB images."""
import importlib.util
import random
import re
import shutil
import struct
import subprocess
import sys
import zlib

import pytest

import conftest

spec = importlib.util.spec_from_file_location("fp3_storage", conftest.KITDIR / "kit/fp3_storage.py")
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)

FILES = ("core/storage/storage.c", "core/codeplug/codeplug.c")

HARNESS = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "codeplug/codeplug.h"
#include "codeplug/codeplug_kv.h"
#include "storage/storage.h"
#include "board.h"
void storage_lock(void) {}
void storage_unlock(void) {}
static uint8_t *img;
static unsigned writes, erases;
static bool f_init(void) { return true; }
static bool f_read(uint32_t a, void *b, uint32_t n) { if ((uint64_t)a + n > (16u << 20)) return false; memcpy(b, img + a, n); return true; }
static bool f_write(uint32_t a, const void *b, uint32_t n) { writes++; for (uint32_t i = 0; i < n; i++) img[a + i] &= ((const uint8_t *)b)[i]; return true; }
static bool f_erase(uint32_t a) { erases++; memset(img + a, 0xFF, 4096); return true; }
/* boards/dm32/board.c */
static const hal_flash_map_t map = { .settings_addr = 0x711000u, .settings_size = 0x8000u, .journal_addr = 0x719000u,
	.openfw_eeprom = 0x700000u, .openfw_flash = 0x720000u, .openfw_end = 0xF00000u, .native_addr = 0xF00000u, .native_size = 0x100000u };
static hal_flash_t flash = { .init = f_init, .size = 16u << 20, .erase_size = 4096, .read = f_read, .write = f_write, .erase = f_erase, .map = &map };
static band_t bands[] = { { 136000000, 174000000, true }, { 400000000, 480000000, true } };
const board_t board = { .name = "t", .bands = bands, .band_count = 2, .power_count = 9, .flash = &flash };
int main(int argc, char **argv) {
	img = malloc(16u << 20);
	for (int i = 1; i < argc; i++) {
		FILE *f = fopen(argv[i], "rb");
		if (!f || fread(img, 1, 16u << 20, f) != (16u << 20)) return 2;
		fclose(f);
		writes = erases = 0;
		storage_init();
		int region = storage_region();
		unsigned w = writes, e = erases;
		codeplug_init();
		uint16_t len, entries;
		int kv = codeplug_kv_info(&len, &entries);
		printf("%d %d %u %d %d\n", region, codeplug_foreign(), w + e != 0, codeplug_source() == CODEPLUG_OPENFW, kv);
	}
	return 0;
}
"""


# ---- images -------------------------------------------------------------------------------------------
def slot(seq=1, payload=b"abc", commit=True):
    r = bytearray(b"\xff" * 256)
    r[:12] = b"OSET" + struct.pack("<IHH", seq, 1, len(payload))
    r[12:12 + len(payload)] = payload
    r[12 + len(payload):16 + len(payload)] = struct.pack("<I", zlib.crc32(bytes(r[:12 + len(payload)])))
    if commit:
        r[252:] = b"\0\0\0\0"
    return bytes(r)


def journal(done=False):
    h = b"OJNL" + struct.pack("<II", 0x700000, zlib.crc32(b"\xff" * 4096))
    return h + struct.pack("<I", zlib.crc32(h)) + (b"\0" if done else b"\xff")


def patch(data=b"hello", pending=True):
    h = b"OJN2" + struct.pack("<II", 0x700100, len(data))
    return h + struct.pack("<I", zlib.crc32(h + data)) + b"\xff" * 4 + (b"\xff" if pending else b"\0") + b"\xff" * 3 + data


def kv(version=1, good=True):
    data = struct.pack("<HH", 0x8D17, 3) + b"xyz"
    return b"RFKV" + bytes([version, 16]) + struct.pack("<HI", len(data), zlib.crc32(data) ^ (not good)) + b"\xff" * 4 + data


def channel(name=b"Kanal", freq=b"\x00\x00\x50\x43"):
    r = bytearray(b"\xff" * 56)
    r[:16] = (name + b"\xff" * 16)[:16]
    r[16:24] = freq * 2
    return bytes(r)


def codeplug(records, bank=0):
    at = 0x703780 if bank == 0 else 0x720000 + 0x7B1B0 + (bank - 1) * (16 + 128 * 56)
    bits = bytearray(16)
    out = {}
    for k, r in enumerate(records):
        bits[k // 8] |= 1 << (k % 8)
        out[at + 16 + k * 56] = r
    return dict(out, **{}) | {at: bytes(bits)}


ASKEW = random.Random(1)
CASES = {
    "blank": {},
    "one record": {0x711000: slot()},
    "records and a torn one": {0x711000: slot(), 0x711100: slot(2, commit=False)},
    "only a torn one": {0x711000: slot(commit=False)},
    "cut inside the magic": {0x711000: b"OS"},
    "bits on their way to the magic": {0x711000: b"\x4f\x7b"},
    "another maker's bytes": {0x711200: b"\x01\x02\x03\x04"},
    "another maker's, at the ring's end": {0x718F00: ASKEW.randbytes(256)},
    "ours beside another's": {0x711000: slot(), 0x715000: ASKEW.randbytes(300)},
    "our journal header, done": {0x719000: journal(True)},
    "our journal header, pending": {0x719000: journal(False)},
    "a patch waiting": {0x719000: patch(), 0x711000: slot()},
    "a patch cut short": {0x719000: b"OJN2\x00\x01"},
    "journal header with bytes after it": {0x719000: journal(True), 0x719800: b"junk"},
    "another's journal": {0x719000: b"data of the maker's"},
    "copy sector only": {0x71A000: b"x"},
    "copy sector under our header": {0x719000: journal(True), 0x71A000: b"x"},
    "data outside the guarded area only": {0x700000: ASKEW.randbytes(64), 0x71B000: b"z", 0x710000: b"cal"},
    "kv": {0x70E000: kv()},
    "kv newer": {0x70E000: kv(2)},
    "kv damaged": {0x70E000: kv(good=False)},
    "kv area holds other bytes": {0x70E000: ASKEW.randbytes(32)},
    "three channels": codeplug([channel(), channel(b"Two"), channel(b"Caf\xe9")]),
    "a channel in bank 3": codeplug([channel()], 3),
    "four good one bad": codeplug([channel()] * 4 + [channel(b"\x01\x02")]),
    "three good one bad": codeplug([channel()] * 3 + [channel(b"\x01\x02")]),
    "no names": codeplug([channel(b"")]),
    "bad frequencies": codeplug([ASKEW.randbytes(56) for _ in range(8)]),
    "erased records marked in use": codeplug([b"\xff" * 56] * 8),
    "utf-8 name": codeplug([channel("ערוץ".encode("latin-1", "replace")), channel("中文".encode())]),
    "a zone": {0x708010: b"\x01", 0x708030: b"Home" + b"\xff" * 12 + b"\x01\x00"},
    "a bad zone": {0x708010: b"\x01", 0x70806F: b"\x07", 0x708030: b"\x07\x07\x07"},
    "an rx list too long": {0x720000 + 0x8D620: b"\x40"},
    "an rx list": {0x720000 + 0x8D620: b"\x02", 0x720000 + 0x8D6A0: b"Friends"},
    "kv version 0": {0x70E000: kv(0)},
    "an rx list at its limit": {0x720000 + 0x8D620: bytes([33]), 0x720000 + 0x8D6A0: b"Friends"},
    "an rx list one past it": {0x720000 + 0x8D620: bytes([34]), 0x720000 + 0x8D6A0: b"Friends"},
    "random everywhere": {0x700000: ASKEW.randbytes(0x20000)},
}


def image(parts):
    q = bytearray(b"\xff") * st.SIZE
    for at, b in parts.items():
        q[at:at + len(b)] = b
    return bytes(q)


# random images: pieces from the cases, several at once, with bytes changed
for n in range(60):
    parts = {}
    for name in ASKEW.sample(sorted(CASES), ASKEW.randint(1, 4)):
        parts |= CASES[name]
    for at in ASKEW.sample(sorted(parts), min(len(parts), ASKEW.randint(0, 2))):
        b = bytearray(parts[at])
        b[ASKEW.randrange(len(b))] ^= 1 << ASKEW.randrange(8)
        parts[at] = bytes(b)
    CASES[f"mixed {n}"] = parts


@pytest.fixture(scope="module")
def firmware(rf, tmp_path_factory):
    d = tmp_path_factory.mktemp("fw")
    commit = conftest.NEED[0]
    z = subprocess.run(["git", "-C", str(rf), "archive", "--format=tar", commit, "core", "drivers", "hal"], check=True, capture_output=True).stdout
    subprocess.run(["tar", "xf", "-"], cwd=d, input=z, check=True)
    for p in sorted((conftest.ROOT / "firmware/overlays").glob("*.patch")):
        if any(f"+++ b/{f}" in p.read_text(encoding="utf-8", errors="replace") for f in FILES):
            subprocess.run(["git", "apply", *[f"--include={f}" for f in FILES], str(p)], cwd=d, check=True, capture_output=True)
    (d / "t.c").write_text(HARNESS)
    src = ["t.c", "core/codeplug/codeplug.c", "core/codeplug/codeplug_kv.c", "core/codeplug/codeplug_tag.c", "core/codeplug/dmr_iddb.c", "core/storage/storage.c"]
    r = subprocess.run(["gcc", "-std=gnu99", "-g", "-fsanitize=address,undefined", "-D__attribute__(x)=", "-DM17LINK_COLD=", "-Icore", "-Idrivers", "-Ihal", "-o", "t", *src, "-lm"], cwd=d, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return d


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("gcc"), reason="needs gcc; the port is the same Python on every computer")
def test_the_check_says_what_the_firmware_does(firmware):
    names = list(CASES)
    for i, n in enumerate(names):
        (firmware / f"{i}.img").write_bytes(image(CASES[n]))
    out = subprocess.run([str(firmware / "t"), *[f"{i}.img" for i in range(len(names))]], cwd=firmware, check=True, capture_output=True, text=True).stdout.split("\n")
    kvs = {"EMPTY": 0, "VALID": 1, "BAD": 2, "NEWER": 3}
    header = (firmware / "core/codeplug/codeplug_kv.h").read_text()
    order = re.findall(r"^\s*CODEPLUG_KV_(EMPTY|VALID|BAD|NEWER)\b", header, re.M)
    kvs = {n: i for i, n in enumerate(order)} or kvs
    wrong, seen = [], set()
    for i, n in enumerate(names):
        x = st.analyse(image(CASES[n]))
        s, c = x["settings"], x["codeplug"]
        mine = [2 if s["verdict"] == "FOREIGN" else 1, int(c["foreign"]), int(s["marks"] or s["replays"]), int(c["channels"] > 0 and not c["foreign"]),
                kvs["EMPTY" if c["foreign"] else x["preferences"]["state"]]]
        theirs = [int(v) for v in out[i].split()]
        if s["replays"]:
            mine[1], mine[3], mine[4] = theirs[1], theirs[3], theirs[4]      # the replay changed the flash before the codeplug was read
        if mine != theirs:
            wrong.append((n, "check", mine, "firmware", theirs))
        seen.add((s["kind"], c["kind"]))
    assert not wrong, wrong[:10]
    assert {k for k, _ in seen} == {k for _, k in seen} == {"BLANK", "RADIOFOUNDRY", "FOREIGN", "AMBIGUOUS"}


def test_what_the_operator_is_told():
    said = lambda parts: "\n".join(st.report(st.analyse(image(parts))))
    foreign = said({0x711200: b"maker"})
    assert "STORAGE CLAIM REQUIRED" in foreign and "a choice is NOT kept" in foreign and "NOT saved" in foreign
    blank = said({})
    assert "No storage claim" in blank and "Check it in the menu after the first start" in blank and "16-byte ownership mark" in blank
    assert "WITHOUT asking" in said({0x700100: b"old"})
    with pytest.raises(ValueError):
        st.analyse(b"\xff" * 100)
