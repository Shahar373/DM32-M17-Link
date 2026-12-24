# SPDX-License-Identifier: MIT
"""A made-up radio for tests, the demo and the timing report (SIMULATION; SYNTHETIC images, codec and calibration).

The radio is the flasher's own FakeRadio, so every byte goes through the pinned tool's real protocol code. This adds chip
IDs, a power switch, faults at chosen requests, and a virtual clock: waiting costs no real time, and the clock advances
by the time the bytes would take on the cable. No port is opened.
"""
import json
import os
import random
import struct
import zlib

from . import device, layout, manifest

ERASE_PROGRAM_S = 0.12      # ASSUMED time for the radio to erase and program one 4 KB sector; not measured on a DM32


class VirtualTime:
    """Stands in for the ``time`` module inside the loaded tool only."""

    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    perf_counter = time = monotonic

    def sleep(self, s):
        self.t += max(0.0, s)


def codec_slot(seed=7):
    """A slot that RadioFoundry's parse_slot accepts, filled with random bytes. Not a codec."""
    r = random.Random(seed)
    code = struct.pack("<2I", 0x152514D8, 0x74C776CD) + r.randbytes(40000)
    tables = r.randbytes(12152)
    code_off, tab_off = 128, 128 + len(code)
    tab_off += -tab_off % 4
    rel_off = tab_off + len(tables) + (-len(tables) % 4)
    crc = zlib.crc32(b"", zlib.crc32(tables, zlib.crc32(code))) & 0xFFFFFFFF
    head = struct.pack("<8I7I4I", 0x43524444, 2, code_off, len(code), 0x20000000, tab_off, len(tables), 0x20010000,
                       0, 0, 0, 0, 0, 0, 0, 1, crc, rel_off, 0)
    body = bytearray(rel_off)
    body[:len(head)] = head
    body[code_off:code_off + len(code)] = code
    body[tab_off:tab_off + len(tables)] = tables
    return bytes(body)


