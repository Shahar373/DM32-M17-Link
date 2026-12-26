#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""SIMULATION: a radio to run a codeplug reader against (docs/fp31/s3/CPS_AUDIT.md), Linux and macOS. The answers are the firmware's own code
(codeplug, journal, cps_fast.c, and the write gate) on a simulated flash with an invented configuration; only the debug link's framing is here.

    M17LINK_FW_TREE=TREE python3 tests/fp31_firmware/cps_sim.py [--allow] [--chunk N]

prints the name of a serial port (a pty) and serves it until it is stopped. --allow: the operator has opened the write window (once, five minutes).
--chunk N: the answers come N bytes at a time, as a cable may deliver them. It is no radio: no KISS, no other debug link command. The
configuration holds what a reader must keep: tones, all power levels and a byte that is none, equal names, a Hebrew ISO 8859-8 name, a stale M17
tag, both contact kinds, an entry of the settings area that must not be shown."""
import argparse
import binascii
import os
import pathlib
import struct
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_cps as t  # noqa: E402

EE = t.EE


def configuration(r):
    """What the simulated radio holds."""
    t.full(r)
    ch = EE + 0x3790
    r.poke(ch + 0x20, struct.pack("<HH", 0x1230, 0x8023))                   # 1: CTCSS 123.0, DCS 023 normal
    r.poke(ch + 56 + 0x20, struct.pack("<HH", 0xC754, 0xFFFF))              # 2: DCS 754 inverted, none
    r.poke(ch + 2 * 56 + 0x19, b"\x02")                                     # 3: a power byte between two levels
    r.poke(ch + 3 * 56 + 0x19, b"\x63")                                     # 4: one that is no level: full power
    r.poke(ch + 4 * 56, "בית ספר".encode("iso8859-8").ljust(16, b"\xff"))   # 5
    assert r.ch(7, "FM 6") and r.zone(2, "Home", [2, 7])                    # two channels and two zones of one name
    assert r.m17(20, "Renamed") and r.so.c_kv(0x0301, b"SECRETSECRET", 12)
    r.poke(ch + 19 * 56, b"New name".ljust(16, b"\xff"))                    # 20: its M17 part is tied to the old name
    r.so.c_boot(0)


def frames(buf):
    """Whole requests at the front of buf; what is not one is dropped, as the radio does."""
    while True:
        i = buf.find(b"\xa5\x5a")
        if i < 0:
            del buf[:max(0, len(buf) - 1)]
            return
        del buf[:i]
        if len(buf) < 6:
            return
        n = 8 + struct.unpack_from("<H", buf, 4)[0]
        if len(buf) < n:
            return
        q = bytes(buf[:n])
        if n > 2048 or binascii.crc_hqx(q[2:-2], 0xFFFF) != struct.unpack("<H", q[-2:])[0]:
            del buf[:2]
            continue
        del buf[:n]
        yield q


def answer(radio, q):
    if q[2] != 0x1C:
        body = bytes([q[2] | 0x80, q[3]]) + struct.pack("<H", 1) + b"\2"    # any other command: not here
        return b"\xa5\x5a" + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF))
    return radio.exchange(q)


def make(folder, allow=False):
    import test_write_gate as g
    r = g.Radio(t.build(pathlib.Path(folder) / "radio.so", *(f"-D{f}" for f in g.FLAGS), extra=("radio/m17link_tx_guard", "debuglink/debuglink_cpkv")))
    configuration(r)
    r.key()
    if allow:
        assert r.allow()
    return r


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--allow", action="store_true")
    p.add_argument("--chunk", type=int, default=0)
    a = p.parse_args()
    import pty
    import select
    import tty
    with tempfile.TemporaryDirectory() as d:
        radio = make(d, a.allow)
        host, port = pty.openpty()
        tty.setraw(port)
        print(os.ttyname(port), flush=True)
        buf, last = bytearray(), time.monotonic()
        while True:
            if select.select([host], [], [], 0.05)[0]:
                buf += os.read(host, 4096)
            now = time.monotonic()
            radio.wait(int((now - last) * 1000))
            last = now
            for q in frames(buf):
                out = answer(radio, q)
                step = a.chunk or len(out)
                for i in range(0, len(out), step):
                    os.write(host, out[i:i + step])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
