# SPDX-License-Identifier: MIT
"""FP3 review, the FP2.1 install kit, on files only: the reviewed kit packed from a stand-in build (its own test fixture), two
simulated radios, a folder name with a space and Hebrew. Nothing here opens a port. SIMULATION, SYNTHETIC files.
Wrong radio, wrong backup, wrong tools, a changed way back: the tree's own tests/preview/test_fp21_lab_kit.py, run and passed."""
import os
import pathlib
import struct
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
SLOT = 0xE8000 - 0xC000


@pytest.fixture(scope="module")
def w(tree, tmp_path_factory):
    base = tree("base")
    sys.path.insert(0, str(base / "tests/preview"))
    try:
        import test_fp21_lab_kit as k
    finally:
        sys.path.remove(str(base / "tests/preview"))
    if not k.fp2.HAVE:
        pytest.skip("the pinned RadioFoundry tree is not there")
    t = tmp_path_factory.mktemp("רדיו שני")
    made = k.fp2.make_fixture(t / "k", "fp21") if (t / "k").mkdir() is None else None
    tools = t / "trunking kit"
    (tools / "tools").mkdir(parents=True)
    (tools / "tools/dm32-stubtool.py").write_text(k.FRONT)
    (tools / "Restore-Dm32Stock.ps1").write_text("# stand-in\n")
    w = k.world.World(made[3], t / "w", k.RF, k.RF, tools, own_tools=True)
    w.trunking_dir, w.rf = tools, pathlib.Path(k.RF)
    rc, out = w.merge()
    assert rc == 0, out
    return w


def connected(w, merged):
    args = w.files("B", *w.ALL, "cal") + ["--progmem", w.flash("B"), "--merged", merged]
    return w.run("connected", *args)


def changed(w, tmp_path, f):
    b = bytearray(w.merged.read_bytes())
    b = f(b) or b
    p = tmp_path / "m merged.bin"
    p.write_bytes(b)
    return p


def test_a_good_image_passes_and_changed_code_does_not(w, tmp_path):
    rc, out = connected(w, w.merged)
    assert rc == 0 and "--write-app" in out, out
    for at in (100, SLOT - 1, SLOT + 128 + 5000):          # the application, the gap, the codec's code
        p = changed(w, tmp_path, lambda b: b.__setitem__(at, b[at] ^ 1))
        rc, out = connected(w, p)
        assert rc != 0 and "--write-app" not in out, (at, out)
    p = changed(w, tmp_path, lambda b: b[:SLOT + 40000])   # cut short
    assert connected(w, p)[0] != 0


def entry_moved(b):
    """the codec slot's `decode` entry point, two bytes on (header word 8)"""
    struct.pack_into("<I", b, SLOT + 32, struct.unpack_from("<I", b, SLOT + 32)[0] + 2)


@pytest.mark.finding("ST-04")
@pytest.mark.parametrize("change", [entry_moved, lambda b: b + b"\x55" * 512], ids=["entry point", "bytes after the slot"])
def test_a_merged_image_the_tool_did_not_write_is_refused(w, tmp_path, change):
    rc, out = connected(w, changed(w, tmp_path, change))
    assert rc != 0 and "--write-app" not in out, out[-1500:]


def test_the_firmware_takes_that_entry_point(w, tree, tmp_path):
    """why ST-04 matters: the slot's own check does not cover the header either (codec_slot.h)"""
    c = tmp_path / "slot.c"
    c.write_text('#include <stdio.h>\n#include <string.h>\n#include <stdint.h>\n#include <stdbool.h>\n#include "codec_slot.h"\n'
                 "int main(int n, char **v) { static uint8_t b[0x18000]; FILE *f = fopen(v[1], \"rb\"); fseek(f, %d, SEEK_SET);\n"
                 "memset(b, 0xFF, sizeof b); (void)!fread(b, 1, sizeof b, f); uint32_t run;\n"
                 "codec_windows_t w = { 0x43A00, 0x58000, 0x18000E48, 0x18003E38 };\n"
                 "codec_slot_t s; memcpy(&s, b, sizeof s); printf(\"%%d %%x\\n\", codec_slot_check(b, sizeof b, &w, &run), s.decode); return 0; }\n" % SLOT)
    exe = tmp_path / "slot"
    subprocess.run(["gcc", "-w", "-std=gnu99", "-I", str(tree("base") / "firmware/_work/pr/platform/hrc7000"), "-o", str(exe), str(c)], check=True)
    good = subprocess.run([str(exe), str(w.merged)], capture_output=True, text=True).stdout.split()
    bad = subprocess.run([str(exe), str(changed(w, tmp_path, entry_moved))], capture_output=True, text=True).stdout.split()
    broken = subprocess.run([str(exe), str(changed(w, tmp_path, lambda b: b.__setitem__(SLOT + 5000, b[SLOT + 5000] ^ 1)))], capture_output=True, text=True).stdout.split()
    assert good[0] == "1" and broken[0] == "0"
    assert bad[0] == "1" and int(bad[1], 16) == int(good[1], 16) + 2


@pytest.mark.finding("ST-05")
def test_the_printed_command_names_the_tools_that_were_checked(w):
    rc, out = connected(w, w.merged)
    line = next(x for x in out.splitlines() if "--write-app" in x)
    assert rc == 0 and str(w.trunking_dir) in line and str(w.rf) in line, line


@pytest.mark.parametrize("name", ["base", "fulldx"])
@pytest.mark.finding("ST-06", on=("base",))
def test_the_readiness_kit_says_so_when_an_image_is_not_of_this_commit(tree, tmp_path, name):
    """make_readiness_kit.sh on a build folder whose image says another commit, and with a profile missing. Copies files only"""
    b = tmp_path / "tree/build/m17link-old"
    b.mkdir(parents=True)
    (b / "rfoundry_dm32.bin").write_bytes(b"\x80\xc0\x20\x70" + b"0123abcd-dirty 1500000000 fork another/repo\0" * 10)
    env = dict(os.environ, M17LINK_FW_TREE=str(tmp_path / "tree"), OUT_DIR=str(tmp_path / "out/kit"))
    p = subprocess.run(["sh", str(tree(name) / "firmware/scripts/make_readiness_kit.sh"), "old", "m17-voice"], capture_output=True, text=True, env=env)
    kit = tmp_path / "out/kit.zip"
    assert p.returncode != 0 or not kit.exists(), p.stderr + (tmp_path / "out/kit/REVISIONS.txt").read_text()[:300]
