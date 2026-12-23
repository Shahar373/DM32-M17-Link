# SPDX-License-Identifier: MIT
"""FP3 review, persistence: power cuts, write guards, kept preferences. The tree's own C sources on a simulated NOR flash with the
DM-32UV's map (nor.h, power.c), and the application layer on stored records (fuzz.c). HOST, SYNTHETIC; no device."""
import pathlib
import re
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build  # noqa: E402


@pytest.fixture(scope="module", params=["modem", "fulldx"])
def fw(tree, request):
    p = tree(request.param) / "firmware/_work/pr"
    if not (p / "core/storage/storage.c").exists():
        pytest.skip(f"{p}: no RadioFoundry tree with the overlays applied")
    return p


@pytest.fixture(scope="module")
def power(fw, tmp_path_factory):
    exe = build.build(fw, HERE / "power.c", tmp_path_factory.mktemp("power"), ["-DCONFIG_M17LINK_HD_TX=1"] if "fulldx" in fw.parts else [])
    return lambda *a: subprocess.run([str(exe), *map(str, a)], capture_output=True, text=True, timeout=120)


def ok(p):
    assert p.returncode == 0, p.stdout + p.stderr
    return p.stdout


@pytest.mark.parametrize("mode,args", [("settings", (1, 4)), ("prefs", (1,)), ("delete", (1,)), ("random", (7, 1000)), ("random", (8, 400))])
def test_every_cut_leaves_old_or_new(power, mode, args):
    """settings, the 0x8D17 record (and FP2 and back), channel and zone deletion; then random sequences, cut in recovery too"""
    out = ok(power(mode, *args))
    assert "0 failures, 0 writes outside our areas, 0 programs over unerased bits" in out


def test_the_cps_reaches_only_the_codeplug_images(power):
    """X1/X2/X3 of the open-firmware protocol at every sector of the chip and past its end"""
    assert "2320 refused" in ok(power("cps"))


def test_a_changed_mark_or_slot_buffer_is_caught(power):
    """overlay 2000 moves settings.c slot_buf and storage.c region_slot to the modem's SRAM"""
    ok(power("cold"))


@pytest.mark.finding("ST-01", on=("modem",))
def test_a_failed_erase_then_another_write_keeps_the_channels(power):
    ok(power("stale1"))


@pytest.mark.finding("ST-01", on=("modem",))
def test_a_failed_erase_then_a_cut_in_another_write_keeps_the_channels(power):
    ok(power("stale"))


@pytest.mark.finding("ST-02", on=("modem",))
def test_a_changed_sector_buffer_is_not_reported_as_written(power):
    ok(power("sector"))


@pytest.mark.finding("ST-03", on=("modem",))
def test_a_factory_reset_clears_the_kept_preferences(power):
    ok(power("reset"))


def test_a_worn_sector_does_not_block_the_others(power):
    """ST-07: the first repair of ST-01 (firmware 3806053 to 8363e99) refused every later write"""
    assert "8 saved" in ok(power("worn"))


def test_another_firmware_s_data_is_left_alone_and_nothing_is_saved(power):
    """Radio B: a first start where the maker's data lies in RadioFoundry's areas. The foreign region guard: defaults, nothing written,
    until the owner claims the region over the debug link. Settings and TX inhibit are then lost at every restart (KIT-05)."""
    assert ok(power("foreign")).count("flash unchanged 1") == 4


@pytest.fixture(scope="module")
def rx_only(tree, tmp_path_factory):
    """the storage code of the receive-only image: STORAGE_CHECKED is off without CONFIG_M17LINK_HD_TX (a host build turns it on)"""
    p = tree("fulldx") / "firmware/_work/pr"
    if not (p / "core/storage/storage.c").exists():
        pytest.skip(f"{p}: no RadioFoundry tree with the overlays applied")
    exe = build.build(p, HERE / "power.c", tmp_path_factory.mktemp("rxonly"), ["-DSTORAGE_CHECKED=0"])
    return lambda *a: subprocess.run([str(exe), *map(str, a)], capture_output=True, text=True, timeout=120)


@pytest.mark.finding("FW-11")
@pytest.mark.parametrize("mode", ["stale1", "stale", "sector"])
def test_the_receive_only_image_has_the_storage_repairs_too(rx_only, mode):
    ok(rx_only(mode))


def test_a_stored_record_never_makes_the_radio_send(fw, tmp_path):
    exe = build.build_fuzz(fw, HERE / "fuzz.c", tmp_path)
    for seed in (1, 2, 3):
        ok(subprocess.run([str(exe), str(seed), "100000"], capture_output=True, text=True, timeout=60))


def test_overlay_2000_moves_only_these_store_buffers(tree):
    """and none of them is the source of a flash write, except the ownership mark; the settings record stays in main RAM"""
    pr = tree("res") / "firmware/_work/pr"
    if not (pr / "core/storage/storage.c").exists():
        pytest.skip("no resource tree with overlay 2000")
    patch = "".join(p.read_text(encoding="utf-8") for p in (tree("res") / "firmware/overlays").glob("2000*.patch"))
    moved = {}
    name = None
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            name = line[6:]
        m = re.match(r"\+static .*?(\w+)\[.*M17LINK_COLD;", line)
        if m:
            moved.setdefault(name, set()).add(m[1])
    store = {k: v for k, v in moved.items() if k.startswith(("core/storage", "core/settings", "core/codeplug"))}
    assert store == {"core/settings/settings.c": {"slot_buf"}, "core/storage/storage.c": {"region_slot"}, "core/codeplug/codeplug.c": {"scan_blk"}}
    writes = re.compile(r"\b(?:flash_write|storage_write|storage_sector_write|wr|write)\([^;()]*\b(slot_buf|region_slot|scan_blk|back)\b")
    for f in store:
        assert not writes.search((pr / f).read_text(encoding="utf-8")), f
    s = (pr / "core/settings/settings.c").read_text(encoding="utf-8")
    assert re.search(r"static uint8_t r\[SLOT_SIZE\];", s)


def test_the_firmware_has_no_program_flash_writer(fw):
    """the driver's floor is the only data-flash guard under the map; nothing drives the program flash controller to write"""
    src = (fw / "platform/hrc7000/flash_spi0.c").read_text(encoding="utf-8")
    assert src.count("addr < cfg->write_floor") == 2
    assert re.search(r"write_floor\s*=\s*0x0*700000", (fw / "boards/dm32/board.c").read_text(encoding="utf-8"))
