# SPDX-License-Identifier: MIT
"""Voice messages on the host: Codec2, the VMSG container, WAV and synthetic test audio (docs/phase10/VOICE_MESSAGES.md).

Shared by the M17Link Gateway and Studio. 

A voice message is recorded or imported on the gateway, encoded with Codec2 (3200 or 1600 bit/s, the reference
libcodec2, LGPL, loaded at run time), wrapped in a small VMSG container and sent as an APL file transfer. The far end
checks the container's CRC-32 and decodes it. Nothing here changes the radio's own voice path.

VMSG container, version 1 (all integers big-endian, 24-byte header, then the Codec2 frames back to back):

    0  magic   b"VMSG"
    4  version u8 (1)
    5  codec   u8 (libcodec2 mode: 0 = 3200, 2 = 1600)
    6  flags   u8 (bit 0: synthetic test audio)
    7  frame_bytes u8
    8  duration_ms u32
   12  frames u32
   16  payload_len u32
   20  crc32 u32 over bytes 0..19 and the payload

Test audio is synthetic (a small formant synthesizer below), never a recording of a person.
"""
from __future__ import annotations

import ctypes as C
import ctypes.util
import io
import math
import os
import struct
import wave
import zlib

import numpy as np

MAGIC = b"VMSG"
VERSION = 1
HDR = struct.Struct(">4sBBBBIIII")
HDR_LEN = HDR.size  # 24
MODES = {3200: 0, 1600: 2}
MODE_NAMES = {v: k for k, v in MODES.items()}
DURATIONS = (3, 5, 10, 15, 30, 60)
MAX_SECONDS = 60
RATE = 8000
F_SYNTHETIC = 0x01


class VoiceError(ValueError):
    pass


# ---- libcodec2 ------------------------------------------------------------------------------------------------------
def _candidates() -> list[str]:
    here = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    out = []
    if os.environ.get("M17LINK_LIBCODEC2"):
        out.append(os.environ["M17LINK_LIBCODEC2"])
    out.append(os.path.join(here, "build", "codec2", "install", "lib", "libcodec2.so"))
    found = ctypes.util.find_library("codec2")
    if found:
        out.append(found)
    out += ["libcodec2.so.1.2", "libcodec2.so.1.0", "libcodec2.so"]
    return out


class Codec2:
    """ctypes binding to the reference libcodec2. One encoder/decoder state per call (thread safe)."""

    def __init__(self, path: str | None = None):
        self.lib = None
        self.path = None
        self.problem = ""
        for p in ([path] if path else _candidates()):
            try:
                self.lib = C.CDLL(p)
                self.path = p
                break
            except OSError:
                continue
        if self.lib is None:
            self.problem = "libcodec2 not found (set M17LINK_LIBCODEC2, or install libcodec2)"
            return
        L = self.lib
        L.codec2_create.restype = C.c_void_p
        L.codec2_create.argtypes = [C.c_int]
        L.codec2_destroy.argtypes = [C.c_void_p]
        L.codec2_encode.argtypes = [C.c_void_p, C.c_char_p, C.POINTER(C.c_short)]
        L.codec2_decode.argtypes = [C.c_void_p, C.POINTER(C.c_short), C.c_char_p]
        L.codec2_samples_per_frame.argtypes = [C.c_void_p]
        L.codec2_bits_per_frame.argtypes = [C.c_void_p]

    @property
    def available(self) -> bool:
        return self.lib is not None

    def geometry(self, bitrate: int) -> tuple[int, int]:
        """(samples per frame, bytes per frame) as the library reports them."""
        h = self._create(bitrate)
        try:
            return self.lib.codec2_samples_per_frame(h), (self.lib.codec2_bits_per_frame(h) + 7) // 8
        finally:
            self.lib.codec2_destroy(h)

    def _create(self, bitrate: int):
        if not self.available:
            raise VoiceError(self.problem)
        if bitrate not in MODES:
            raise VoiceError("Codec2 3200 or 1600 only")
        h = self.lib.codec2_create(MODES[bitrate])
        if not h:
            raise VoiceError("codec2_create failed")
        return h

    def encode(self, pcm: np.ndarray, bitrate: int) -> bytes:
        h = self._create(bitrate)
        try:
            n, nb = self.lib.codec2_samples_per_frame(h), (self.lib.codec2_bits_per_frame(h) + 7) // 8
            pcm = np.ascontiguousarray(pcm, dtype="<i2")
            pad = (-len(pcm)) % n
            if pad:
                pcm = np.concatenate([pcm, np.zeros(pad, dtype="<i2")])
            out = bytearray()
            buf = C.create_string_buffer(nb)
            for i in range(0, len(pcm), n):
                self.lib.codec2_encode(h, buf, pcm[i:i + n].ctypes.data_as(C.POINTER(C.c_short)))
                out += buf.raw
            return bytes(out)
        finally:
            self.lib.codec2_destroy(h)

    def decode(self, frames: bytes, bitrate: int) -> np.ndarray:
        h = self._create(bitrate)
        try:
            n, nb = self.lib.codec2_samples_per_frame(h), (self.lib.codec2_bits_per_frame(h) + 7) // 8
            if len(frames) % nb:
                raise VoiceError("payload is not a whole number of Codec2 frames")
            k = len(frames) // nb
            out = np.zeros(k * n, dtype="<i2")
            for j in range(k):
                self.lib.codec2_decode(h, out[j * n:].ctypes.data_as(C.POINTER(C.c_short)), frames[j * nb:(j + 1) * nb])
            return out
        finally:
            self.lib.codec2_destroy(h)


