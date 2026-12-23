# SPDX-License-Identifier: MIT
"""The firmware side of radio B's calibration page (HOST): RadioFoundry's own driver, which every M17Link image has unchanged, finds the factory page at
the addresses seen in real radios, and decodes that page. The driver is the source at the pinned revision, compiled for this computer."""
import shutil
import subprocess
import sys

import pytest

import conftest

HARNESS = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "baofeng_cal.h"
static uint8_t flash[0x100000];
static bool rd(uint32_t a, void *b, uint32_t n) { if (a + n > sizeof flash) return false; memcpy(b, flash + a, n); return true; }
static void page(uint32_t at, uint8_t dac) {
	static const uint8_t head[8] = { 0x00, 0x40, 0x00, 0x47, 0xFF, 0xFF, 0xFF, 0xFF };
	memset(flash + at, 0x11, 0x1000); memcpy(flash + at, head, 8); flash[at + 0x16] = dac; flash[at + 0xFFF] = 2;
}
int main(void) {
	hal_flash_t f = { 0 };
	f.size = 16u << 20;
	f.read = rd;
	static const uint32_t real[] = { 0x0B3000, 0x0A7000, 0x0B1000 };	// radio A, radio B, DM32.NRFB.01.050
	for (unsigned i = 0; i < 3; i++) {
		memset(flash, 0xFF, sizeof flash);
		page(real[i], (uint8_t)(0x40 + i));
		bool ok = bf_cal_load(&f, 0);
		printf("%06X %d %s %02X\n", (unsigned)real[i], ok, bf_cal_source(), bf_cal_byte(0x16));
	}
	memset(flash, 0xFF, sizeof flash);
	bool none = bf_cal_load(&f, 0);
	printf("none %d %s\n", none, bf_cal_source());
	return 0;
}
"""


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("gcc"), reason="needs gcc; the driver is the same source on every computer")
@pytest.mark.parametrize("commit", conftest.NEED)
def test_the_driver_finds_the_page_where_it_is(rf, tmp_path, commit):
    for n in ("drivers/cal/baofeng/baofeng_cal.c", "drivers/cal/baofeng/baofeng_cal.h", "hal/hal_flash.h"):
        (tmp_path / n.split("/")[-1]).write_bytes(subprocess.run(["git", "-C", str(rf), "show", f"{commit}:{n}"], check=True, capture_output=True).stdout)
    (tmp_path / "t.c").write_text(HARNESS)
    subprocess.run(["gcc", "-Wall", "-fsanitize=address,undefined", "-o", str(tmp_path / "t"), "t.c", "baofeng_cal.c"], cwd=tmp_path, check=True, capture_output=True, text=True)
    out = subprocess.run([str(tmp_path / "t")], check=True, capture_output=True, text=True).stdout.split("\n")
    assert out[:4] == ["0B3000 1 factory 40", "0A7000 1 factory 41", "0B1000 1 factory 42", "none 0 none"]


def test_no_overlay_of_ours_touches_the_driver():
    for p in (conftest.ROOT / "firmware/overlays").rglob("*.patch"):
        assert "drivers/cal/" not in p.read_text(encoding="utf-8", errors="replace"), p.name
