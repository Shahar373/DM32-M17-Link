# SPDX-License-Identifier: MIT
"""DMR ID limits (S7's S2-18) on a codeplug written by the firmware's own code (S3's harness, simulated flash) and read
by S2's reader. HOST: no port is opened and no radio is known. Skipped where no prepared firmware tree is here; the
`firmware` job of fp31-s2-studio.yml has one and refuses a skip."""
import ctypes
import importlib.util
import subprocess
import sys
from pathlib import Path

# loaded by path under its own name: this folder has a test_cps.py too, and a bare `import test_cps` collides with it
_spec = importlib.util.spec_from_file_location("s3_test_cps", Path(__file__).resolve().parents[1] / "fp31_firmware/test_cps.py")
s3 = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = s3
_spec.loader.exec_module(s3)            # skips this module where there is no prepared firmware tree

from m17link.cps import DMR_ALL_CALL, DMR_GROUP_MAX, DMR_ID_MAX  # noqa: E402
from m17link.domain import codeplug_import, codeplug_native, codeplug_snapshot  # noqa: E402
from m17link.domain.validate import errors, validate  # noqa: E402

lib = s3.lib
GROUP, PRIVATE, ALL = 0, 1, 2       # the firmware's contact types


def test_what_the_firmware_stores_is_judged_by_the_firmwares_limits(lib):
    r = s3.Radio(lib)
    assert r.ch(1, "One")
    # the storage setters accept more than the radio's menus do (they took a station ID above the limit in CI), so the
    # limits here are the menus' and the define's, not a refusal by storage
    assert r.so.c_ident(DMR_ID_MAX, b"ME")
    rows = [(1, b"TG high", GROUP, DMR_ID_MAX + 1), (2, b"TG top", GROUP, DMR_GROUP_MAX),
            (3, b"Friend", PRIVATE, DMR_ID_MAX), (4, b"Too high", PRIVATE, DMR_ID_MAX + 1),
            (5, b"Everyone", ALL, DMR_ALL_CALL)]
    for i, name, kind, ident in rows:
        assert r.so.c_set_contact(i, name, kind, ident, 0), name
    doc, _ = codeplug_import.convert(codeplug_snapshot.read_snapshot(r.exchange)[0])
    cp = doc.codeplug
    assert cp.dmr_id == DMR_ID_MAX
    assert {t["name"]: t["id"] for t in cp.talkgroups} == {"TG high": DMR_ID_MAX + 1, "TG top": DMR_GROUP_MAX}
    assert {c["name"]: (c["address"], c.get("all_call", False)) for c in cp.contacts} == {
        "Friend": (str(DMR_ID_MAX), False), "Too high": (str(DMR_ID_MAX + 1), False),
        "Everyone": (str(DMR_ALL_CALL), True)}
    bad = {(i.code, i.params.get("name", i.where)) for i in errors(validate(doc))
           if i.code in ("talkgroup_id", "contact_dmr_address", "dmr_id_range")}
    assert len(bad) == 1 and "Too high" in str(bad), bad


def test_the_contact_timeslot_is_read_as_the_firmware_wrote_it(tmp_path):
    """S8-10: the byte's meaning comes from the firmware's own setter, not from this reader."""
    tree, h, c = s3.TREE, s3.TREE / "tests/host", s3.TREE / "core"
    src = ["cps/cps_fast", "cps/cps_lz4", "cps/cps_openfw", "codeplug/codeplug", "codeplug/codeplug_kv",
           "codeplug/codeplug_tag", "codeplug/codeplug_records", "settings/settings", "storage/storage",
           "m17/m17_codeplug", "m17/m17_frame", "fec/conv", "fec/golay"]
    out = tmp_path / "ts.so"
    here = Path(__file__).resolve().parent
    r = subprocess.run([s3.CC, "-shared", "-fPIC", "-std=gnu99", "-O1", "-U_FORTIFY_SOURCE", "-fgnu89-inline",
                        "-D__attribute__(x)=", "-Wl,-z,defs", "-I", c, "-I", h, "-I", h / "out/gen", "-I", tree / "hal",
                        "-I", tree / "drivers", "-I", here.parent / "fp31_firmware/native", "-DCONFIG_AIR=1",
                        "-DCONFIG_M17=1", "-DCONFIG_TFTP=0", "-DCONFIG_TFTP_IDDB=0", "-o", out,
                        here / "native/contact_ts.c", h / "sim/sim_flash.c", *(c / f"{s}.c" for s in src)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]
    so = ctypes.CDLL(str(out))
    so.c_flash.restype, so.c_units.restype = ctypes.c_void_p, ctypes.c_uint32
    radio = s3.Radio(so)
    assert radio.ch(1, "One")
    for i, ts in ((1, 1), (2, 2)):
        assert so.s2_set_contact_ts(i, b"TG%d" % i, GROUP, 700 + i, ts)
    snap = codeplug_snapshot.read_snapshot(radio.exchange)[0]
    doc, _ = codeplug_import.convert(snap)
    at = codeplug_native.CONTACTS_AT
    raw = [snap.image[at + 24 * i:at + 24 * i + 24].hex() for i in range(2)]
    assert [t["timeslot"] for t in doc.codeplug.talkgroups] == [1, 2], raw
    assert (so.s2_contact_ts(1), so.s2_contact_ts(2)) == (1, 2)
    # and for every other stored value: this reader against the firmware's own decoder of the same bytes. The record
    # is in flash twice (the storage journal keeps a copy), so every copy is changed
    stored, flash, at, copies = bytes.fromhex(raw[0]), radio.flash(), 0, []
    while (at := flash.find(stored, at)) >= 0:
        copies.append(at)
        at += 1
    table = []
    for value in (0x00, 0x01, 0x02, 0x03, 0x04, 0x40, 0xFD, 0xFF):
        for where in copies:
            radio.poke(where + 0x17, [value])
        so.c_boot(0)
        rec = stored[:0x17] + bytes([value])
        table.append((value, so.s2_contact_ts(1), codeplug_native.contact_timeslot(rec)))
    assert all(theirs == (ours or 0) for _, theirs, ours in table), " ".join(map(str, table))    # its 0 is our None


def test_a_cut_tag_is_read_as_the_radio_reads_it(lib):
    """S8-16: this reader against the firmware's own tag parser, for tags cut at every length."""
    r, wrong, seen = s3.Radio(lib), [], 0
    for dmr, only in ((0, 0), (0, 1), (1, 0), (1, 1)):
        assert r.ch(1, "Tagged", dmr=dmr, rx_only=only)
        check = codeplug_native.name_check(b"Tagged".ljust(16, b"\0"))
        for flags in range(8):
            whole = bytes([6, 0]) + check.to_bytes(2, "little") + bytes([flags]) + bytes(range(1, 13))
            for n in range(1, 18):
                assert r.so.c_kv(0x0400, whole[:n], n)
                theirs = r.get(1)[1]
                c = codeplug_snapshot.read_snapshot(r.exchange)[0].config["channels"][0]
                seen += 1
                if (bool(theirs[5]), theirs[6]) != (c["rx_only"], c.get("kind", 0)):
                    wrong.append((dmr, only, flags, n, theirs[5], theirs[6], c["rx_only"], c.get("kind", 0)))
    assert seen == 4 * 8 * 17 and not wrong, (len(wrong), wrong[:5])
