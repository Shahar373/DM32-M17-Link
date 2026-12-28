# SPDX-License-Identifier: MIT
"""A radio with the laboratory image, for tests: the firmware's own capture code (firmware-lab/src/lab, compiled for this computer) behind
a serial cable with a clock, a rate, delays and faults. SIMULATION: it says what the code does, not what a cable or a receiver does."""
from __future__ import annotations

import ctypes
import subprocess
import tempfile
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent / "firmware-lab"
HEADERS = """config.h board.h debuglink/debuglink.h debuglink/debuglink_proto.h debuglink/dl_frame.h debuglink/dlog.h dm32.h hal_time.h
hostlink/hostlink.h hostlink/hostlink_view.h modem/hrc7000/hrc7000.h pins.h platform.h radio/radio.h""".split()


def build(folder) -> Path:
    folder = Path(folder)
    inc = folder / "inc"
    for h in HEADERS:
        f = inc / h
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('#include "host_stub.h"\n')
    (inc / "lab").symlink_to(LAB / "src" / "lab")
    so = folder / "liblrdlab.so"
    subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wshadow", "-shared", "-fPIC", "-Wl,-Bsymbolic", f"-I{inc}",
                    f"-I{LAB / 'tests'}", "-DCONFIG_M17LINK_LRD_LAB=1", "-DCONFIG_M17LINK_RX_ONLY=1", "-DCONFIG_M17LINK_NO_TX_PATH=1", "-o", str(so),
                    *(str(f) for f in sorted((LAB / "src" / "lab").glob("*.c")) if f.name != "lrdmark.c"), str(LAB / "tests" / "host_stub.c")], check=True)
    return so


class BothAtOnce(AssertionError):
    """The host sent while the radio was sending: on the real cable this can latch the pin."""


