# SPDX-License-Identifier: MIT
"""S2's codeplug reader against the firmware's own codeplug code (S3's harness: cps_fast.c, codeplug.c, the storage journal) on a simulated
flash. HOST: neither side's own simulator is used, no port is opened and nothing is written. docs/fp31/CPS_ARCHITECTURE.md, sections 2 to 4."""
import ctypes
import json
import sys

import pytest
import rig

sys.path[:0] = [str(rig.ROOT / p) for p in ("tests/fp31_firmware", "host/sdk/python")]
import test_cps as s3  # noqa: E402  (conftest.py leaves this file out where no firmware tree is prepared; ci.yml has one)
from m17link.domain import codeplug_import, codeplug_native, codeplug_snapshot, codeplug_wire  # noqa: E402

lib, EE = s3.lib, s3.EE


@pytest.fixture
def radio(lib):
    r = s3.Radio(lib)
    s3.full(r)
    return r


def read(radio):
    return codeplug_snapshot.read_snapshot(radio.exchange)[0]


def stored(radio, addr, n):
    return radio.flash(EE + addr, n)


def test_it_reads_what_the_firmware_stored_and_writes_nothing(radio):
    before, units = radio.flash(), radio.so.c_units()
    snap = read(radio)
    assert radio.flash() == before and radio.so.c_units() == units and set(radio.ops) == {0, 1, 2}
    ours, theirs = codeplug_native.decode(codeplug_native.image_of(snap.blocks)), radio.read()[0]
    assert ours["digest"] == theirs["digest"]                   # one fingerprint
    for k in ("callsign", "radio_name", "dmr_id", "channels", "zones", "contacts", "rx_lists"):
        assert ours[k] == theirs[k], k
    for c in ours["channels"]:                                  # and what the firmware's own decoder says
        name, v = radio.get(c["number"])
        assert name == c["name"].encode("latin-1") and v[:2] == [c["rx_hz"], c["tx_hz"]]


def test_the_native_blocks_are_the_radios(radio):
    snap = read(radio)
    for addr, block in snap.blocks.items():
        if addr not in (0x0000, 0x7000, 0xE000):                # the three blocks that can hold a secret are redacted
            assert block == stored(radio, addr, len(block)), hex(addr)


def test_tones_power_and_equal_names_survive(radio):
    so = radio.so
    assert radio.ch(20, "Same") and radio.ch(21, "Same") and radio.ch(22, "Loud")
    rec = 0x3790 + 56 * (22 - 1)
    radio.poke(EE + rec + 0x19, [200])                          # an unknown power byte: the radio uses full power
    radio.poke(EE + rec + 0x20, b"\x23\x80\x23\xC0")            # D023 normal to receive, inverted to send
    radio.poke(EE + 0x3790 + 56 * (21 - 1) + 0x20, b"\x85\x08\x30\x12")         # 88.5 and 123.0 Hz
    so.c_boot(0)
    snap = read(radio)
    ch = {c["number"]: c for c in codeplug_native.decode(codeplug_native.image_of(snap.blocks))["channels"]}
    assert (ch[22]["rx_tone"], ch[22]["tx_tone"], ch[21]["rx_tone"], ch[21]["tx_tone"]) == ("D023N", "D023I", "88.5", "123.0")
    v = (ctypes.c_uint32 * 4)()
    assert so.c_tones(22, v) and list(v) == [2, 0o23, 3, 0o23]  # the firmware's own decoder: DCS, inverted DCS
    assert ch[22]["power_stored"] == 200 and ch[22]["power_level"] == 4
    doc, notes = codeplug_import.convert(snap)
    raw = json.dumps(doc.to_dict(), ensure_ascii=False)
    assert raw.count("Same") >= 2 and [n for n in notes if "name" in str(n)] and [n for n in notes if "power_byte_full" in str(n)]


def test_a_change_while_reading_is_no_result(radio):
    radio.after = lambda n: radio.ch(1, "Changed") if n == 30 else None
    with pytest.raises(codeplug_wire.ReadError) as e:
        read(radio)
    assert "chang" in e.value.code
    radio.after = None


def test_passwords_of_a_radio_do_not_leave_it(radio):
    radio.poke(EE + 0x0100, b"PASSW0RD")
    radio.poke(EE + 0x7519, b"\x01")
    radio.poke(EE + 0x751C, b"\x12\x34\x56")
    radio.so.c_boot(0)
    img = b"".join(read(radio).blocks[a] for a in sorted(read(radio).blocks))
    assert b"PASSW0RD" not in img and b"\x12\x34\x56" not in img
