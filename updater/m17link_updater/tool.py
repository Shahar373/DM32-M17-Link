# SPDX-License-Identifier: MIT
"""The controlled adapter around the external flasher, RadioFoundry's stubtool.py (MIT).

Nothing of the flasher is rewritten or copied: the pinned file is loaded from the operator's checkout and its own Radio
class does every transfer. The adapter adds what an updater needs:

* every file the tool loads is compared with tool_pin.json before any of them runs, and unlisted code beside them is refused;
* one object holds one power-on session, so identification and writing happen on the same boot of the same radio;
* no option that writes anything but the application region exists here (no replace_stage, no force, no data flash);
* cancel is honoured while reading and waiting, never once writing has begun;
* bytes on the cable are counted, for the timing report.
"""
import importlib.util
import io
import json
import os
import sys
import time

from . import layout
from .errors import FAILED, NOT_STARTED, UNKNOWN, Cancelled, UpdateError

PIN_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool_pin.json")
BOARD = "dm32"
_CODE = (".py", ".pyc", ".pyd", ".so", ".dll")
_CODE_DIRS = ("stub", "tools/rfoundry", "tools/rfoundry/rfoundry")   # each is on the tool's import path


def load_pin(path=PIN_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class FlashTool:
    """A verified checkout of the flasher."""

    def __init__(self, root, pin=None):
        self.root = os.path.abspath(root) if root else None
        self.pin = pin or load_pin()
        self._mods = None

    def problems(self):
        """Why this checkout may not be run; empty when it may."""
        if not self.root or not os.path.isdir(self.root):
            return ["no RadioFoundry checkout configured"]
        out = []
        for name, want in self.pin["files"].items():
            p = os.path.join(self.root, *name.split("/"))
            if not os.path.isfile(p):
                out.append(f"missing: {name}")
                continue
            with open(p, "rb") as f:
                if layout.sha256(f.read().replace(b"\r\n", b"\n")) != want:
                    out.append(f"changed: {name}")
        for d in _CODE_DIRS:
            full = os.path.join(self.root, *d.split("/"))
            if os.path.isdir(full):
                for n in sorted(os.listdir(full)):
                    if n.endswith(_CODE) and f"{d}/{n}" not in self.pin["files"]:
                        out.append(f"unlisted code: {d}/{n}")
        return out

    def describe(self):
        bad = self.problems()
        return {"name": self.pin["name"], "commit": self.pin["commit"], "license": self.pin["license"], "available": not bad,
                "problems": bad[:8],
                "capabilities": ["app_write_changed_sectors", "sector_crc_read", "crc_verify_after_write", "checked_read",
                                 "raised_baud_optional", "no_dm32_data_flash_write"]}

    def modules(self):
        """(stubtool, codec tool), loaded once, only after the files were checked."""
        if self._mods is None:
            bad = self.problems()
            if bad:
                raise UpdateError("tool_unavailable", "; ".join(bad[:4]))
            sys.dont_write_bytecode = True
            tag = self.pin["commit"][:8]
            for name in [m for m in sys.modules if m.split(".")[0] in ("rfoundry", "codecmap")]:
                del sys.modules[name]                       # never a package of another checkout
            mods = []
            for alias, rel in (("stubtool", "stub/stubtool.py"), ("codec", "tools/hrc7000_codec.py")):
                spec = importlib.util.spec_from_file_location(f"m17link_ext_{alias}_{tag}", os.path.join(self.root, *rel.split("/")))
                mod = importlib.util.module_from_spec(spec)
                path = list(sys.path)
                try:
                    spec.loader.exec_module(mod)
                finally:
                    sys.path[:] = path
                mods.append(mod)
            self._mods = tuple(mods)
        return self._mods

    def serial_port(self, path):
        """The real port. Opening can move control lines, and on this cable the data line is the PTT line: the radio is OFF."""
        import serial
        st, _ = self.modules()
        try:
            port = st.open_port(serial, path)
            if os.name == "posix":
                port.exclusive = True
        except (OSError, ValueError, serial.SerialException) as e:
            raise UpdateError("port_unavailable", str(e), retryable=True)
        return port

    def codec_slot_valid(self, slot):
        return self.modules()[1].parse_slot(slot) is not None


class _Port:
    """The serial port as the tool sees it: counts bytes, and lets a cancel interrupt a read before writing starts."""

    def __init__(self, inner, session):
        self.__dict__["_inner"], self.__dict__["_session"] = inner, session

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)

    def read(self, n=1):
        s = self._session
        if not s.writing and s.cancelled():
            raise Cancelled()
        data = self._inner.read(n)
        s.stats["rx_bytes"] += len(data)
        if s.wire_time:
            s.wire_time(len(data), getattr(self._inner, "baudrate", 115200))
        return data

    def write(self, data):
        s = self._session
        s.stats["tx_bytes"] += len(data)
        if s.wire_time:
            s.wire_time(len(data), getattr(self._inner, "baudrate", 115200))
        return self._inner.write(data)


