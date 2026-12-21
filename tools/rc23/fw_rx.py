# SPDX-License-Identifier: MIT
"""RC2.3 C4B: build and drive tools/rc23/fw_rx_harness.c, the real firmware code of the Gateway's DM32 (KISS port, TX rules,
packet encoder) and of the field handheld (soft modem, framer, M17 decoder, app dispatch, report receiver) as a host process.
HOST only: nothing here opens a serial port or an SDR.

It needs the RadioFoundry tree with this project's overlays (``firmware/_work/pr``, or ``M17LINK_FW_TREE``) and a C compiler.
``available()`` says why not; CI has no such tree and skips the tests that use it."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np

from m17link.bearer import encode_callsign
from m17link.transport import TransportError

ROOT = Path(__file__).resolve().parents[2]
APPS, HOSTIF = ROOT / "firmware" / "apps", ROOT / "firmware" / "host_interface"
GLUE = ROOT / "firmware" / "rf_tree" / "m17link_apps" / "m17l_rf_glue.c"
CORE = ["m17/m17_frame.c", "fec/conv.c", "fec/golay.c", "m17/m17_air.c", "m17/m17_rx.c", "m17/m17_engine.c", "m17/m17_bert.c",
        "m17/m17_packet.c", "air/air_framer.c", "air/air_softmodem.c"]
APP = ["vd", "msgr", "quick", "qsync", "lq", "store", "log", "lt", "scope", "apps", "aplmin", "posrep", "d1", "dt1", "rcfg",
       "rpol", "rsrc", "rtel", "rdry", "rtx", "gws1"]
DEFS = ["CONFIG_M17=1", "CONFIG_M17_PACKET=1", "CONFIG_M17LINK_KISS=1", "CONFIG_M17LINK_APPS=1", "CONFIG_M17LINK_ROLE=1",
        "CONFIG_M17LINK_RX_HOLD=1", "CONFIG_M17LINK_GW_META=1", "M17L_APPS_POSREP=1", "M17L_RELIABLE=1", "M17L_DATAONLY=1", "M17L_RC21=1",
        "M17L_RC23=1", "M17L_RC23_TX=1", "M17L_D1=1", "M17L_DT1=1", "M17L_RC23_GWS1=1"]
EVENTS = "CONFIG_M17LINK_RX_EVENT=1"      # RC2.3 C5; without it the port is the firmware before C5
HOOKS = re.compile(r"^void (m17l_rf_lq_\w+)\(([^)]*)\)", re.M)


def tree() -> Path:
    return Path(os.environ.get("M17LINK_FW_TREE") or ROOT / "firmware" / "_work" / "pr")


def available() -> str:
    """"" when the harness can be built, else why not."""
    if not (tree() / "core" / "m17" / "m17_air.c").is_file():
        return f"no RadioFoundry tree at {tree()}"
    if "m17l_rf_apps_rx_packet" not in (tree() / "core" / "m17" / "m17_air.c").read_text(encoding="utf-8"):
        return "the RadioFoundry tree has no M17Link overlays"
    return "" if shutil.which("cc") or shutil.which("gcc") else "no host C compiler"


def build(out: Path, events: bool = True) -> Path:
    out, glue = Path(out), GLUE.read_text(encoding="utf-8")
    m = re.search(r"^void m17l_rf_apps_rx_packet\(.*?^}\n", glue, re.M | re.S)
    if not m:
        raise RuntimeError("m17l_rf_apps_rx_packet not found in m17l_rf_glue.c")
    (out / "m17l_rf_apps_rx_packet.inc").write_text(m.group(0), encoding="utf-8")
    hooks = {n: a for n, a in HOOKS.findall(glue)}
    (out / "m17l_rf_link_stubs.inc").write_text("".join(f"void {n}({a}) {{ }}\n" for n, a in hooks.items()), encoding="utf-8")
    exe, t = out / "fw_rx", tree()
    src = [ROOT / "tools" / "rc23" / "fw_rx_harness.c", *(t / "core" / c for c in CORE), *(APPS / f"m17l_{a}.c" for a in APP),
           HOSTIF / "m17_tnc.c", HOSTIF / "m17link_port.c", ROOT / "host" / "kiss" / "src" / "kiss.c"]
    r = subprocess.run([shutil.which("cc") or shutil.which("gcc"), "-std=gnu99", "-O1", "-w", *(f"-D{d}" for d in DEFS + [EVENTS] * events), f"-I{out}",
                        f"-I{APPS}", f"-I{HOSTIF}", f"-I{ROOT / 'host' / 'kiss' / 'include' / 'm17link'}",
                        f"-I{ROOT / 'host' / 'kiss' / 'include'}", f"-I{t / 'core'}", f"-I{t / 'hal'}", f"-I{t / 'drivers'}",
                        *map(str, src), "-lm", "-o", str(exe)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-4000:])
    return exe


def discriminator(iq: np.ndarray, fs: float, lo_offset_hz: float, rate: int = 8000, noise: float = 0.0) -> np.ndarray:
    """An FM receiver for the harness: IQ -> the handheld's 8 kHz discriminator samples (int16). ``noise`` is relative to the
    signal amplitude. Half a second of weak noise goes before and 100 ms after, as with an open receiver."""
    z = np.asarray(iq, np.complex128) * np.exp(-2j * np.pi * lo_offset_hz * np.arange(len(iq)) / fs)
    z = z / (np.abs(z).max() or 1.0)
    rng = np.random.default_rng(1)
    z = np.concatenate([np.zeros(int(fs * 0.5)), z, np.zeros(int(fs * 0.1))])
    z = z + (noise + 1e-3) * (rng.standard_normal(len(z)) + 1j * rng.standard_normal(len(z)))
    n = 257                                                 # channel filter, 7 kHz
    k = np.arange(n) - n // 2
    z = np.convolve(z, np.sinc(2 * 7000 / fs * k) * np.hamming(n) * 2 * 7000 / fs, "same")
    f = np.angle(z[1:] * np.conj(z[:-1])) * fs / (2 * np.pi)
    f = np.convolve(f, np.sinc(2 * 3600 / fs * k) * np.hamming(n) * 2 * 3600 / fs, "same")
    t = np.arange(0, len(f) - 1, fs / rate)
    return np.clip(np.interp(t, np.arange(len(f)), f) * 2.0, -32000, 32000).astype("<i2")


class FwLink:
    """The harness process. Thread safe: the DM32 backend reads and writes from its own threads."""

    def __init__(self, exe: Path):
        self.p = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.lock = threading.Lock()
        self.dir = Path(exe).parent
        self.unplugged = False

    def cmd(self, line: str) -> str:
        with self.lock:
            self.p.stdin.write(line + "\n")
            self.p.stdin.flush()
            r = self.p.stdout.readline().rstrip("\n")
        if r in ("", "E?", "failed", "no file"):
            raise RuntimeError(f"harness: {line[:60]!r} -> {r!r}")
        return r

    def handheld(self, own: str, peer: str, can: int = 0) -> None:
        """Start (or restart: RAM only) the handheld with its configured Gateway."""
        self.cmd(f"hh {encode_callsign(own):x} {encode_callsign(peer):x} {can}")

    def gateway_radio(self, own: str, can: int = 0) -> None:
        self.cmd(f"gw {encode_callsign(own):x} {can}")

    def now(self, ms: int) -> None:
        self.cmd(f"now {int(ms) & 0xFFFFFFFF}")

    def level(self, dbm: int, basis: int = 2, age_ms: int = 10) -> None:
        """SYNTHETIC: what the Gateway radio measures from now on (basis: m17link.kiss.RSSI_*)."""
        self.cmd(f"rssi {dbm} {basis} {age_ms}")

    def from_field(self, src: str, dst: str, raw: bytes, can: int = 0) -> bool:
        """A handheld sends one VD packet; the Gateway radio's firmware receiver hears it. False: it did not decode."""
        return self.cmd(f"field {encode_callsign(src):x} {encode_callsign(dst):x} {can} {bytes(raw).hex()}") == "ok"

    def snap(self) -> dict:
        return json.loads(self.cmd("snap"))

    def on_air_iq(self, iq, fs: float, lo_offset_hz: float, noise: float = 0.0) -> None:
        f = self.dir / "disc.s16"
        discriminator(iq, fs, lo_offset_hz, noise=noise).tofile(f)
        self.cmd(f"disc {f}")

    def close(self) -> None:
        self.p.stdin.close()
        self.p.wait(5)
        self.p.stdout.close()


class FwTransport:
    """The serial cable of the DM32 backend: bytes go to the firmware's own port code in the harness."""

    is_open = False

    def __init__(self, link: FwLink):
        self.link = link
        self.written: list[bytes] = []
        self._rx, self._order = b"", threading.Lock()        # the backend writes and reads from two threads

    def open(self) -> None:
        self.is_open = True

    def close(self) -> None:
        self.is_open = False

    def tamper(self, rx: bytes) -> bytes:
        """A test's faults on the cable, radio -> host."""
        return rx

    def _io(self, cmd: str) -> bytes:
        if not self.is_open or self.link.unplugged:
            raise TransportError("not open")
        return self.tamper(bytes.fromhex(self.link.cmd(cmd)[4:]))

    def write(self, data: bytes) -> None:
        self.written.append(bytes(data))
        with self._order:
            self._rx += self._io("feed " + bytes(data).hex())

    def read(self, timeout: float) -> bytes:
        with self._order:
            b, self._rx = self._rx + self._io("read"), b""
        if not b and timeout > 0:
            threading.Event().wait(min(timeout, 0.002))
        return b

    def describe(self) -> str:
        return "firmware port code (host process)"
