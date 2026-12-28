#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The computer's side of the LRD laboratory image: raw discriminator samples over the programming cable into LRD-CAPTURE-V1.

It speaks to a "port" (write, read, set_baud, now, sleep). simradio.SimRadio is one, and everything here is tested with it.
RealPort is the only code that opens a serial device. It has never been run: no radio carries the image (PHASE2_STATUS.md).

The cable's rule (firmware docs, gotchas 16.5): the host's line and the PTT line are one wire, and a radio that starts to send while
the host still sends can latch its pin until the power is cut. So: one request, then silence until the whole answer is in. After
anything unexpected the line must first be quiet for QUIET_S.

    lrdhost.py plan                                   what each rate can carry (no port)
    lrdhost.py info --port COM5                       which image answers, and is its transmitter silent (reads only)
    lrdhost.py capture DIR --port COM5 --hz 433475000 --mode quiet|window|continuous [--seconds N] [--baud R] [--afc-off]
"""
from __future__ import annotations

import argparse
import array
import datetime
import math
import struct
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "capture-v1"))
import lrdcap  # noqa: E402

SOF, HDR, REPLY = b"\xA5\x5A", 6, 0x80
VERSION, RADIO, LRD, ERROR = 0x02, 0x0A, 0x6C, 0xFF
OK, BUSY, UNAVAILABLE, REFUSED = 0, 3, 4, 7
INFO, START, READ, STOP, REGS, AFC, BAUD = range(7)
BAUDS = (115200, 230400, 250000, 375000, 750000)
APB_HZ = 84_000_000
SAMPLES, HALF_S, BURST = 256, 0.032, 8
DATA_HDR = 14
DATA_WIRE = HDR + DATA_HDR + 2 * SAMPLES + 2         # one block on the line
QUIET_S = 0.05
F_OVERRUN, F_LATE, F_RESTART, F_PARITY, F_NO_HALF, F_RETUNE = 1, 2, 4, 8, 16, 32
F_UNKNOWN = F_RESTART | F_PARITY | F_NO_HALF | F_RETUNE


class LabError(RuntimeError):
    pass


# CRC-16/CCITT-FALSE by table: 16 kB/s of it in Python
_T = [0] * 256
for _i in range(256):
    _c = _i << 8
    for _ in range(8):
        _c = (_c << 1 ^ 0x1021 if _c & 0x8000 else _c << 1) & 0xFFFF
    _T[_i] = _c


def crc16(data) -> int:
    c = 0xFFFF
    for b in data:
        c = (c << 8 & 0xFFFF) ^ _T[c >> 8 ^ b]
    return c


def frame(cmd: int, seq: int, payload: bytes = b"") -> bytes:
    body = bytes((cmd, seq)) + struct.pack("<H", len(payload)) + payload
    return SOF + body + struct.pack("<H", crc16(body))


class Parser:
    """Good frames out of a byte stream that may start anywhere and hold damage."""

    def __init__(self):
        self.buf = bytearray()
        self.bad = 0

    def feed(self, data: bytes) -> list[tuple[int, int, bytes]]:
        self.buf += data
        out = []
        while True:
            i = self.buf.find(SOF)
            if i < 0:
                del self.buf[:max(0, len(self.buf) - 1)]
                return out
            del self.buf[:i]
            if len(self.buf) < HDR:
                return out
            n = self.buf[4] | self.buf[5] << 8
            if n > 1024:
                self.bad += 1
                del self.buf[:2]
                continue
            if len(self.buf) < HDR + n + 2:
                return out
            if crc16(self.buf[2:HDR + n]) != (self.buf[HDR + n] | self.buf[HDR + n + 1] << 8):
                self.bad += 1
                del self.buf[:2]         # a frame may start inside what looked like one
                continue
            out.append((self.buf[2], self.buf[3], bytes(self.buf[HDR:HDR + n])))
            del self.buf[:HDR + n + 2]


# ------------------------------------------------------------------ what a rate can carry
def real_rate(baud: int) -> float:
    """The radio's divider is a whole number: 84 MHz / 16 / n."""
    return APB_HZ / 16 / round(APB_HZ / 16 / baud)


