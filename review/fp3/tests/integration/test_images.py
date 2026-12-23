# SPDX-License-Identifier: MIT
"""BUILD. Read from linked images, if setup.sh --build made them: what the FP3 laboratory's transmitter lock left in the machine code, and that
FP2.1 and the FP3 base, which do transmit, are not mistaken for it."""
import pathlib
import re
import subprocess

import pytest


def image(tree, name, profile):
    t = tree(name)
    elf = t / f"firmware/_work/pr/build/m17link-{profile}/rfoundry_dm32.elf"
    tc = t / "firmware/_work/toolchain/opt/csky-elf/bin"
    if not elf.exists():
        pytest.skip(f"{elf} not built (setup.sh --build)")
    fn, code = None, {}
    for line in subprocess.run([str(tc / "csky-elf-objdump"), "-d", str(elf)], capture_output=True, text=True, check=True).stdout.splitlines():
        if m := re.match(r"^[0-9a-f]+ <(.+)>:", line):
            code[fn := m[1]] = []
        elif fn and "\t" in line:
            code[fn].append(line.split("\t", 2)[-1].strip())
    return code


KEYING = ["hrc7000_air_tx_begin", "hrc7000_air_tx_queue", "hrc7000_dmr_tx_begin", "hrc7000_fm_tx", "hrc_rfburst_arm", "fd6818_fm_tx_prepare", "pa_ramp", "drive_set"]


@pytest.mark.parametrize("name", ["hdlab", "fulldx"])
def test_the_laboratory_image_cannot_key(tree, name):
    c = image(tree, name, "m17link-fp3-hd-lab")
    assert [re.sub(r"\s+", " ", x) for x in c["tx"]] == ["movi r0, 0", "rts"]
    assert not [f for f in KEYING if f in c]
    assert not [f for f, b in c.items() if any(f"<{k}>" in x for x in b for k in KEYING)]


@pytest.mark.parametrize("name,profile", [("base", "m17link-preview-rc2-fp21"), ("hdlab", "m17link-fp3-base"), ("fulldx", "m17link-fp3-full")])
def test_the_ordinary_images_do_have_a_transmitter(tree, name, profile):
    """The control for the test above: the same names exist where they should."""
    c = image(tree, name, profile)
    assert len(c["tx"]) > 50 and [f for f in KEYING if f in c]


@pytest.mark.parametrize("name,profile,small", [("hdlab", "m17link-fp3-hd-lab", True), ("hdlab", "m17link-fp3-base", True), ("base", "m17link-preview-rc2-fp21", False)])
def test_no_part_of_newlib_s_formatter_is_left_with_the_small_one(tree, name, profile, small):
    c = image(tree, name, profile)
    assert bool({"_svfprintf_r", "_dtoa_r", "_malloc_r"} & set(c)) != small
