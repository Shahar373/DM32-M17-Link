# SPDX-License-Identifier: MIT
"""One power-on of one radio through the pinned flasher (RadioFoundry's stubtool.py, MIT), and what may be written in it.

Only the application area is ever written, by the tool's own write_image. Identification, writing and the check afterwards are
one boot-ROM session: another radio on the cable needs a power cycle, and that ends the session.
Not reachable from here: --force, --replace-stage, any write of the data flash, any write below 0xC000.
"""
import hashlib
import importlib.util
import io
import json
import os
import sys
import zlib

SECTOR, PROGMEM, DATA = 4096, 0x100000, 16 << 20
APP, SLOT = 0xC000, 0xE8000                      # application; the radio's own codec from SLOT to the end
SIZE = {"progmem": PROGMEM, "q128": DATA}
RF_WORD, MAKER_WORD = bytes.fromhex("80c02070"), bytes.fromhex("2c1101c0")
CAL_HEADER = bytes.fromhex("00400047FFFFFFFF")
CODE = (".py", ".pyc", ".pyd", ".pyw", ".so", ".dll", ".exe")


class Stop(Exception):
    """Refused or failed. written: False = the radio is as it was, None = not known, True = written but wrong."""

    def __init__(self, code, text, written=False):
        super().__init__(f"{code}: {text}")
        self.code, self.text, self.written = code, text, written


def sha(b):
    return hashlib.sha256(b).hexdigest()


def crcs(b):
    return [zlib.crc32(b[i:i + SECTOR]) for i in range(0, len(b), SECTOR)]


def cal_pages(q):
    """RadioFoundry's rule: the page of 0x1000..0xC8FFF whose last byte is 2."""
    return [a for a in range(0x1000, 0xC9000, SECTOR) if q[a + SECTOR - 1] == 2]


def spans(sectors):
    """[3, 4, 5, 9] -> '0x003000-0x005FFF, 0x009000-0x009FFF'"""
    out = []
    for s in sectors:
        if out and out[-1][1] == s:
            out[-1][1] = s + 1
        else:
            out.append([s, s + 1])
    t = ", ".join(f"0x{a * SECTOR:06X}-0x{b * SECTOR - 1:06X}" for a, b in out[:6])
    return t + (f" and {len(out) - 6} more" if len(out) > 6 else "")


class Tool:
    """The flasher's files in the kit. Every one is compared with the pin before any of them runs."""

    def __init__(self, root, pin):
        self.root, self.pin, self._mods = root, pin, None

    def problems(self):
        bad = []
        for name, want in self.pin["files"].items():
            p = os.path.join(self.root, *name.split("/"))
            if not os.path.isfile(p):
                bad.append(f"missing: {name}")
                continue
            with open(p, "rb") as f:
                if sha(f.read().replace(b"\r\n", b"\n")) != want:
                    bad.append(f"changed: {name}")
        for d, _, names in os.walk(self.root):
            for n in names:
                rel = os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/")
                if n.endswith(CODE) and rel not in self.pin["files"]:
                    bad.append(f"unlisted code: {rel}")
        return bad

    def modules(self):
        """(stubtool, codec tool)"""
        if self._mods is None:
            bad = self.problems()
            if bad:
                raise Stop("TOOL_CHANGED", "; ".join(bad[:4]))
            sys.dont_write_bytecode = True
            for name in [m for m in sys.modules if m.split(".")[0] in ("rfoundry", "codecmap")]:
                del sys.modules[name]
            mods = []
            for alias, rel in (("stubtool", "stub/stubtool.py"), ("codec", "tools/hrc7000_codec.py")):
                spec = importlib.util.spec_from_file_location(f"lrdkit_{alias}", os.path.join(self.root, *rel.split("/")))
                m = importlib.util.module_from_spec(spec)
                path = list(sys.path)
                try:
                    spec.loader.exec_module(m)
                finally:
                    sys.path[:] = path
                mods.append(m)
            self._mods = tuple(mods)
        return self._mods


