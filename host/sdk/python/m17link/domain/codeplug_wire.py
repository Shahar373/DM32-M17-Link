# SPDX-License-Identifier: MIT
"""Reading a radio's stored configuration over the debug link's CODEPLUG command, **read only**.

The wire contract is Session 3's (docs/fp31/s3/CPS_AUDIT.md section 5, reviewed head 94806081); this follows their
reference reader `tools/fp3/radio_config.py`. Only operations 0 (INFO), 1 (SUMS) and 2 (READ) can be built.
Nothing here opens a port: the caller gives `exchange(request) -> answer`, or a byte stream to `StreamExchange`.
"""
from __future__ import annotations

import binascii
import struct
import time
import zlib

DL_CODEPLUG = 0x1C
INFO, SUMS, READ = 0, 1, 2                  # 3..9 write, or manage a write: they cannot be built here
BLOCK, EE_BYTES, FLASH = 0x1000, 0x10000, 0x20000
SETTINGS_BLOCK = 0xE000                     # the keyed settings area; it also holds keys and secrets
# channels, zones, contacts, lists, general settings and the settings area. Not the DMR ID database above them
BLOCKS = (*range(0x0000, 0xB000, BLOCK), SETTINGS_BLOCK, *range(FLASH + 0x7B000, FLASH + 0x8F000, BLOCK))
IMAGE_BYTES = BLOCKS[-1] + BLOCK
MAGIC = b"\xA5\x5A"
MAX_ANSWER = 1100


class ReadError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail or code


def frame(cmd: int, seq: int, payload: bytes) -> bytes:
    body = bytes([cmd, seq & 0xFF]) + struct.pack("<H", len(payload)) + payload
    return MAGIC + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF))


def request(op: int, args: bytes, seq: int) -> bytes:
    if op not in (INFO, SUMS, READ):
        raise PermissionError("only INFO, SUMS and READ")
    return frame(DL_CODEPLUG, seq, bytes([op]) + args)


def answer(data: bytes, seq: int) -> bytes:
    """The payload after the status byte."""
    if len(data) < 9 or data[:2] != MAGIC or struct.unpack("<H", data[4:6])[0] != len(data) - 8:
        raise ReadError("read_frame")
    if binascii.crc_hqx(data[2:-2], 0xFFFF) != struct.unpack("<H", data[-2:])[0]:
        raise ReadError("read_frame", "frame CRC")
    if data[2] != DL_CODEPLUG | 0x80 or data[3] != seq & 0xFF:
        raise ReadError("read_frame", "an answer to something else")
    status = data[6]
    if status:
        code = {1: "read_unsupported", 3: "read_busy", 4: "read_unsupported", 7: "read_refused"}.get(status, "read_frame")
        raise ReadError(code, f"status {status}")
    return data[7:-2]


def unlz4(src: bytes, size: int = BLOCK) -> bytes:
    out, i = bytearray(), 0

    def run(n):
        nonlocal i
        if n == 15:
            while True:
                extra = src[i]
                i += 1
                n += extra
                if extra != 255:
                    break
        return n
    try:
        while True:
            token = src[i]
            i += 1
            n = run(token >> 4)
            if i + n > len(src) or len(out) + n > size:
                raise ReadError("read_block_damaged", "LZ4 stream")
            out += src[i:i + n]
            i += n
            if i == len(src):
                break
            offset = src[i] | src[i + 1] << 8
            i += 2
            n = run(token & 15) + 4
            if not 0 < offset <= len(out) or len(out) + n > size:
                raise ReadError("read_block_damaged", "LZ4 stream")
            for _ in range(n):
                out.append(out[-offset])
    except IndexError:
        raise ReadError("read_block_damaged", "LZ4 stream") from None
    if len(out) != size:
        raise ReadError("read_block_damaged", "LZ4 stream")
    return bytes(out)


