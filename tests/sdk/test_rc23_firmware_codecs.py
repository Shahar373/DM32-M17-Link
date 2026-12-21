# SPDX-License-Identifier: MIT
"""RC2.3 Phase A: the firmware C codecs for Location D1 and device telemetry DT1 against the RC2.2 contract.

HOST only. The C code (firmware/apps/m17l_d1.c, m17l_dt1.c, m17l_rcfg.c) is compiled here with the host compiler
into a small line-oriented driver (tests/unit/m17l_rc23_cli.c). Both directions are checked:

* the golden vectors of the Python reference (PR #66, docs/rc2-2/RC23_FIRMWARE_HANDOFF.md section 7): C encodes them
  to the same bytes and decodes those bytes to the same values;
* when the Python reference codecs are importable (``m17link.telemetry.locv2d`` / ``devtel``, PR #66), a seeded
  random cross-check of a few thousand values: Python bytes decode in C, C bytes decode in Python, and both encoders
  agree byte for byte.

Phase B: no silent skips. A missing C compiler fails. When the reference is not importable, it is loaded from the
pinned PR #66 commit (REF_COMMIT) in this repository's git objects; only when that commit is absent too (a shallow
clone) are the two random cross-checks skipped, with a reason naming the commit, and M17L_RC23_REQUIRE_REFERENCE=1
turns that skip into a failure.
"""
from __future__ import annotations

import binascii
import importlib
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REF_COMMIT = "f47b676"     # PR #66 head (feature/rc2-2-telemetry) the RC2.3 Phase B interop was run against
sys.path.append(str(ROOT / "host/sdk/python"))      # appended: a PYTHONPATH with the PR #66 reference stays first
APPS = ROOT / "firmware" / "apps"
SRC = [ROOT / "tests" / "unit" / "m17l_rc23_cli.c", APPS / "m17l_d1.c", APPS / "m17l_dt1.c", APPS / "m17l_rcfg.c"]

D1_GOLDEN = [  # (fix lat_e7 lon_e7 age alt speed_cmps course_cdeg acc_cm), hex, decoded
    ("0 0 0 u u u u u", "00000000000001fffffffff0", "0 0 0 u u u u 15"),
    ("2 320853000 347818000 1 40 1390 27200 500", "22da1e68c5deaa08870e3650",
     "2 320852977 347817975 1 40 1400 27000 5"),
    ("1 -338688000 1512093000 u u u u u", "1cfd4bf35c3683fffffffff0", None),
    ("3 900000000 1800000000 500 -500 0 0 100000", "37fffffc000001f0000000e0",
     "3 899999946 -1800000000 62 -500 0 0 14"),
]
TAG_N0GATE = 50700
DT1_GOLDEN = [  # role mv pct chg gps sats kind rssi age tag caps pwr uptime
    ("0 u u 3 3 u 3 u u 0 0 7 u", "0fffffffffffc00000003ffe", "0 u u 3 3 u 3 u u 0 0 7 u"),
    (f"1 7420 63 3 2 9 1 -97 42 {TAG_N0GATE} 255 7 u", "12e67fc96142b183003ffffe",
     f"1 7420 63 3 2 9 1 -97 40 {TAG_N0GATE} 255 7 u"),
    (f"1 7420 63 3 2 9 1 -97 42 {TAG_N0GATE} 255 2 3725", "12e67fc96142b183003fd03e",
     f"1 7420 63 3 2 9 1 -97 40 {TAG_N0GATE} 255 2 3720"),
    ("2 u u 3 3 u 3 u u 0 0 0 1000000", "2fffffffffffc000000007fc", "2 u u 3 3 u 3 u u 0 0 0 122640"),
]


@pytest.fixture(scope="module")
def cli(tmp_path_factory):
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not cc:
        pytest.fail("no host C compiler: the golden vectors must run")
    exe = tmp_path_factory.mktemp("rc23") / "m17l_rc23_cli"
    subprocess.run([cc, "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", f"-I{APPS}", *map(str, SRC), "-o", str(exe)],
                   check=True, capture_output=True)

    def run(lines: list[str]) -> list[str]:
        out = subprocess.run([str(exe)], input="\n".join(lines) + "\n", text=True, capture_output=True, check=True)
        return out.stdout.splitlines()
    return run


