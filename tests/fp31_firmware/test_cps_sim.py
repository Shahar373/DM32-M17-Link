# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SIMULATION: the read-only reader through a real serial port (a pty) against cps_sim.py: framing, split answers, and what a reader must keep."""
from __future__ import annotations

import os
import pathlib
import select
import struct
import subprocess
import sys
import termios
import time
import tty

import pytest
import test_cps as t
import test_write_gate as g  # skips the module without overlay 3400
from test_cps import rc

HERE = pathlib.Path(__file__).resolve().parent


class Port:
    def __init__(self, *args):
        self.p = subprocess.Popen([sys.executable, str(HERE / "cps_sim.py"), *args], stdout=subprocess.PIPE, text=True, env={**os.environ, "M17LINK_FW_TREE": str(t.TREE)})
        self.fd = os.open(self.p.stdout.readline().strip(), os.O_RDWR | os.O_NOCTTY)
        tty.setraw(self.fd, termios.TCSANOW)

    def exchange(self, q, timeout=5.0):
        os.write(self.fd, q)
        got, end = b"", time.monotonic() + timeout
        while time.monotonic() < end:
            if select.select([self.fd], [], [], 0.2)[0]:
                got += os.read(self.fd, 4096)
                if len(got) >= 6 and len(got) >= 8 + struct.unpack_from("<H", got, 4)[0]:
                    return got
        raise TimeoutError(len(got))

    def close(self):
        os.close(self.fd)
        self.p.terminate()
        self.p.wait(10)


@pytest.fixture(params=[(), ("--chunk", "61")], ids=["whole", "split"])
def port(request):
    p = Port(*request.param)
    yield p
    p.close()


def test_a_whole_read_through_the_port(port, tmp_path):
    img = rc.Reader(port.exchange).image()
    d = rc.decode(img)
    import cps_sim
    direct = cps_sim.make(tmp_path)
    assert d["digest"] == direct.read()[0]["digest"]
    ch = {c["number"]: c for c in d["channels"]}
    assert bytes.fromhex(ch[5]["name_raw"]).decode("iso8859-8") == "בית ספר"       # shown as Latin-1 by today's firmware; the bytes are kept
    assert ch[6]["name"] == ch[7]["name"] == "FM 6"                              # equal names stay two channels: the number is the reference
    assert [z["name"] for z in d["zones"]].count("Home") == 2
    assert (ch[1]["rx_tone"], ch[1]["tx_tone"], ch[2]["rx_tone"], ch[2]["tx_tone"]) == tuple(map(rc.tone, (0x1230, 0x8023, 0xC754, 0xFFFF)))
    assert None not in map(rc.tone, (0x1230, 0x8023, 0xC754)) and len({str(rc.tone(v)) for v in (0x1230, 0x8023, 0xC754, 0xFFFF)}) == 4
    assert (ch[3]["power_stored"], ch[4]["power_stored"]) == (2, 0x63)            # exact, whatever level the radio makes of them
    assert "SECRETSECRET" not in str(d)


def test_the_port_refuses_a_write_and_other_commands(port):
    import binascii
    def raw(cmd, args):
        body = bytes([cmd, 9]) + struct.pack("<H", len(args)) + args
        return port.exchange(b"\xA5\x5A" + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF)))
    assert raw(0x1C, bytes([g.BEGIN, 0]))[6:8] == g.NOT_AUTHORIZED
    assert raw(0x0A, b"\0")[6] == 2


def test_studios_reader_gets_the_same_from_the_firmware_code(tmp_path):
    """S2's reader (m17link.domain), when it is in this tree: the same configuration, every byte, no write. Runs by itself after the merge."""
    if str(t.ROOT / "host/sdk/python") not in sys.path:
        sys.path.append(str(t.ROOT / "host/sdk/python"))
    snapshot = pytest.importorskip("m17link.domain.codeplug_snapshot", reason="S2's reader is not in this tree")
    wire = pytest.importorskip("m17link.domain.codeplug_wire")
    import cps_sim
    radio = cps_sim.make(tmp_path)
    units = radio.so.c_units()
    snap, _ = snapshot.read_snapshot(radio.exchange)
    assert radio.so.c_units() == units
    assert snap.config == radio.read()[0]
    assert snapshot.Snapshot.from_json(snap.to_json()).blocks == snap.blocks
    for a in wire.BLOCKS:
        assert a == wire.SETTINGS_BLOCK or snap.blocks[a] == radio.flash(t.EE + a, 4096), hex(a)
    assert b"SECRETSECRET" not in snap.image
    with pytest.raises(PermissionError):
        wire.request(g.BEGIN, b"\0", 1)