def blocks_per_s(baud: int, turnaround_s: float = 0.035, burst: int = BURST) -> float:
    """Blocks a second with one request per burst. turnaround: request on the wire, the radio's 5 ms poll and 2 ms of quiet, the
    USB adapter's own delay (16 ms is usual), and some for the computer."""
    return burst / (burst * DATA_WIRE * 10 / real_rate(baud) + turnaround_s)


def plan(baud: int, ring: int = 159, turnaround_s: float = 0.035) -> dict:
    # two bursts of the ring are not free to use: the one on the line stays until the next request says it arrived
    out, made = blocks_per_s(baud, turnaround_s), 1 / HALF_S
    halves = None if out >= 1.03 * made else int((ring - 2 * BURST) / (1 - out / made))
    return {"baud": baud, "real_baud": round(real_rate(baud)), "error_percent": round(100 * (real_rate(baud) / baud - 1), 2),
            "blocks_per_s": round(out, 1), "needed_per_s": made, "margin": round(out / made, 2), "continuous": halves is None,
            "window_halves": halves, "window_s": None if halves is None else round(halves * HALF_S, 1)}


# ------------------------------------------------------------------ the link
@dataclass
class Block:
    seq: int
    t_us: int
    flags: int
    rest: int
    waiting: int
    raw: bytes


def parse_block(p: bytes) -> Block:
    if len(p) != DATA_HDR + 2 * SAMPLES:
        raise LabError(f"a block of {len(p)} bytes")
    _, seq, t, flags, rest, waiting = struct.unpack_from("<BIIHBH", p)
    return Block(seq, t, flags, rest, waiting, p[DATA_HDR:])


INFO_FMT = "<BBBcHHHHIIIIIIHHHIIIBBBB"
INFO_NAMES = ("status wire bits rf_setup rate_hz samples ring_blocks waiting center_hz oldest_seq next_seq lost overruns late restarts parity no_half "
              "pa_refused rf_refused flash_refused baud_code burst layout reserved").split()
assert struct.calcsize(INFO_FMT) == 58


class Link:
    def __init__(self, port, reply_timeout_s: float = 0.4):
        self.port, self.timeout = port, reply_timeout_s
        self.seq = 0
        self.stats = {"requests": 0, "retries": 0, "bad_frames": 0, "short_writes": 0}

    def _send(self, data: bytes) -> None:
        """All of it, however little the port takes at once."""
        while data:
            n = self.port.write(data)
            if n is None or n >= len(data):
                return
            if n <= 0:
                raise LabError("the port takes no more bytes")
            self.stats["short_writes"] += 1
            data = data[n:]

    def quiet(self) -> None:
        """Until the radio has said nothing for QUIET_S."""
        end = self.port.now() + 5.0
        while self.port.read(65536, QUIET_S):
            if self.port.now() > end:
                raise LabError("the radio does not stop sending")

    def ask(self, cmd: int, payload: bytes, more) -> list[bytes]:
        """One request; its reply payloads until more(payload) says it was the last, or until silence."""
        self.seq = self.seq + 1 & 0xFF
        self.stats["requests"] += 1
        p, got = Parser(), []
        self._send(frame(cmd, self.seq, payload))
        while True:
            data = self.port.read(65536, self.timeout)
            if not data:
                self.stats["bad_frames"] += p.bad
                return got               # silence: the line is ours again
            for c, s, body in p.feed(data):
                if c == (cmd | REPLY) and s == self.seq:
                    got.append(body)
                    if not more(body):
                        self.stats["bad_frames"] += p.bad
                        return got

    def request(self, cmd: int, payload: bytes = b"", tries: int = 3) -> bytes:
        for k in range(tries):
            r = self.ask(cmd, payload, lambda b: False)
            if r:
                return r[0]
            self.stats["retries"] += 1
            self.quiet()
        raise LabError(f"no answer to command 0x{cmd:02X}")