def test_d1_golden_vectors_both_directions(cli):
    enc = cli([f"d1e {i}" for i, _, _ in D1_GOLDEN])
    assert enc == [h for _, h, _ in D1_GOLDEN]
    dec = cli([f"d1d {h}" for _, h, _ in D1_GOLDEN])
    for got, (_, _, want) in zip(dec, D1_GOLDEN):
        assert not got.startswith("E") and (want is None or got == want)


def test_dt1_golden_vectors_both_directions(cli):
    assert cli([f"t1e {i}" for i, _, _ in DT1_GOLDEN]) == [h for _, h, _ in DT1_GOLDEN]
    assert cli([f"t1d {h}" for _, h, _ in DT1_GOLDEN]) == [d for _, _, d in DT1_GOLDEN]


def test_malformed_bodies_are_refused(cli):
    bad = ["d1d " + "00" * 11, "d1d " + "00" * 13, "d1d 40" + "00" * 11, "d1d 00000001" + "00" * 8,
           "t1d " + "00" * 11, "t1d 8fffffffffffc00000003ffe", "d1d zz" + "00" * 11]
    assert all(line.startswith("E") for line in cli(bad))


@pytest.mark.parametrize("cs", ["N0GATE", "A", "4X1ABC/P", "N0FIELD", "ZZZZZZZZZ", "1.2-3"])
def test_callsign_address_and_rssi_tag_parity(cli, cs):
    from m17link.bearer import encode_callsign
    addr = encode_callsign(cs)
    got = cli([f"cs {cs}", f"tag {addr}"])
    assert got == [str(addr), str(binascii.crc_hqx(addr.to_bytes(6, "big"), 0xFFFF))]


def _ref_from_git(tmp: Path) -> bool:
    """Extract m17link/telemetry of the pinned PR #66 commit and add it to the m17link package's path."""
    git = shutil.which("git")
    if not git:
        return False
    sub = "host/sdk/python/m17link/telemetry"
    arch = subprocess.run([git, "-C", str(ROOT), "archive", "--format=tar", REF_COMMIT, sub], capture_output=True)
    if arch.returncode != 0:
        return False
    subprocess.run(["tar", "-x", "-C", str(tmp)], input=arch.stdout, check=True)
    import m17link
    m17link.__path__.append(str(tmp / "host/sdk/python/m17link"))
    return True


@pytest.fixture(scope="module")
def ref(tmp_path_factory):
    try:
        from m17link.telemetry import devtel, locv2d
        return locv2d, devtel, "importable"
    except ImportError:
        pass
    if _ref_from_git(tmp_path_factory.mktemp("ref")):
        for name in [n for n in sys.modules if n == "m17link.telemetry" or n.startswith("m17link.telemetry.")]:
            del sys.modules[name]          # a namespace package left by a stray __pycache__ directory
        importlib.invalidate_caches()
        from m17link.telemetry import devtel, locv2d
        return locv2d, devtel, f"git {REF_COMMIT}"
    msg = f"PR #66 reference neither importable nor in git ({REF_COMMIT} absent: shallow clone?)"
    if os.environ.get("M17L_RC23_REQUIRE_REFERENCE") == "1":
        pytest.fail(msg)
    pytest.skip(msg)