class SimRadio:
    """The port lrdhost talks to, and the radio behind it. Time is simulated, in seconds. source(k): the k-th half, 256 values.

    faults: skip (halves whose interrupt never runs), late {k: us}, restart_at (the copy is set up again before half k),
    no_half (an interrupt naming neither half, before k), retune (a turn of the knob before half k), stuck_from (no half from k on: DMR left), damage(frame number, bytes) -> bytes, garbled_rates (the cable fails there)"""

    def __init__(self, source, *, lib: Path | None = None, adapter_s=0.016, poll_s=0.005, read_chunk=65536, write_chunk=65536, jitter_us=lambda k: 0,
                 skip=(), restart_at=(), no_half=(), retune=(), stuck_from=None, damage=None, garbled_rates=(), first_seq=0, reset_at_s=None):
        self._tmp = None
        if lib is None:
            self._tmp = tempfile.TemporaryDirectory()
            lib = build(self._tmp.name)
        # a copy of its own per radio: the firmware's state is in static variables
        self._own = tempfile.TemporaryDirectory()
        mine = Path(self._own.name) / "radio.so"
        mine.write_bytes(Path(lib).read_bytes())
        self.c = ctypes.CDLL(str(mine))
        self.g = lambda n, t=ctypes.c_uint32: t.in_dll(self.c, n)
        self.source, self.adapter, self.poll, self.read_chunk, self.write_chunk = source, adapter_s, poll_s, read_chunk, write_chunk
        self.jitter, self.skip, self.restart_at, self.no_half, self.damage = jitter_us, set(skip), set(restart_at), set(no_half), damage
        self.retune, self.stuck_from = set(retune), stuck_from
        self.garbled, self.first_seq, self.reset_at = set(garbled_rates), first_seq, reset_at_s
        self.t = 0.0
        self.host_baud = 115200
        self.line: list[tuple[float, bytes]] = []       # what the radio sends: when the last byte of each piece is there
        self.radio_busy_until = 0.0
        self.half = 0
        self.tap_t0 = None
        self.taken_max = 0
        self.frames = 0
        self.requests = []
        for reg, v in {0x30: 0xBFF1, 0x43: 0x4048, 0x73: 0x6681, 0x47: 0x0140}.items():
            self.fd(reg, v)
        self.c.stub_reg.restype = ctypes.POINTER(ctypes.c_uint32)
        self.reg(0x14100004)[0] = 1 << 3 | 1 << 23      # the two PA selects are outputs, low

    def fd(self, reg, v=None):
        a = (ctypes.c_uint16 * 128).in_dll(self.c, "sim_fd")
        if v is not None:
            a[reg] = v
        return a[reg]

    def reg(self, addr):
        return self.c.stub_reg(ctypes.c_uint32(addr))

    # ---- the radio's time
    def _run(self, until: float) -> None:
        while True:
            tapped = self.g("sim_tap", ctypes.c_int).value
            if not tapped:
                self.tap_t0 = None
                break
            if self.tap_t0 is None:
                self.tap_t0, self.k = self.t, 0
                if self.first_seq:
                    self.c.sim_seq(ctypes.c_uint32(self.first_seq))
            at = self.tap_t0 + (self.k + 1) * 0.032
            if at > until:
                break
            k, self.k = self.k, self.k + 1
            self._tick(at)
            if k in self.skip or (self.stuck_from is not None and k >= self.stuck_from):
                continue
            if k in self.retune:
                self.c.sim_retune()
            if k in self.no_half:
                self.c.sim_no_half()
            s = (ctypes.c_int16 * 256)(*self.source(k))
            self.c.sim_half(s, ctypes.c_uint32(int(at * 1e6) + self.jitter(k) & 0xFFFFFFFF), k & 1, int(k in self.restart_at))
        self._tick(until)

    def _tick(self, t: float) -> None:
        self.t = max(self.t, t)
        self.g("sim_ms").value = int(self.t * 1000)
        if self.t >= self.radio_busy_until:
            self.c.lrdlab_service()

    # ---- the port
    def write(self, data: bytes) -> int:
        if self.t < self.radio_busy_until:
            raise BothAtOnce(f"host sends at {self.t:.4f}, radio busy to {self.radio_busy_until:.4f}")
        data = bytes(data[:self.write_chunk])
        self._run(self.t + len(data) * 10 / self.host_baud)
        self._in = getattr(self, "_in", b"") + data
        radio = self.g("sim_baud").value
        if radio != self.host_baud or self.host_baud in self.garbled:
            self._in = b""                             # noise to the radio
            return len(data)
        while len(self._in) >= 8:
            n = self._in[4] | self._in[5] << 8
            if len(self._in) < 8 + n:
                break
            f, self._in = self._in[:8 + n], self._in[8 + n:]
            self._serve(f)
        return len(data)

    def _serve(self, f: bytes) -> None:
        import lrdhost
        assert f[:2] == lrdhost.SOF and lrdhost.crc16(f[2:-2]) == (f[-2] | f[-1] << 8), "the host sent a bad frame"
        self._run(self.t + self.poll + 0.002)          # the task's poll, then the wait for a quiet line
        self.requests.append((self.t, f[2], bytes(f[6:-2])))
        self.g("sim_txn").value = 0
        self.g("sim_ms").value = int(self.t * 1000)
        self.c.sim_request(f[2], f[3], bytes(f[6:-2]), len(f) - 8)
        out = bytes((ctypes.c_uint8 * 65536).in_dll(self.c, "sim_tx")[:self.g("sim_txn").value])
        at, rate = self.t, self.g("sim_baud").value
        while out:
            n = 8 + (out[4] | out[5] << 8)
            piece, out = out[:n], out[n:]
            at += len(piece) * 10 / rate
            if self.damage:
                piece = self.damage(self.frames, piece)
            self.frames += 1
            if piece:
                self.line.append((at, piece))
        self.radio_busy_until = at

    def read(self, most: int, timeout: float) -> bytes:
        """What is there within timeout, by the adapter's clock: pieces arrive adapter_s after their last byte."""
        end = self.t + timeout
        if not self.line or self.line[0][0] + self.adapter > end:
            self._run(end)
            return b""
        at, piece = self.line.pop(0)
        self._run(max(self.t, at + self.adapter))
        n = min(most, self.read_chunk)
        if len(piece) > n:
            self.line.insert(0, (at, piece[n:]))
        return piece[:n]

    def set_baud(self, baud):
        self.host_baud = baud

    def now(self):
        return self.t

    def sleep(self, s):
        self._run(self.t + s)

    def locks(self):
        a = (ctypes.c_uint32 * 3)()
        self.c.sim_locks(a)
        return list(a)