class StreamExchange:
    """Frames on a byte stream that also carries KISS: bytes before `A5 5A` and frames for others are skipped.
    `stream` has `write(bytes)` and `read(n) -> bytes` (empty when nothing arrived). It is given, never opened here."""

    def __init__(self, stream, *, timeout_s: float = 2.0, clock=time.monotonic):
        self.stream, self.timeout_s, self.clock = stream, timeout_s, clock
        self.buffer = b""

    def __call__(self, req: bytes) -> bytes:
        self.stream.write(req)
        end = self.clock() + self.timeout_s
        while True:
            # every place a frame may begin is tried: a false `A5 5A` in other traffic must not hide a real one
            start, keep = self.buffer.find(MAGIC), None
            while start >= 0:
                if len(self.buffer) >= start + 6:
                    total = struct.unpack("<H", self.buffer[start + 4:start + 6])[0] + 8
                    if total <= MAX_ANSWER:
                        got = self.buffer[start:start + total]
                        if len(got) < total:
                            keep = start if keep is None else keep
                        elif binascii.crc_hqx(got[2:-2], 0xFFFF) == struct.unpack("<H", got[-2:])[0] \
                                and got[2] == req[2] | 0x80 and got[3] == req[3]:
                            self.buffer = self.buffer[start + total:]
                            return got
                else:
                    keep = start if keep is None else keep
                start = self.buffer.find(MAGIC, start + 2)
            self.buffer = self.buffer[-1:] if keep is None else self.buffer[keep:]   # a lone A5 may begin the next
            if self.clock() > end:
                raise ReadError("read_timeout")
            self.buffer += self.stream.read(256)


class Reader:
    """One attempt to read; the caller decides about another. `progress(step, done, total)`; `cancel()` -> bool."""

    def __init__(self, exchange, *, progress=None, cancel=None):
        self.exchange, self.seq, self.requests, self.wire = exchange, 0, 0, 0
        self.progress, self.cancel = progress or (lambda *a: None), cancel or (lambda: False)

    def ask(self, op: int, args: bytes = b"") -> bytes:
        if self.cancel():
            raise ReadError("read_cancelled")
        self.seq = self.seq + 1 & 0xFF
        req = request(op, args, self.seq)
        try:
            got = self.exchange(req)
        except TimeoutError as e:
            raise ReadError("read_timeout", str(e)) from e
        except OSError as e:
            raise ReadError("device_unreachable", str(e)) from e
        self.requests, self.wire = self.requests + 1, self.wire + len(req) + len(got)
        return answer(got, self.seq)

    def info(self) -> dict:
        b = self.ask(INFO)
        if len(b) < 26 or b[0] != 1:
            raise ReadError("format_unsupported", "INFO version")
        block, _sums, _data, _read, ee, fl, end, _base, stage = struct.unpack("<HBBHIIIIH", b[2:26])
        if block != BLOCK or fl != FLASH or ee != EE_BYTES:
            raise ReadError("format_unsupported", "another layout")
        return {"info_version": 1, "block_bytes": block, "eeprom_bytes": ee, "flash_offset": fl, "image_end": end,
                "staging": bool(b[1] & 1), "writable": bool(b[1] & 2), "stage_blocks": stage}

    def sums(self, blocks=BLOCKS) -> dict:
        out, left = {}, sorted(blocks)
        while left:
            n = 1
            while n < min(16, len(left)) and left[n] == left[0] + n * BLOCK:
                n += 1
            b = self.ask(SUMS, struct.pack("<IB", left[0], n))
            if len(b) != 7 + 4 * n or struct.unpack("<IB", b[:5]) != (left[0], n):
                raise ReadError("read_frame", "sums")
            out.update(zip(left[:n], struct.unpack(f"<{n}I", b[7:])))
            left = left[n:]
        return out

    def block(self, addr: int, want: int) -> bytes:
        got, total = b"", None
        while total is None or len(got) < total:
            b = self.ask(READ, struct.pack("<IH", addr, len(got)))
            if len(b) < 13:
                raise ReadError("read_frame", "short READ answer")
            at, fmt, length, crc, off = struct.unpack("<IBHIH", b[:13])
            if at != addr or off != len(got) or crc != want or total not in (None, length) or (length and len(b) <= 14):
                raise ReadError("read_changed", f"block {addr:#x}")
            total, got = length, got + b[14:]
        data = b"\xFF" * BLOCK if fmt == 2 else unlz4(got)
        if zlib.crc32(data) != want:
            raise ReadError("read_block_damaged", f"block {addr:#x}")
        return data

    def blocks(self) -> tuple[dict, dict]:
        """(blocks, sums) of one moment: the sums before and after must agree. SUMS and READ take different paths in
        the radio, so a damaged buffer shows as an error and not as data."""
        self.progress("sums", 0, len(BLOCKS))
        before = self.sums()
        out = {}
        for n, addr in enumerate(BLOCKS):
            self.progress("blocks", n, len(BLOCKS))
            out[addr] = self.block(addr, before[addr])
        self.progress("verify", len(BLOCKS), len(BLOCKS))
        if self.sums() != before:
            raise ReadError("read_changed")
        return out, before
