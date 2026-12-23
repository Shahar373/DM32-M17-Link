# SPDX-License-Identifier: MIT
"""tools/q128_startup_check.py, the offline prediction of the start-up checks from a data flash dump, and the kit's fp3_storage.py, against the firmware's own
C on seeded synthetic images. HOST, SYNTHETIC; no device and nobody's dump."""
import collections
import importlib.util
import pathlib
import random
import struct
import subprocess
import sys
import zlib

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import build  # noqa: E402
import q128_startup_check as q  # noqa: E402


@pytest.fixture(scope="module")
def firmware(tree, tmp_path_factory):
    p = tree("fulldx") / "firmware/_work/pr"
    if not (p / "core/storage/storage.c").exists():
        pytest.skip(f"{p}: no RadioFoundry tree with the overlays applied")
    return build.build(p, HERE / "power.c", tmp_path_factory.mktemp("q128"), ["-DCONFIG_M17LINK_HD_TX=1"])


def name(rng):
    kind = rng.randrange(6)
    text = [b"Calling", "עברית".encode(), b"Caf\xe9", bytes(rng.randrange(256) for _ in range(5)), b"", b"ab\0c"][kind]
    return text.ljust(16, b"\0" if rng.random() < 0.5 else b"\xff")


def channel(rng):
    if rng.random() < 0.15:
        return rng.randbytes(56)
    f = lambda: rng.choice([b"\x00\x00\x25\x14", b"\x50\x12\x45\x43", b"\x00\x00\x00\x00", b"\xff\xff\xff\xff", b"\x0a\x00\x00\x14"])
    return name(rng) + f() + f() + bytes(32)


def slot(rng):
    kind = rng.randrange(5)
    body = struct.pack("<IIHH", 0x5445534F, rng.randrange(100), 1, rng.choice([0, 8, 236, 237])) + bytes(rng.choice([0, 8, 236]))
    good = (body + struct.pack("<I", zlib.crc32(body))).ljust(252, b"\xff")[:252] + bytes(4)
    return [good, good[:252] + b"\xff" * 4, b"OS" + bytes([rng.randrange(256)]), b"OSET" + rng.randbytes(20), rng.randbytes(256)][kind]


def journal(rng):
    kind = rng.randrange(5)
    if kind < 2:       # done byte 0: a finished rewrite, so no start replays it over the other areas
        h = struct.pack("<II", 0x4C4E4A4F, 0x720000) + bytes(4)
        h += struct.pack("<I", zlib.crc32(h) ^ (kind == 1))
        return h + b"\0"
    if kind < 4:       # a patch header, every step marked done
        data = rng.randbytes(rng.choice([1, 40]))
        h = struct.pack("<III", 0x324E4A4F, 0x720000, len(data))
        return h + struct.pack("<I", zlib.crc32(data, zlib.crc32(h)) ^ (kind == 3)) + bytes(8) + data
    return rng.randbytes(64)


def keys(rng):
    body = struct.pack("<HH", 0x8D17, 4) + b"abcd"
    h = struct.pack("<IBBHI", 0x564B4652, rng.choice([1, 1, 1, 0, 2]), 16, len(body), zlib.crc32(body)) + bytes(4)
    return rng.choice([h + body, h + body[:-1] + b"e", rng.randbytes(40), b"RF"])


def patches(rng):
    out = []
    if rng.random() < 0.4:
        out += [(0x711000 + 256 * rng.randrange(128), slot(rng)) for _ in range(rng.randrange(1, 4))]
    if rng.random() < 0.3:
        out.append((rng.choice([0x719000, 0x71A000]), journal(rng)))
    if rng.random() < 0.7:     # channels: some bank's bitmap (the others stay erased: every record marked, all erased)
        for bank in rng.sample(range(8), rng.randrange(1, 4)):
            base = 0x703780 if bank == 0 else 0x79B1B0 + (bank - 1) * 7184
            marked = rng.sample(range(128), rng.randrange(1, 12))
            bits = bytearray(16)
            for k in marked:
                bits[k // 8] |= 1 << (k % 8)
            out.append((base, bytes(bits)))
            out += [(base + 16 + k * 56, channel(rng)) for k in marked]
    if rng.random() < 0.4:
        layout = rng.choice([0, 4, 5, 255])
        out.append((0x70806F, bytes([layout])))
        out.append((0x708010, rng.randbytes(9)))
        out += [(0x708030 + z * (176 if layout <= 4 else 48), name(rng)) for z in rng.sample(range(68), 5)]
    if rng.random() < 0.4:
        for i in rng.sample(range(76), 4):
            out.append((0x7AD620 + i, bytes([rng.choice([0, 1, 33, 34, 255])])))
            out.append((0x7AD6A0 + i * 80, name(rng)))
    if rng.random() < 0.3:
        out.append((0x70E000, keys(rng)))
    if rng.random() < 0.15:    # and plain rubbish anywhere the checks look
        out += [(rng.choice([0x703000, 0x708000, 0x711000, 0x719000, 0x79B000, 0x7AD000]), rng.randbytes(4096))]
    return out


@pytest.fixture(scope="module")
def kit_check(tree):
    """the kit's own offline check (tools/fp3-kit/kit/fp3_storage.py, kit 3f973c6 on), held to the same C code"""
    p = tree("kit") / "tools/fp3-kit/kit/fp3_storage.py"
    if not p.exists():
        pytest.skip(f"{p}: this kit has no storage check")
    spec = importlib.util.spec_from_file_location("fp3_storage", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_script_and_the_kit_decide_as_the_firmware(firmware, kit_check, tmp_path):
    rng, seen = random.Random(32), collections.Counter()
    for case in range(400):
        p = patches(rng)
        image = bytearray(b"\xff" * q.SIZE)
        for a, b in p:
            image[a:a + len(b)] = b
        f = tmp_path / "patches.bin"
        f.write_bytes(b"".join(struct.pack("<II", a, len(b)) + b for a, b in p))
        r = subprocess.run([str(firmware), "patches", "1", "1", str(f)], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stdout + r.stderr
        c = q.check(image)
        kv = -1 if c["codeplug_foreign"] else {"empty": 0, "valid": 1, "not ours": (2, 3)}[c["keys"]]
        got = [int(x) for x in r.stdout.splitlines()[0].split()]
        assert got[:4] == [c["region_foreign"], c["codeplug_foreign"], c["good"], c["bad"]], (case, got, c)
        assert got[4] in kv if isinstance(kv, tuple) else got[4] == kv, (case, got, c["keys"])
        k = kit_check.analyse(bytes(image))
        assert got[:4] == [k["claim_required"], k["codeplug"]["foreign"], k["codeplug"]["good"], k["codeplug"]["bad"]], (case, got, k)
        assert got[4] < 0 or got[4] == {"EMPTY": 0, "VALID": 1, "BAD": 2, "NEWER": 3}[k["preferences"]["state"]], (case, got, k)
        seen.update([("region", c["region_foreign"]), ("codeplug", c["codeplug_foreign"]), ("keys", kv if not isinstance(kv, tuple) else "other")])
    assert min(seen[(k, v)] for k in ("region", "codeplug") for v in (True, False)) > 15 and len([k for k in seen if k[0] == "keys"]) >= 4, seen