class Session:
    """One power-on of one radio: boot ROM, RAM loader, board profile. It ends when the radio is switched off."""

    def __init__(self, tool, port, *, cancelled=lambda: False, log=lambda m: None, baud="off", wire_time=None):
        self.st, _ = tool.modules()
        self.cancelled, self.log, self.baud = cancelled, log, baud
        self.writing, self.sectors_written = False, 0
        self.stats = {"tx_bytes": 0, "rx_bytes": 0}
        self.wire_time = wire_time              # simulation only: advances a virtual clock
        self._raw = port
        self.radio = self.st.Radio(_Port(port, self), log=self._log)

    def _log(self, msg):
        self.log(str(msg))

    def _call(self, what, fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except Cancelled:
            raise
        except UpdateError:
            raise
        except self.st.DumpError as e:
            # FAILED only when the radio itself said what went wrong. Anything else during a write is a lost link: unknown
            said = isinstance(e, self.st.StatusError) or "reads back wrong" in str(e) or "verify after write" in str(e)
            outcome = NOT_STARTED if not self.writing else FAILED if said else UNKNOWN
            silent = "no clean reply" in str(e) or "did not start its serial boot ROM" in str(e) or isinstance(e, self.st.DeafRadio)
            code = "tool_error" if said or not (silent or self.writing) else "link_lost" if self.writing else "radio_no_answer"
            raise UpdateError(code, f"{what}: {e}", outcome, retryable=not self.writing)
        except Exception as e:                  # the port vanished, or the tool itself failed: never taken for success
            outcome = UNKNOWN if self.writing else NOT_STARTED
            raise UpdateError("link_lost" if isinstance(e, OSError) else "tool_crashed", f"{what}: {type(e).__name__}: {e}", outcome)

    def start(self, wait_s=120):
        self._call("boot ROM", self.radio.start, wait_s, None, self.st.LOAD_ADDR, slow=True, board=BOARD)
        self._call("board profile", self.radio.configure, BOARD)
        if not self.radio.sector_op:
            raise UpdateError("tool_error", "the loader in the radio is older than protocol 7")
        if self.baud == "auto":
            self._call("raise baud", self.radio.auto_baud)

    def chip_ids(self):
        return {m: self._call("chip id", self.radio.jedec, m).hex() for m in ("progmem", "q128")}

    def read(self, mem, start, end, progress=None):
        buf = io.BytesIO()
        self._call(f"read {mem}", self.radio.dump, buf, mem, start, end,
                   progress=None if progress is None else lambda x, e: progress(x - start, end - start))
        data = buf.getvalue()
        if len(data) != end - start:
            raise UpdateError("tool_error", f"read {mem}: {len(data)} of {end - start} bytes", UNKNOWN if self.writing else NOT_STARTED)
        return data

    def progmem_crcs(self):
        """CRC-32 of every program flash sector, computed by the radio. About 1.3 KB on the cable for 1 MiB."""
        st, out = self.st, []
        self._call("chip id", self.radio.check_id, "progmem")
        count = layout.PROGMEM // layout.SECTOR
        for i in range(0, count, st.WINDOW):
            out += [c for c, _ in self._call("sector CRCs", self.radio.sums, "progmem", i * layout.SECTOR, min(st.WINDOW, count - i))]
        return out

    def check_image_board(self, image):
        why = self.st.image_board_check(image, BOARD)
        if why:
            raise UpdateError("incompatible", why)

    def write_app(self, image, progress=None):
        """Write the application region from 0xC000; only sectors that differ. The bootloader and, for an image that ends at
        the codec slot, the codec are outside what is written."""
        if not image or len(image) > layout.PROGMEM - layout.APP_BASE:
            raise UpdateError("incompatible", f"{len(image)} bytes do not fit the application area")
        self.writing = True

        def step(i, n):
            self.sectors_written = i + 1
            if progress:
                progress(i, n)
        t0 = time.monotonic()
        try:
            written, kept = self._call("write", self.radio.write_image, image, progress=step)
        except UpdateError as e:
            if not self.sectors_written:        # the tool refused before the first erase: the radio is as it was
                e.outcome = NOT_STARTED
            raise
        self.stats["write_s"] = time.monotonic() - t0
        return written, kept

    def close(self):
        close = getattr(self._raw, "close", None)
        if close:
            try:
                close()
            except OSError:
                pass