class Session:
    """From power-on to power-off. The port is open while the radio is still off: opening it can move the line that is also PTT."""

    def __init__(self, tool, port, log=lambda m: None):
        self.st, self.codec = tool.modules()
        self.port, self.writing, self.done = port, False, 0
        self.radio = self.st.Radio(port, log=lambda m: log(str(m)))

    def _call(self, what, fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except Stop:
            raise
        except self.st.DumpError as e:
            said = isinstance(e, self.st.StatusError) or "reads back wrong" in str(e) or "verify after write" in str(e)
            raise Stop("RADIO_SAID_NO" if said else "NO_ANSWER", f"{what}: {e}", self._outcome())
        except Exception as e:                       # the port is gone, or the tool itself failed: never taken for success
            raise Stop("LINK_LOST" if isinstance(e, OSError) else "TOOL_FAILED", f"{what}: {type(e).__name__}: {e}", self._outcome())

    def _outcome(self):
        return None if self.writing else False

    def start(self, wait_s=120):
        self._call("boot ROM", self.radio.start, wait_s, None, self.st.LOAD_ADDR, slow=True, board="dm32")
        self._call("board profile", self.radio.configure, "dm32")
        if not self.radio.sector_op:
            raise Stop("TOOL_FAILED", "the loader in the radio is older than protocol 7")

    def ids(self):
        return {m: self._call("chip id", self.radio.jedec, m).hex() for m in SIZE}

    def read(self, mem, progress=None):
        buf = io.BytesIO()
        self._call(f"read {mem}", self.radio.dump, buf, mem, 0, SIZE[mem], progress=progress and (lambda x, e: progress(x, SIZE[mem])))
        if len(buf.getvalue()) != SIZE[mem]:
            raise Stop("TOOL_FAILED", f"read {mem}: {len(buf.getvalue())} of {SIZE[mem]} bytes")
        return buf.getvalue()

    def crcs(self, mem, progress=None):
        """CRC-32 of every sector, computed by the radio."""
        self._call("chip id", self.radio.check_id, mem)
        out, n, w = [], SIZE[mem] // SECTOR, self.st.WINDOW
        for i in range(0, n, w):
            out += [c for c, _ in self._call(f"checksums {mem}", self.radio.sums, mem, i * SECTOR, min(w, n - i))]
            if progress:
                progress(i * SECTOR, SIZE[mem])
        return out

    def check(self, image):
        if not image or len(image) > PROGMEM - APP or image[:4] != RF_WORD:
            raise Stop("WRONG_IMAGE", "not a RadioFoundry application of the right size")
        why = self.st.image_board_check(image, "dm32")
        if why or b"RadioFoundry" not in image:
            raise Stop("WRONG_IMAGE", why or "the image does not name RadioFoundry")

    def write_app(self, image, progress=None):
        """From 0xC000. Sectors that already match are left alone; the tool verifies by CRC."""
        self.check(image)

        def step(i, n):
            self.done = i + 1
            if progress:
                progress(i + 1, n)
        self.writing = True                           # from here every failure is "not known": the first sector may be erased already
        return self._call("write", self.radio.write_image, image, progress=step)


def examine(s, backup, known, progress=None, calibration_changed=False):
    """What is on the cable, against the backup -> dict of differing sectors. Raises for a radio that is not the one of the backup.

    calibration_changed: the owner says so, for the way back only. Then bootloader, codec and all the rest of the data memory have to prove that it is this radio."""
    ids = s.ids()
    want = {"progmem": known["program_flash_jedec"], "q128": known["data_flash_jedec"]}
    if ids != want:
        raise Stop("WRONG_RADIO", f"chips {ids['progmem']} and {ids['q128']}; radio {known['label']} has {want['progmem']} and {want['q128']}")
    diff = {}
    for m in SIZE:
        have = s.crcs(m, progress and (lambda x, n, m=m: progress(m, x, n)))
        diff[m] = [i for i, (a, b) in enumerate(zip(have, backup["crc"][m])) if a != b]
        backup.setdefault("now", {})[m] = have
    cal = known["calibration_address"] // SECTOR
    if calibration_changed and (diff["q128"] != [cal] or any(i >= SLOT // SECTOR for i in diff["progmem"])):
        raise Stop("WRONG_RADIO", f"not only the calibration page is different: data memory {spans(diff['q128']) or '-'}. Nothing may be written; keep the output and ask")
    if cal in diff["q128"] and not calibration_changed:
        raise Stop("WRONG_RADIO", "the calibration page is not the one in the backup: another radio, or its calibration changed. Nothing may be written")
    boot = [i for i in diff["progmem"] if i < APP // SECTOR]
    if boot:
        raise Stop("BOOTLOADER_DIFFERS", f"below 0xC000 the program flash is not as in the backup ({spans(boot)}). Nothing may be written; keep the output and ask")
    return diff


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
