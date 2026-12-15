# SPDX-License-Identifier: MIT
"""WAV reading and writing without third-party audio libraries.

Reads RIFF/WAVE PCM 8/16/24/32-bit, IEEE float 32/64-bit and WAVE_FORMAT_EXTENSIBLE with those sub-formats. Anything
else (ADPCM, mu-law, A-law, MP3-in-WAV, RIFX, RF64) is refused with a clear message. Writes 16-bit PCM.
Paths may contain spaces and non-Latin (for example Hebrew) characters: only pathlib and binary I/O are used.
"""
from __future__ import annotations

import io
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MAX_BYTES = 512 * 1024 * 1024
MAX_SECONDS = 15 * 60

_PCM = 1
_FLOAT = 3
_EXT = 0xFFFE
_NAMES = {2: "Microsoft ADPCM", 6: "A-law", 7: "mu-law", 0x11: "IMA ADPCM", 0x55: "MP3", 0x50: "MPEG"}
_GUID_TAIL = b"\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"


class WavError(ValueError):
    """A file that is not a WAV the lab can read; the message is meant for the user."""


@dataclass
class Audio:
    samples: np.ndarray            # float64 mono, nominal range [-1, 1]
    rate: int
    channels: int = 1              # channels in the source file (mixed down to mono)
    source_format: str = "PCM 16-bit"
    warnings: list[str] = field(default_factory=list)
    name: str = ""

    @property
    def duration(self) -> float:
        return len(self.samples) / float(self.rate) if self.rate else 0.0


def read_wav(src: str | Path | bytes, name: str | None = None) -> Audio:
    if isinstance(src, (bytes, bytearray)):
        data = bytes(src)
        nm = name or "upload.wav"
    else:
        p = Path(src)
        if not p.exists():
            raise WavError(f"File not found: {p}")
        if p.is_dir():
            raise WavError(f"This is a folder, not a WAV file: {p}")
        size = p.stat().st_size
        if size > MAX_BYTES:
            raise WavError(f"File is too large ({size // (1024 * 1024)} MB, limit {MAX_BYTES // (1024 * 1024)} MB)")
        data = p.read_bytes()
        nm = name or p.name
    return _parse(data, nm)


def _parse(data: bytes, name: str) -> Audio:
    if len(data) == 0:
        raise WavError("The file is empty (0 bytes)")
    if len(data) < 12:
        raise WavError("The file is too short to be a WAV file")
    tag = data[:4]
    if tag == b"RIFX":
        raise WavError("Big-endian WAV (RIFX) is not supported; save as standard little-endian WAV")
    if tag == b"RF64":
        raise WavError("RF64 WAV is not supported; save as standard WAV")
    if tag != b"RIFF" or data[8:12] != b"WAVE":
        raise WavError("Not a WAV file (no RIFF/WAVE header). Supported: PCM or float WAV")
    warnings: list[str] = []
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        (clen,) = struct.unpack("<I", data[pos + 4:pos + 8])
        body = data[pos + 8:pos + 8 + clen]
        if cid == b"fmt ":
            fmt = body
        elif cid == b"data":
            if len(body) < clen:
                warnings.append(f"Data chunk is truncated: {len(body)} of {clen} bytes present; using what is there")
            raw = body
            if fmt is not None:
                break
        pos += 8 + clen + (clen & 1)
    if fmt is None or len(fmt) < 16:
        raise WavError("WAV file has no valid 'fmt ' chunk")
    if raw is None:
        raise WavError("WAV file has no 'data' chunk")
    tagv, ch, rate, _brate, align, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tagv == _EXT:
        if len(fmt) < 40:
            raise WavError("WAVE_FORMAT_EXTENSIBLE header is incomplete")
        sub = fmt[24:40]
        if sub[2:] != _GUID_TAIL:
            raise WavError("Unsupported WAVE_FORMAT_EXTENSIBLE sub-format")
        (tagv,) = struct.unpack("<H", sub[:2])
    if tagv not in (_PCM, _FLOAT):
        raise WavError(f"Unsupported WAV encoding: {_NAMES.get(tagv, f'format tag {tagv:#x}')}. "
                       "Convert to PCM 16-bit WAV first")
    if ch < 1:
        raise WavError("WAV header says 0 channels")
    if ch > 8:
        raise WavError(f"{ch} channels are not supported (at most 8)")
    if rate < 4000 or rate > 192000:
        raise WavError(f"Sample rate {rate} Hz is not supported (4,000 .. 192,000 Hz)")
    if tagv == _PCM and bits not in (8, 16, 24, 32):
        raise WavError(f"PCM {bits}-bit is not supported (8, 16, 24 or 32-bit)")
    if tagv == _FLOAT and bits not in (32, 64):
        raise WavError(f"Float {bits}-bit is not supported (32 or 64-bit)")
    width = bits // 8
    if align != width * ch:
        warnings.append(f"Block align {align} does not match {ch} x {width} bytes; using {width * ch}")
    frame = width * ch
    nframes = len(raw) // frame
    if len(raw) % frame:
        warnings.append("Data ends with a partial sample frame; it was ignored")
    if nframes / rate > MAX_SECONDS:
        raise WavError(f"Recording is too long ({nframes / rate / 60:.1f} min, limit {MAX_SECONDS // 60} min)")
    raw = raw[:nframes * frame]
    if tagv == _FLOAT:
        x = np.frombuffer(raw, dtype="<f4" if bits == 32 else "<f8").astype(np.float64)
        if not np.all(np.isfinite(x)):
            warnings.append("Float WAV contained NaN or infinite values; they were set to 0")
            x = np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
        if x.size and np.max(np.abs(x)) > 1.0:
            warnings.append("Float WAV exceeds full scale (|x| > 1.0); it will clip when converted to 16-bit")
        fmt_name = f"IEEE float {bits}-bit"
    elif bits == 8:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
        fmt_name = "PCM 8-bit unsigned"
    elif bits == 16:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
        fmt_name = "PCM 16-bit"
    elif bits == 24:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v & 0x800000, v - 0x1000000, v)
        x = v.astype(np.float64) / 8388608.0
        fmt_name = "PCM 24-bit"
    else:
        x = np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0
        fmt_name = "PCM 32-bit"
    x = x.reshape(-1, ch)
    if ch > 1:
        warnings.append(f"{ch} channels mixed down to mono (average)")
    mono = x.mean(axis=1) if ch > 1 else x[:, 0].copy()
    return Audio(samples=mono, rate=int(rate), channels=int(ch), source_format=fmt_name, warnings=warnings,
                 name=name)


def to_int16(x: np.ndarray) -> np.ndarray:
    return np.clip(np.round(np.asarray(x, dtype=np.float64) * 32768.0), -32768, 32767).astype(np.int16)


def wav_bytes(x: np.ndarray, rate: int) -> bytes:
    pcm = to_int16(x).tobytes()
    hdr = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
    hdr += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    hdr += b"data" + struct.pack("<I", len(pcm))
    return hdr + pcm


def write_wav(path: str | Path, x: np.ndarray, rate: int) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".part")
    try:
        with open(tmp, "wb") as f:
            f.write(wav_bytes(x, rate))
        tmp.replace(p)
    finally:
        if tmp.exists():
            tmp.unlink()
    return p


def read_bytes_io(b: bytes) -> io.BytesIO:  # small helper for tests
    return io.BytesIO(b)