def test_d1_random_cross_check_against_the_reference(cli, ref):
    D, _, _ = ref
    rnd = random.Random(23)
    cases = []
    for _ in range(3000):
        fix = rnd.randint(0, 3)
        lat = 0 if fix == 0 else rnd.randint(-900000000, 900000000)
        lon = 0 if fix == 0 else rnd.randint(-1800000000, 1800000000)
        age = rnd.choice([None, rnd.randint(0, 100)])
        alt = rnd.choice([None, rnd.randint(-500, 7688)])
        spd = rnd.choice([None, rnd.randint(0, 12724), rnd.randrange(25, 12700, 50)])      # includes exact ties
        crs = rnd.choice([None, rnd.randint(0, 36000), rnd.randrange(250, 36000, 500)])
        acc = rnd.choice([None, rnd.randint(0, 20000), 100, 200, 400])
        cases.append((fix, lat, lon, age, alt, spd, crs, acc))
    u = lambda v: "u" if v is None else str(v)  # noqa: E731
    c_hex = cli(["d1e " + " ".join(u(v) for v in c) for c in cases])
    py_hex = []
    for fix, lat, lon, age, alt, spd, crs, acc in cases:
        kw = dict(fix=fix, age_s=age, alt_m=alt, speed_mps=None if spd is None else spd / 100,
                  course_deg=None if crs is None else crs / 100, acc_m=None if acc is None else acc / 100)
        if fix:
            kw.update(lat=lat / 1e7, lon=lon / 1e7)
        py_hex.append(D.encode(**kw).hex())
    assert c_hex == py_hex
    c_dec = cli([f"d1d {h}" for h in py_hex])
    for h, line in zip(py_hex, c_dec):
        p = D.decode(bytes.fromhex(h))
        f = line.split()
        assert int(f[0]) == p.fix
        if p.lat is not None:
            assert abs(int(f[1]) - p.lat * 1e7) <= 0.5 + 1e-6 and abs(int(f[2]) - p.lon * 1e7) <= 0.5 + 1e-6
        assert f[3] == ("u" if p.age_s is None else str(p.age_s))
        assert f[4] == ("u" if p.alt_m is None else str(p.alt_m))
        assert f[5] == ("u" if p.speed_mps is None else str(round(p.speed_mps * 100)))
        assert f[6] == ("u" if p.course_deg is None else str(p.course_deg * 100))



def test_dt1_random_cross_check_against_the_reference(cli, ref):
    _, T, _ = ref
    rnd = random.Random(31)
    roles = {0: None, 1: "handheld", 2: "gateway", 3: "other"}
    gps = {0: "no_fix", 1: "fix", 2: "fix_3d", 3: None}
    chg = {0: False, 1: True, 3: None}
    pwr = {0: "low", 1: "medium", 2: "high", 7: None}
    lines, refs = [], []
    for _ in range(2000):
        r, g, c, w = rnd.choice(list(roles)), rnd.choice(list(gps)), rnd.choice(list(chg)), rnd.choice(list(pwr))
        mv = rnd.choice([None, rnd.randint(0, 40944), rnd.randrange(5, 40900, 10)])
        pct, sats = rnd.choice([None, rnd.randint(0, 100)]), rnd.choice([None, rnd.randint(0, 30)])
        kind = rnd.choice([0, 1, 3])
        rssi = age = None
        tag = 0
        if kind != 3:
            rssi, tag = rnd.randint(-254, 0), rnd.randint(1, 0xFFFF)
            age = rnd.choice([None, rnd.randint(0, 5000)])
        caps = rnd.randint(0, 255)
        up = rnd.choice([None, rnd.randint(0, 200000)])
        u = lambda v: "u" if v is None else str(v)  # noqa: E731
        lines.append(f"t1e {r} {u(mv)} {u(pct)} {c} {g} {u(sats)} {kind} {u(rssi)} {u(age)} {tag} {caps} {w} {u(up)}")
        refs.append(T.DT1(role=roles[r], battery_mv=mv, battery_pct=pct, charging=chg[c], gps=gps[g],
                          satellites=sats, rssi_dbm=rssi, rssi_kind={0: "last", 1: "average", 3: None}[kind],
                          rssi_age_s=age, rssi_tag=tag,
                          caps=frozenset(n for i, n in enumerate(T.CAPS) if caps >> i & 1),
                          tx_power=pwr[w], uptime_s=up))
    c_hex = cli(lines)
    py_hex = [T.encode(t).hex() for t in refs]
    assert c_hex == py_hex
    back = cli([f"t1d {h}" for h in py_hex])
    again = cli([f"t1e {line}" for line in back])
    assert again == py_hex                                   # C decode -> C encode reproduces the Python bytes