def fixture_app(st, size=764152, seed=1, base=None, changed_sectors=None):
    """A synthetic application image. With ``base``, a copy of it with ``changed_sectors`` sectors rewritten."""
    r = random.Random(seed)
    if base is not None:
        out = bytearray(base)
        for i in r.sample(range(1, len(base) // layout.SECTOR), changed_sectors):
            out[i * layout.SECTOR:(i + 1) * layout.SECTOR] = r.randbytes(layout.SECTOR)
        return bytes(out)
    names = b"".join(n.encode() + b"\0" for n in st.C7_BOARDS["dm32"]["names"])
    head = layout.RF_WORD + b"SYNTHETIC\0RadioFoundry\0" + names
    return head + r.randbytes(size - len(head))


class SimRadio:
    def __init__(self, tool, label="B", app=None, seed=2, cal_seed=None):
        self.tool = tool
        st, _ = tool.modules()
        self.st = st
        if not isinstance(st.time, VirtualTime):
            st.time = VirtualTime()
        self.clock = st.time
        r = random.Random(seed)
        known = device.KNOWN[label]
        self.label, self.cal_addr = label, known["calibration_addr"]
        self.ids = {"progmem": bytes.fromhex(device.PROGMEM_JEDEC), "q128": bytes.fromhex(known["data_flash_jedec"])}
        slot = codec_slot(seed)
        self.slot = slot + b"\xff" * (layout.PROGMEM - layout.CODEC_SLOT - len(slot))
        self.boot = r.randbytes(layout.APP_BASE)
        app = app if app is not None else fixture_app(st, seed=seed)
        q = bytearray(b"\xff" * layout.DATAFLASH)
        cal = random.Random(cal_seed if cal_seed is not None else seed + 100).randbytes(layout.SECTOR - 9)
        q[self.cal_addr:self.cal_addr + layout.SECTOR] = layout.CAL_HEADER + cal + bytes([layout.CAL_ID])
        self.images = {"progmem": self.boot + layout.pad_app(app) + self.slot, "q128": bytes(q)}
        self.fault = None           # (op, nth, mode): at the nth request with that op, the "cable" or the power goes
        self.counts = {}
        self.dead = None
        self.bad_write = 0
        self.never_answers = False
        self.on_request = None      # hook(op, nth), e.g. to cancel at a chosen moment
        self.sessions = 0

    # ---- what the engine uses --------------------------------------------------------------------------
    def port(self, _path=None):
        """A new power-on of this radio."""
        st, radio = self.st, self
        self.sessions += 1
        self.dead, self.counts = None, {}
        univ = st.stub_univ_image()

        class Port(st.FakeRadio):
            def read(self, n):
                if radio.dead == "unplugged":
                    raise OSError(5, "SIMULATED: the port is gone")
                if radio.dead or radio.never_answers:
                    radio.clock.t += self.timeout or 0.02
                    return b""
                out = super().read(n)
                if not out:
                    radio.clock.t += self.timeout or 0.02
                return out

            def write(self, b):
                if radio.dead == "unplugged":
                    raise OSError(5, "SIMULATED: the port is gone")
                if radio.dead or radio.never_answers:
                    return len(b)
                super().write(b)
                return len(b)

            def step(self):
                ib = self.inb
                if self.running and len(ib) >= 6 and ib[0] == 0x02 and len(ib) >= 6 + (ib[2] << 8 | ib[3]):
                    op, payload = ib[1], bytes(ib[6:6 + (ib[2] << 8 | ib[3])])
                    n = radio.counts[op] = radio.counts.get(op, 0) + 1
                    if radio.on_request:
                        radio.on_request(op, n)
                    if radio.fault and radio.fault[0] == op and radio.fault[1] == n:
                        radio._break(op, payload, radio.fault[2])
                        ib.clear()
                        return False
                    if op == 0x0E and len(payload) > 10:
                        radio.clock.t += ERASE_PROGRAM_S
                        if radio.bad_write:
                            self.bad_write, radio.bad_write = radio.bad_write, 0
                    tx = payload[10:11]
                    if op == 0x05 and tx == b"\x9f":
                        del ib[:6 + len(payload)]
                        self.requests += 1
                        mem = "progmem" if int.from_bytes(payload[:4], "big") == st.SSI_PROG else "q128"
                        self.out += self.frame(st.OK, radio.ids[mem])
                        return True
                return super().step()

        fake = Port(self.images, stub_len=(len(univ) + st.BLOCK - 1) // st.BLOCK * st.BLOCK)
        fake.univ = {"run": 0x30000, "end": st.univ_layout(univ)[1], "board": 0, "flags": 0, "honor": True}
        fake.write_op = True
        return fake

    def _break(self, op, payload, mode):
        """mode: 'unplugged' (the port errors), 'silent' (radio end of the cable), 'power' (off, the sector being
        written is left erased), 'torn' (off, half of that sector programmed)."""
        if op == 0x0E and mode in ("power", "torn") and len(payload) > 10:
            a = int.from_bytes(payload[6:10], "big")
            img = bytearray(self.images["progmem"])
            half = payload[10:10 + layout.SECTOR // 2] if mode == "torn" else b""
            img[a:a + layout.SECTOR] = half + b"\xff" * (layout.SECTOR - len(half))
            self.images["progmem"] = bytes(img)
        self.dead = "unplugged" if mode == "unplugged" else "off"

    def wire_time(self, n, baud):
        self.clock.t += n * 10 / baud

    # ---- registration material, as the FP3 kit would leave it ------------------------------------------
    def kit_folder(self, root, stock=False):
        """<root>/backup and <root>/fp3 for this radio. ``stock``: the backup holds the maker's firmware."""
        pm = self.images["progmem"]
        if stock:
            r = random.Random(9)
            pm = self.boot + layout.VENDOR_WORD + r.randbytes(layout.PROGMEM - layout.APP_BASE - 4)
        q = self.images["q128"]
        log = "progmem  JEDEC %s, x\nq128     JEDEC %s, x\n" % (self.ids["progmem"].hex(), self.ids["q128"].hex())
        for name in ("read1", "read2"):
            d = os.path.join(root, "backup", name)
            os.makedirs(d, exist_ok=True)
            for f, data in (("progmem.bin", pm), ("q128.bin", q), ("read.json", json.dumps({"output": log}).encode())):
                with open(os.path.join(d, f), "wb") as out:
                    out.write(data)
        with open(os.path.join(root, "backup", "cal_page.bin"), "wb") as f:
            f.write(q[self.cal_addr:self.cal_addr + layout.SECTOR])
        os.makedirs(os.path.join(root, "fp3"), exist_ok=True)
        app = self.images["progmem"][layout.APP_BASE:layout.CODEC_SLOT].rstrip(b"\xff")
        with open(os.path.join(root, "fp3", f"M17Link-FP3-TRX-SIM-MERGED-RADIO-{self.label}.bin"), "wb") as f:
            f.write(layout.pad_app(app) + self.slot.rstrip(b"\xff"))
        return root


def commit_of(n):
    return ("%x" % n) * 40


def artifact(app, n=1, **kw):
    kw.setdefault("label", "candidate")
    return manifest.make(app, commit=commit_of(n), profile="m17link-fp3-full", version=f"SIM-{n}", **kw), app
