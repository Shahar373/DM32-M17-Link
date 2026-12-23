# SPDX-License-Identifier: MIT
"""HOST, emulated 32-bit ARM. The small snprintf and strstr of the FP3 base with the radio's data model. The project's own test runs on 64-bit
Linux and on Windows only; on Windows it fails (finding CI-01), because long is 4 and size_t 8 bytes there. This shows that the radio is not affected."""
import pathlib
import re
import shutil
import subprocess

import pytest

HERE = pathlib.Path(__file__).resolve().parent
CC, EMU = shutil.which("arm-linux-gnueabi-gcc"), shutil.which("qemu-arm")
pytestmark = pytest.mark.skipif(not (CC and EMU), reason="needs gcc-arm-linux-gnueabi, libc6-dev-armel-cross and qemu-user")
SRC = "firmware/rf_tree/core/m17link/m17link_libc.c"


@pytest.fixture(scope="module", params=["res", "hdlab"])
def exe(request, tree, tmp_path_factory):
    d = tmp_path_factory.mktemp("libc")
    subprocess.run([CC, "-static", "-O2", "-w", "-DM17LINK_LIBC_HOST_TEST", str(tree(request.param) / SRC), str(HERE / "diff.c"), "-o", str(d / "t")], check=True)
    return d / "t"


@pytest.mark.parametrize("seed", [0x5EED0001, 0x20261223, 77])
def test_same_as_glibc(exe, seed):
    p = subprocess.run([EMU, str(exe), str(seed), "200000"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout


@pytest.mark.parametrize("name", ["res", "hdlab"])
def test_every_caller_uses_only_conversions_it_knows(tree, name):
    """All literal formats of snprintf calls in our own sources that the FP3 images link."""
    root, odd, seen = tree(name) / "firmware", [], 0
    for f in [*root.glob("rf_tree/**/*.c"), *root.glob("apps/*.c"), *root.glob("host_interface/*.c")]:
        for call in re.findall(r"\bsnprintf\s*\((?:[^;]*?)\);", f.read_text(errors="replace"), re.S):
            fmt = "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', call))
            for c in re.findall(r"%[-0]*\d*(?:\.(?:\d+|\*))?(?:hh|h|ll|l|z|j|t)?.", fmt):
                seen += 1
                if not re.fullmatch(r"%[-0]*\d*(\.(\d+|\*))?(hh|h|l|z)?[diuxXcs%]", c):
                    odd.append((f.name, c))
    assert seen > 50 and not odd, odd