class Lab:
    def __init__(self, port, **kw):
        self.port, self.link = port, Link(port, **kw)
        self.baud = 115200

    def _lrd(self, op: int, args: bytes = b"") -> bytes:
        return self.link.request(LRD, bytes((op,)) + args)

    def _ok(self, r: bytes, what: str) -> bytes:
        if r[0] != OK:
            raise LabError(f"{what}: " + {BUSY: "busy", UNAVAILABLE: "not available", REFUSED: "refused"}.get(r[0], f"status {r[0]}"))
        return r

    def version(self) -> dict:
        t = self._ok(self.link.request(VERSION), "version")[1:].decode("ascii", "replace")
        return dict(ln.split("=", 1) for ln in t.splitlines() if "=" in ln)

    def info(self) -> dict:
        r = self._ok(self._lrd(INFO), "info: is this the laboratory image?")
        if len(r) != 58 or r[1] != 1:
            raise LabError("another version of the capture command")
        d = dict(zip(INFO_NAMES, struct.unpack(INFO_FMT, r)))
        d["rf_setup"] = d["rf_setup"].decode("ascii", "replace")
        d["tap"], d["taking"], d["afc_forced_off"] = bool(d["bits"] & 1), bool(d["bits"] & 2), bool(d["bits"] & 4)
        return {k: v for k, v in d.items() if k not in ("status", "wire", "bits", "layout", "reserved")}

    def regs(self) -> dict:
        r = self._ok(self._lrd(REGS), "registers")
        names, out = ("fd6818", "hrc7000", "gpio_b", "dac"), {}
        for k in range(r[1]):
            space, a, v = struct.unpack_from("<BHI", r, 2 + 7 * k)
            out[f"{names[space]}:0x{a:02X}"] = v
        return out

    def tune(self, hz: int) -> None:
        """VFO, DMR mode, the frequency. The receiver's own settings; none of it is stored (the image's flash lock)."""
        for args in (bytes((4, 1)), bytes((31, 1, 0xFF, 0)), bytes((5,)) + struct.pack("<I", hz)):
            for _ in range(20):
                r = self.link.request(RADIO, args)
                if r[0] != BUSY:
                    break
                self.port.sleep(0.03)
            self._ok(r, "tuning")
        self.port.sleep(0.3)
        if self.info()["center_hz"] != hz:
            raise LabError("the radio did not take the frequency")

    def set_baud(self, baud: int) -> None:
        if baud == self.baud:
            return
        self._ok(self._lrd(BAUD, bytes((BAUDS.index(baud),))), "rate")
        self.port.sleep(0.02)
        was, self.baud = self.baud, baud
        self.port.set_baud(baud)
        try:
            self.info()
        except LabError:
            self.port.sleep(3.5)         # the radio goes back to 115200 by itself after 3 s without a good request
            self.port.set_baud(115200)
            self.link.quiet()
            self.baud = 115200
            self.info()
            raise LabError(f"{baud} baud does not work on this cable (was {was}); the link is at 115200 again") from None

    def afc(self, on: bool) -> tuple[int, int]:
        r = self._ok(self._lrd(AFC, bytes((int(on),))), "AFC")
        return struct.unpack_from("<HH", r, 1)

    def start(self, limit: int = 0) -> None:
        if not 0 <= limit <= 0xFFFF:
            raise ValueError("limit is 0 to 65535 halves")
        self._ok(self._lrd(START, struct.pack("<H", limit)), "start")

    def stop(self) -> None:
        self._ok(self._lrd(STOP), "stop")

    def read(self, first: int, count: int = BURST) -> list[Block] | None:
        """The next blocks from number first on, in order, without a hole of the transport's making; [] when the radio has none, None
        when the answer was damaged. Neither is a loss: the radio keeps a block until a later request names a higher number."""
        r = self.link.ask(LRD, struct.pack("<BIB", READ, first & 0xFFFFFFFF, count), lambda b: b[0] == OK and len(b) > 10 and b[11] != 0)
        if not r:
            self.link.stats["retries"] += 1
            self.link.quiet()
            return None
        if r[0][0] == BUSY:
            return []
        out: list[Block] = []
        for body in r:
            b = parse_block(self._ok(body, "read"))
            if out and b.rest != out[-1].rest - 1:
                break                    # a frame between was damaged: what follows comes again
            out.append(b)
        # the first frame itself may be the lost one: rest counts down from the number sent, waiting tells how many there were
        if out and out[0].rest + 1 != min(count, BURST, out[0].waiting):
            out = []
        if not out or out[-1].rest != 0:
            self.link.stats["retries"] += 1
        return out or None