# ---- container ------------------------------------------------------------------------------------------------------
def pack(frames: bytes, bitrate: int, frame_bytes: int, samples_per_frame: int, synthetic: bool = False) -> bytes:
    nfr = len(frames) // frame_bytes
    dur = nfr * samples_per_frame * 1000 // RATE
    head = HDR.pack(MAGIC, VERSION, MODES[bitrate], F_SYNTHETIC if synthetic else 0, frame_bytes, dur, nfr,
                    len(frames), 0)[:20]
    crc = zlib.crc32(frames, zlib.crc32(head)) & 0xFFFFFFFF
    return head + struct.pack(">I", crc) + frames


def unpack(blob: bytes) -> dict:
    """Parse and check a VMSG container. Raises VoiceError on anything wrong; never decodes a bad payload."""
    if len(blob) < HDR_LEN:
        raise VoiceError("too short for a voice message")
    magic, ver, codec, flags, fb, dur, nfr, plen, crc = HDR.unpack(blob[:HDR_LEN])
    if magic != MAGIC:
        raise VoiceError("not a voice message (bad magic)")
    if ver != VERSION:
        raise VoiceError(f"voice message version {ver} is not supported")
    if codec not in MODE_NAMES:
        raise VoiceError(f"unknown codec mode {codec}")
    payload = blob[HDR_LEN:]
    if len(payload) != plen:
        raise VoiceError(f"payload length {len(payload)}, header says {plen}")
    if fb == 0 or plen != nfr * fb:
        raise VoiceError("frame count and payload length disagree")
    if (zlib.crc32(payload, zlib.crc32(blob[:20])) & 0xFFFFFFFF) != crc:
        raise VoiceError("CRC-32 mismatch: the voice message is corrupted")
    if dur > (MAX_SECONDS + 1) * 1000:
        raise VoiceError("longer than 60 s")
    return {"version": ver, "bitrate": MODE_NAMES[codec], "codec_mode": codec, "synthetic": bool(flags & F_SYNTHETIC),
            "frame_bytes": fb, "duration_ms": dur, "frames": nfr, "payload_len": plen, "crc32": f"{crc:08x}",
            "payload": payload}


