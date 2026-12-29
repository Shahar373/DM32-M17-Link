"""The provider's sample path with the patch: upstream's own test on it, switch on and off"""
import shutil
import subprocess

import pytest
from conftest import P4

FILES = ("Makefile", "config/features.mk", "drivers/modem/hrc7000/hrc7000_air.c", "core/config.h", "core/m17hd/m17hd_view.c", "core/radio/radio_task.c")


@pytest.fixture(scope="module")
def patched(tree, tmp_path_factory):
    d = tmp_path_factory.mktemp("tree")
    for f in FILES:
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(tree / f, d / f)
    if "LRD_RX" not in (d / "Makefile").read_text():
        subprocess.run(["patch", "-p1", "-s", "--fuzz=0", "-i", str(P4 / "integration/lrd-receive-only.patch")], cwd=d, check=True)
    shutil.copytree(tree / "drivers/modem/hrc7000", d / "drivers/modem/hrc7000", dirs_exist_ok=True, ignore=shutil.ignore_patterns("hrc7000_air.c"))
    (d / "core/lrd").mkdir(parents=True)
    shutil.copy(P4 / "integration/lrd_port.h", d / "core/lrd")
    return d


@pytest.mark.parametrize("on", [0, 1])
def test_upstreams_own_test(tree, patched, on, tmp_path):
    h, m = tree / "tests/host", patched / "drivers/modem/hrc7000"
    exe = tmp_path / "air"
    subprocess.run(["cc", "-std=gnu11", "-O1", "-g", "-w", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", f"-DCONFIG_M17LINK_LRD_RX={on}", "-DCONFIG_P25=1", f"-I{h}", f"-I{patched / 'drivers'}", f"-I{tree / 'core'}", f"-I{tree / 'drivers'}", f"-I{tree / 'hal'}",
                    "-o", str(exe), str(P4 / "tests/air_lrd.c") if on else str(h / "hrc7000AirTest.c"), *(str(m / f) for f in ("hrc7000_air.c", "hrc7000_dmr.c", "hrc7000.c")), str(tree / "core/dmr/fec/dmrFec.c"), str(tree / "core/dmr/fec/dmrSoftComb.c")], check=True)
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    print(r.stdout[-2000:], r.stderr[-2000:])
    assert r.returncode == 0 and " 0 failures" in r.stdout
    assert not on or " 0 wrong" in r.stdout


def test_the_patch_adds_no_line_where_line_numbers_enter_the_image():
    """configASSERT stores __LINE__: a line more in radio_task.c changes the image even with the switch off (found that way)"""
    p = (P4 / "integration/lrd-receive-only.patch").read_text().split("--- a/core/radio/radio_task.c")[1].split("\n--- ")[0].split("\n")
    assert sum(x.startswith("+") and not x.startswith("+++") for x in p) == sum(x.startswith("-") for x in p) == 1