# ------------------------------------------------------------------ blocks to a capture
class Assembler:
    """Blocks in, samples and the list of losses out. Nothing is put in the place of a lost sample."""

    def __init__(self):
        self.raw = bytearray()
        self.gaps: list[dict] = []
        self.next: int | None = None
        self.first = self.last = None
        self.flags = 0
        self.blocks = 0
        self.jitter: list[int] = []

    def add(self, b: Block) -> None:
        if self.next is not None:
            ahead = b.seq - self.next & 0xFFFFFFFF
            if ahead >= 0x80000000:
                raise LabError(f"block {b.seq} after {self.next - 1}: out of order")
            unknown, over = b.flags & F_UNKNOWN, b.flags & (F_OVERRUN | F_LATE)
            if unknown or ahead:
                why = "multiple" if (unknown and ahead) else "source_restart" if b.flags & (F_RESTART | F_RETUNE) else "unknown" if unknown \
                    else "overrun" if over else "transport"
                self.gaps.append({"sample_index": len(self.raw) // 2, "missing_samples": None if unknown else ahead * SAMPLES, "reason": why})
            else:
                self.jitter.append((b.t_us - self.last.t_us & 0xFFFFFFFF) - 32000)
        else:
            self.first = b
        self.raw += b.raw
        self.flags |= b.flags
        self.blocks += 1
        self.last = b
        self.next = b.seq + 1 & 0xFFFFFFFF

    def observed(self) -> dict:
        s = lrdcap.from_bytes(bytes(self.raw))
        lo, hi = min(s), max(s)
        span = (self.last.t_us - self.first.t_us & 0xFFFFFFFF) / 1e6
        seqs = self.last.seq - self.first.seq & 0xFFFFFFFF
        return {"min": lo, "max": hi, "mean": round(sum(s) / len(s), 3), "at_minus_32768": s.count(-32768), "at_plus_32767": s.count(32767),
                "blocks": self.blocks, "block_flags_seen": self.flags, "half_time_jitter_us": [min(self.jitter), max(self.jitter)] if self.jitter else None,
                "sample_rate_by_radio_clock_hz": round(seqs * SAMPLES / span, 3) if span and not self.gaps and seqs * HALF_S < 4000 else None}


# ------------------------------------------------------------------ is the transmitter off?
def tx_faults(regs: dict, info: dict) -> list[str]:
    """What of the read-only registers would speak against a silent transmitter. Empty is what the image must show."""
    # an answer without one of these shows nothing: missing is a fault, never 0
    bad = [f"{k} is missing in the answer" for k in ("gpio_b:0x00", "gpio_b:0x04", "dac:0x0C", "fd6818:0x30", "hrc7000:0x560") if k not in regs]
    if bad:
        return bad
    out, dr = regs["gpio_b:0x04"], regs["gpio_b:0x00"]
    for name, bit in (("UHF", 3), ("VHF", 23)):
        if dr >> bit & 1:
            bad.append(f"the {name} PA select is high")
        if not out >> bit & 1:
            bad.append(f"the {name} PA select is not driven")
    if regs["dac:0x0C"]:
        bad.append("the PA drive is not 0")
    if regs["fd6818:0x30"] not in (0x0000, 0x0200, 0xBFF1):
        bad.append(f"the RF chip's state is {regs['fd6818:0x30']}")
    if regs["hrc7000:0x560"]:
        bad.append("the modem's FM PTT is set")
    for k in ("pa_refused", "rf_refused"):
        if info[k]:
            bad.append(f"{k} = {info[k]}: something in the image tried to transmit and was stopped")
    return bad


# signal meters and status: they move by themselves. Every other register on the list is a setting
METERS = {"fd6818:0x0C", "fd6818:0x63", "fd6818:0x65", "fd6818:0x67", "fd6818:0x6A", "fd6818:0x6D", "hrc7000:0x508"}


def changed(before: dict, after: dict) -> list[str]:
    """The settings that were not the same before and after."""
    return sorted(k for k in before.keys() & after.keys() if k not in METERS and before[k] != after[k])


@dataclass
class Result:
    raw: bytes
    meta: dict
    link: dict = field(default_factory=dict)


def capture(lab: Lab, *, mode: str, seconds: float | None = None, baud: int = 115200, hz: int | None = None, afc_off: bool = False,
            source: str, capture_id: str, turnaround_s: float = 0.035, utc=None) -> Result:
    """mode quiet: the ring is filled with nothing on the cable, then read. window: read while it fills, as long as no sample is lost
    at this rate. continuous: as long as asked, only at a rate that carries it."""
    if mode not in ("quiet", "window", "continuous"):
        raise ValueError(mode)
    version = lab.version()
    if version.get("lab") != "lrd-rx-only":
        raise LabError("this radio does not carry the laboratory image")
    info = lab.info()
    if hz is not None:
        lab.tune(hz)
        info = lab.info()
    lab.set_baud(baud)
    p = plan(baud, info["ring_blocks"], turnaround_s)
    want = None if seconds is None else max(2, math.ceil(seconds / HALF_S - 1e-9))      # never less than was asked for
    if mode == "quiet":
        limit = min(want or info["ring_blocks"], info["ring_blocks"])
    elif mode == "window":
        most = p["window_halves"] or 0xFFFF
        limit = min(want or most, most)
    else:
        if not p["continuous"]:
            raise LabError(f"{baud} baud carries {p['blocks_per_s']} of {p['needed_per_s']} blocks a second: {p['window_s']} s at most without a loss")
        if want is None or want > 0xFFFF:
            raise ValueError("continuous needs seconds, 2097 at most")
        limit = want
    afc_regs = lab.afc(False) if afc_off else None
    regs = lab.regs()
    bad = tx_faults(regs, info)
    if bad:
        raise LabError("not started: " + "; ".join(bad))
    asm, t0 = Assembler(), lab.port.now()
    utc = utc or datetime.datetime.now(datetime.timezone.utc)
    lab.start(limit)
    try:
        if mode == "quiet":
            lab.port.sleep(limit * HALF_S + 0.1)
        nxt, stuck, damaged = 0, lab.port.now(), 0
        while asm.next is None or asm.next < limit:
            blocks = lab.read(nxt, max(1, BURST >> damaged))      # after damage a shorter answer
            if blocks is None:
                damaged += 1
                if damaged > 20:
                    raise LabError("the cable damages every answer")
                continue
            damaged = 0
            for b in blocks:
                asm.add(b)
            if blocks:
                nxt, stuck = asm.next, lab.port.now()
                left = blocks[-1].waiting - blocks[-1].rest - len(blocks) if blocks[-1].rest else blocks[-1].waiting - len(blocks)
                if left < BURST and asm.next + left < limit:
                    lab.port.sleep((BURST - max(left, 0)) * HALF_S)
                continue
            i = lab.info()
            if not i["taking"] and i["waiting"] == 0:
                break
            if lab.port.now() - stuck > 3.0:
                raise LabError("the receive copy gives no more samples")
            lab.port.sleep(HALF_S)
    finally:
        try:
            after, regs_after = lab.info(), lab.regs()
            lab.stop()
            if afc_off:
                lab.afc(True)
            lab.set_baud(115200)
        except LabError as e:
            if not asm.blocks:
                raise
            after, regs_after = {"error": str(e)}, {}
    if not asm.blocks:
        raise LabError("no samples")
    raw = bytes(asm.raw)
    # with a retune the file is of two frequencies: its gap says where, and no single one is given
    one_frequency = not asm.flags & F_RETUNE and after.get("center_hz", info["center_hz"]) == info["center_hz"]
    r73, r43 = regs.get("fd6818:0x73"), regs.get("fd6818:0x43")
    moved = changed(regs, regs_after)
    afc = "unknown" if r73 is None or "fd6818:0x73" in moved else "off" if r73 & 0x10 else "on"
    meta = lrdcap.make_meta(
        raw, capture_id=capture_id, device_type="dm32uv", measurement_source=source, device_revision=f"RF set-up {info['rf_setup']}",
        firmware_commit=(version.get("git", "").split("-")[0] or None), center_frequency_hz=(info["center_hz"] or None) if one_frequency else None,
        capture_start_utc=utc.strftime("%Y-%m-%dT%H:%M:%SZ"), discontinuities=asm.gaps, overrun_count=after.get("overruns"),
        afc_state=None if r73 is None else {"state": afc, "register": f"FD6818 0x73 = 0x{r73:04X}", "pull_range_hz": None},
        channel_filter=None if r43 is None else {"state": "unknown", "register": f"FD6818 0x43 = 0x{r43:04X}", "half_bandwidth_hz": None,
                                                 "weak_signal_half_bandwidth_hz": None},
        gain_calibration=dict(lrdcap.NOMINAL_DM32_GAIN),
        extensions={"lrd_lab": {
            "mode": mode, "limit_halves": limit, "baud": baud, "firmware": version, "observed": asm.observed(), "host_seconds": round(lab.port.now() - t0, 3),
            "afc_register_before_after": None if afc_regs is None else [f"0x{v:04X}" for v in afc_regs],
            "info_before": info, "info_after": after, "registers_before": {k: f"0x{v:X}" for k, v in regs.items()},
            "settings_changed_during_capture": moved if regs_after else None, "registers_after": {k: f"0x{v:X}" for k, v in regs_after.items()}, "tx_faults_after": tx_faults(regs_after, after) if regs_after else None,
            "link": dict(lab.link.stats)}})
    return Result(raw, meta, dict(lab.link.stats))


def first_look(lab: Lab, out=print) -> int:
    """Is this the laboratory image, and is its transmitter silent? 0 = yes. Reads only."""
    v = lab.version()
    if v.get("lab") != "lrd-rx-only":
        out(f"NOT the laboratory image: {v}")
        return 1
    info, regs = lab.info(), lab.regs()
    bad = tx_faults(regs, info)
    for d in (v, info, {k: f"0x{x:04X}" for k, x in regs.items()}):
        for k, x in d.items():
            out(f"  {k} = {x}")
    out("FIRST BOOT PASS: laboratory image, transmitter off" if not bad else "FIRST BOOT FAIL, switch the radio off: " + "; ".join(bad))
    return 1 if bad else 0


# ------------------------------------------------------------------ a real cable
class RealPort:
    """A serial port, for the day the owner approves a radio with the image. Taken the way FP3.1 asks of every program that is not the
    gateway: m17link.lease.hold_port (a port that a gateway, Studio or the updater holds is refused, never stolen), DTR and RTS inactive
    before it opens."""

    def __init__(self, name: str, sdk: str, approved: bool):
        if not approved:
            raise LabError("this opens a real serial port: it needs the owner's approval (--owner-approved-hardware)")
        sys.path.insert(0, sdk)
        import serial
        from m17link.lease import hold_port
        self._hold = hold_port(name, "diagnostics", "lrd-lab")
        self._hold.__enter__()
        try:
            s = serial.Serial(None, 115200, timeout=0, write_timeout=2.0, rtscts=False, dsrdtr=False, **({} if sys.platform == "win32" else {"exclusive": True}))
            s.dtr = s.rts = False
            s.port = name
            s.open()
        except BaseException:
            self._hold.__exit__(None, None, None)
            raise
        self._s = s

    def write(self, data):
        n = self._s.write(data)
        self._s.flush()
        return n

    def read(self, most, timeout):
        self._s.timeout = timeout
        b = self._s.read(1)
        return b + self._s.read(min(most - 1, self._s.in_waiting)) if b else b

    def set_baud(self, baud):
        self._s.baudrate = baud

    def now(self):
        return time.monotonic()

    def sleep(self, s):
        time.sleep(s)

    def close(self):
        self._s.close()
        self._hold.__exit__(None, None, None)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    c, i = sub.add_parser("capture"), sub.add_parser("info")
    c.add_argument("folder")
    for q in (c, i):
        q.add_argument("--port", required=True)
        q.add_argument("--sdk", default=str(HERE.parents[min(3, len(HERE.parents) - 1)] / "host" / "sdk" / "python"))
        q.add_argument("--owner-approved-hardware", action="store_true")
    c.add_argument("--hz", type=int)
    c.add_argument("--mode", choices=("quiet", "window", "continuous"), default="quiet")
    c.add_argument("--seconds", type=float)
    c.add_argument("--baud", type=int, choices=BAUDS, default=115200)
    c.add_argument("--afc-off", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        for b in BAUDS:
            print(plan(b))
        return 0
    try:
        port = RealPort(a.port, a.sdk, a.owner_approved_hardware)
    except (LabError, ImportError, OSError, RuntimeError) as e:
        print(f"not opened: {e}", file=sys.stderr)
        return 2
    try:
        if a.cmd == "info":
            return first_look(Lab(port))
        r = capture(Lab(port), mode=a.mode, seconds=a.seconds, baud=a.baud, hz=a.hz, afc_off=a.afc_off, source="hardware",
                    capture_id=Path(a.folder).name)
        print(lrdcap.write(a.folder, r.raw, r.meta))
    except (LabError, ValueError) as e:
        print(f"failed: {e}", file=sys.stderr)
        return 1
    finally:
        port.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