# ---- audio ----------------------------------------------------------------------------------------------------------
def read_wav(data: bytes, max_seconds: int = MAX_SECONDS) -> np.ndarray:
    """Any PCM WAV (8/16/24/32-bit, mono or stereo, 8-48 kHz) -> 8 kHz mono int16. Refuses what it cannot vouch for."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            ch, sw, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            if ch not in (1, 2):
                raise VoiceError(f"{ch} channels: mono or stereo only")
            if sw not in (1, 2, 3, 4):
                raise VoiceError("unsupported sample width")
            if not 8000 <= rate <= 48000:
                raise VoiceError(f"sample rate {rate} Hz: 8000-48000 only")
            if n / rate > max_seconds + 0.5:
                raise VoiceError(f"{n / rate:.1f} s: {max_seconds} s at most")
            raw = w.readframes(n)
    except (wave.Error, EOFError) as e:
        raise VoiceError(f"not a PCM WAV file: {e}") from None
    if sw == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128) / 128
    elif sw == 2:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        v = (b[:, 0].astype(np.int32) | b[:, 1].astype(np.int32) << 8 | b[:, 2].astype(np.int32) << 16)
        v = np.where(v & 0x800000, v - 0x1000000, v)
        x = v.astype(np.float64) / 8388608
    else:
        x = np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648
    if ch == 2:
        x = x.reshape(-1, 2).mean(axis=1)
    if len(x) < rate * 0.2:
        raise VoiceError("shorter than 0.2 s")
    if rate != RATE:
        # band-limit, then resample by linear interpolation (adequate for a 4 kHz speech codec)
        k = max(1, int(rate / RATE * 2))
        x = np.convolve(x, np.ones(k) / k, mode="same")
        t = np.arange(0, len(x) * RATE / rate) * rate / RATE
        x = np.interp(t, np.arange(len(x)), x)
    return np.clip(np.round(x * 32767), -32768, 32767).astype("<i2")


def write_wav(pcm: np.ndarray, rate: int = RATE) -> bytes:
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.ascontiguousarray(pcm, dtype="<i2").tobytes())
    return bio.getvalue()


def synthetic_speech(seconds: float, seed: int = 1) -> np.ndarray:
    """SYNTHETIC speech-like test audio: a glottal pulse train through vowel formants, with syllable rhythm, pitch
    movement and pauses. Not a recording, not intelligible; it exercises the codec the way voiced speech does."""
    rng = np.random.default_rng(seed)
    n = int(seconds * RATE)
    vowels = [(730, 1090, 2440), (270, 2290, 3010), (530, 1840, 2480), (570, 840, 2410), (300, 870, 2240)]
    out = np.zeros(n)
    pos = 0
    while pos < n:
        syl = int(RATE * rng.uniform(0.14, 0.32))
        f0a, f0b = rng.uniform(95, 150), rng.uniform(95, 150)
        f1, f2, f3 = vowels[rng.integers(len(vowels))]
        m = min(syl, n - pos)
        t = np.arange(m) / RATE
        f0 = np.linspace(f0a, f0b, m)
        phase = np.cumsum(f0 / RATE)
        src = (np.diff(np.floor(phase), prepend=0) > 0).astype(float)   # one pulse per pitch period
        y = src
        for f, bw in ((f1, 80), (f2, 100), (f3, 120)):
            r = math.exp(-math.pi * bw / RATE)
            a1, a2 = -2 * r * math.cos(2 * math.pi * f / RATE), r * r
            z = np.zeros(m)
            for i in range(m):          # two-pole resonator
                z[i] = y[i] - a1 * (z[i - 1] if i else 0) - a2 * (z[i - 2] if i > 1 else 0)
            y = z
        env = np.sin(np.pi * np.minimum(1, t / (m / RATE))) ** 0.6
        out[pos:pos + m] = y * env
        pos += m
        if rng.random() < 0.25:
            pos += int(RATE * rng.uniform(0.08, 0.25))                   # a pause
    out = out / (np.max(np.abs(out)) or 1) * 0.6
    return np.round(out * 32767).astype("<i2")




# ---- air time -------------------------------------------------------------------------------------------------
def estimate(codec: Codec2, bitrate: int, seconds: float) -> dict:
    """Sizes and an air-time estimate over the APL packet bearer (no radio needed)."""
    from .bearer import packet_air_time
    spf, bpf = codec.geometry(bitrate)
    frames = math.ceil(seconds * RATE / spf)
    size = HDR_LEN + frames * bpf
    return dict(airtime(size, packet_air_time), bitrate=bitrate, seconds=seconds, frames=frames,
                container_bytes=size, pcm_bytes=int(seconds * RATE * 2), ratio=round(seconds * RATE * 2 / size, 1))


def airtime(size: int, packet_air_time) -> dict:
    from .apl import DATA_HDR, FIRST_HDR
    from .kiss import BASIC_MAX
    frag = BASIC_MAX - DATA_HDR
    first = frag - (FIRST_HDR - DATA_HDR) - 18
    sizes = [min(first, size)]
    rest = size - sizes[0]
    while rest > 0:
        sizes.append(min(frag, rest))
        rest -= sizes[-1]
    n = len(sizes)
    air = sum(packet_air_time(s + DATA_HDR) for s in sizes)
    return {"fragments": n, "air_s": round(air, 2),
            "note": "estimate: packet air time of each fragment, without acknowledgements, retries or gaps"}
