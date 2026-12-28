# SPDX-License-Identifier: MIT
"""A made-up radio (SIMULATION). The flasher's own FakeRadio answers, so every byte goes through the pinned tool's real protocol
code; this adds chip IDs, power cuts and cable faults at chosen requests, and a clock that costs no time. After
updater/m17link_updater/sim.py of FP3.1. No port is opened, and no firmware runs: what a radio does with an image is not shown here.
"""
import random
import struct
import zlib

import flash as F

ERASE_PROGRAM_S = 0.12              # ASSUMED for one 4 KB sector; not measured
WRITE_OP, SUM_OP, READ_OP = 0x0E, 0x07, 0x09


class Clock:
    """Stands in for `time` inside the loaded tool only."""

    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    perf_counter = time = monotonic

    def sleep(self, s):
        self.t += max(0.0, s)


def codec_slot(seed):
    """Random bytes in the form that the tool's parse_slot accepts. Not a codec."""
    r = random.Random(seed)
    code, tables = struct.pack("<2I", 0x152514D8, 0x74C776CD) + r.randbytes(40000), r.randbytes(12152)
    code_off, tab_off = 128, 128 + 40008
    rel = tab_off + len(tables)
    crc = zlib.crc32(b"", zlib.crc32(tables, zlib.crc32(code)))
    head = struct.pack("<8I7I4I", 0x43524444, 2, code_off, len(code), 0x20000000, tab_off, len(tables), 0x20010000, *[0] * 7, 1, crc, rel, 0)
    b = head + bytes(code_off - len(head)) + code + tables
    return b + b"\xff" * (F.PROGMEM - F.SLOT - len(b))


def fixture(known, seed, app_size=764152):
    """SYNTHETIC contents of a radio like `known`: {"progmem", "q128"}"""
    r = random.Random(seed)
    app = F.RF_WORD + b"SYNTHETIC\0RadioFoundry\0DM-32UV\0"
    app += r.randbytes(app_size - len(app))
    q = bytearray(b"\xff" * F.DATA)
    for a in range(0xD0000, 0xD8000, F.SECTOR):
        q[a:a + F.SECTOR] = r.randbytes(F.SECTOR)
    c = known["calibration_address"]
    q[c:c + F.SECTOR] = F.CAL_HEADER + r.randbytes(F.SECTOR - 9) + b"\2"
    return {"progmem": r.randbytes(F.APP) + app + b"\xff" * (F.SLOT - F.APP - app_size) + codec_slot(seed), "q128": bytes(q)}


class SimRadio:
    def __init__(self, tool, images, ids):
        self.st, _ = tool.modules()
        if not isinstance(self.st.time, Clock):
            self.st.time = Clock()
        self.clock, self.images, self.ids = self.st.time, dict(images), {k: bytes.fromhex(v) for k, v in ids.items()}
        self.fault = None                   # (op, nth, "unplugged" | "silent" | "power" | "torn")
        self.answers, self.bad_write, self.sessions, self.counts, self.dead = True, 0, 0, {}, None

    def port(self, _name=None):
        """Connected and switched on once."""
        st, me, univ = self.st, self, self.st.stub_univ_image()
        self.sessions += 1
        self.dead, self.counts = None, {}

        class Port(st.FakeRadio):
            def read(self, n):
                if me.dead == "unplugged":
                    raise OSError(5, "SIMULATED: the port is gone")
                out = b"" if me.dead or not me.answers else super().read(n)
                if out:
                    me.clock.t += len(out) * 10 / self.baudrate
                else:
                    me.clock.t += self.timeout or 0.02
                return out

            def write(self, b):
                if me.dead == "unplugged":
                    raise OSError(5, "SIMULATED: the port is gone")
                me.clock.t += len(b) * 10 / self.baudrate
                if not me.dead and me.answers:
                    super().write(b)
                return len(b)

            def close(self):
                pass

            def step(self):
                ib = self.inb
                n = ib[2] << 8 | ib[3] if len(ib) >= 6 else 0
                if self.running and len(ib) >= 6 + n and len(ib) >= 6 and ib[0] == 2:
                    op, p = ib[1], bytes(ib[6:6 + n])
                    if op != WRITE_OP or len(p) > 10:
                        me.counts[op] = me.counts.get(op, 0) + 1
                        if me.fault and me.fault[:2] == (op, me.counts[op]):
                            me._break(op, p, me.fault[2])
                            ib.clear()
                            return False
                    if op == WRITE_OP and len(p) > 10:
                        me.clock.t += ERASE_PROGRAM_S
                        self.bad_write, me.bad_write = me.bad_write or self.bad_write, 0
                    if op == 0x05 and p[10:11] == b"\x9f":
                        del ib[:6 + n]
                        self.requests += 1
                        self.out += self.frame(st.OK, me.ids["progmem" if int.from_bytes(p[:4], "big") == st.SSI_PROG else "q128"])
                        return True
                return super().step()

        f = Port(self.images, stub_len=(len(univ) + st.BLOCK - 1) // st.BLOCK * st.BLOCK)
        f.univ = {"run": 0x30000, "end": st.univ_layout(univ)[1], "board": 0, "flags": 0, "honor": True}
        f.write_op = True
        return f

    def _break(self, op, p, mode):
        """power: the sector being written is left erased; torn: half of it is programmed; the others lose the cable only."""
        if op == WRITE_OP and mode in ("power", "torn"):
            a = int.from_bytes(p[6:10], "big")
            img = bytearray(self.images["progmem"])
            half = p[10:10 + F.SECTOR // 2] if mode == "torn" else b""
            img[a:a + F.SECTOR] = half + b"\xff" * (F.SECTOR - len(half))
            self.images["progmem"] = bytes(img)
        self.dead = mode
