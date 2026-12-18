# SPDX-License-Identifier: MIT
"""The two voice directions as pure, testable pipelines. No radio, no Telegram, no network.

  Telegram -> radio   OGG/Opus bytes -> `to_radio()` -> VoicePlan (16-byte M17 payloads + report)
  radio -> Telegram   (frame number, payload) pairs or an SDR `VoiceStream` -> `to_telegram()` -> OGG/Opus bytes

The gateway (Session 2) owns Telegram, the queue and the radio backend; it calls these two functions. Delivery
semantics stay the gateway's: "submitted to the radio backend" is not "played on a handheld".
"""
from __future__ import annotations

import dataclasses
import time

import numpy as np

from . import audio, playout, streamcodec

DEFAULT_MAX_SECONDS = 30.0


class VoiceRejected(ValueError):
    """A message that must not be sent (too long, empty, undecodable). `.reason` is a short machine word."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


@dataclasses.dataclass
class VoicePlan:
    mode: int
    payloads: list[bytes]
    seconds: float                       # air time of the voice part (40 ms per payload)
    source_seconds: float
    truncated: bool
    levels_in: dict
    levels_out: dict
    gain_db: float
    clipped_input: int
    convert_ms: float
    encode_ms: float

    @property
    def frames(self) -> int:
        return len(self.payloads)

    @property
    def air_seconds(self) -> float:
        """Preamble + LSF + payload frames + EOT (40 ms each)."""
        return 0.040 * (self.frames + 3)

    def report(self) -> dict:
        d = dataclasses.asdict(self)
        d.pop("payloads")
        d.update(frames=self.frames, air_seconds=round(self.air_seconds, 3))
        return d


def to_radio(ogg_or_wav: bytes, mode: int = 3200, max_seconds: float = DEFAULT_MAX_SECONDS, normalize: bool = True,
             trim: bool = True, truncate: bool = False) -> VoicePlan:
    """Telegram voice note -> M17 voice payloads. Over `max_seconds` is rejected unless `truncate` (then cut)."""
    t0 = time.perf_counter()
    try:
        pcm = audio.decode_to_pcm(ogg_or_wav, max_seconds=max_seconds + 0.5)
    except audio.AudioError as e:
        raise VoiceRejected("undecodable", str(e)) from e
    t1 = time.perf_counter()
    if len(pcm) == 0:
        raise VoiceRejected("empty")
    src_s = len(pcm) / audio.RATE
    truncated = False
    if src_s > max_seconds:
        if not truncate:
            raise VoiceRejected("too_long", f">{max_seconds:g} s")
        pcm, truncated = pcm[: int(max_seconds * audio.RATE)], True
    lin = audio.analyze(pcm)
    if trim:
        pcm = audio.trim_silence(pcm)
    if lin["silence_fraction"] >= 0.999:
        raise VoiceRejected("silent")
    gain = 0.0
    if normalize:
        pcm, info = audio.normalize(pcm)
        gain = info["gain_db"]
    t2 = time.perf_counter()
    payloads = streamcodec.encode_clip(pcm, mode)
    t3 = time.perf_counter()
    return VoicePlan(mode, payloads, 0.040 * len(payloads), round(src_s, 3), truncated, lin, audio.analyze(pcm), gain,
                     lin["clipped"], round((t1 - t0 + t2 - t1) * 1000, 1), round((t3 - t2) * 1000, 1))


@dataclasses.dataclass
class CallResult:
    ogg: bytes
    pcm: np.ndarray
    seconds: float
    stats: dict


def to_telegram(frames: list[tuple[int, bytes]] | list[bytes], mode: int = 3200, depth: int = 3,
                min_seconds: float = 0.3) -> CallResult:
    """Received M17 voice stream -> OGG/Opus. `frames` are (frame number, payload) pairs in arrival order (duplicates,
    reordering and gaps allowed) or a plain payload list (numbered from 0). Lost slots are concealed by the decoder;
    their count is reported. A call shorter than `min_seconds` is rejected (a key click is not a message)."""
    pairs = [(i, p) for i, p in enumerate(frames)] if frames and isinstance(frames[0], (bytes, bytearray)) else frames
    pb = playout.PlayoutBuffer(depth)
    dec = streamcodec.StreamDecoder(mode)
    blocks: list[np.ndarray] = []

    def drain(flush: bool):
        while (r := (pb.pop(flush=True) if flush else pb.pop_paced())) is not None:
            blocks.append(dec.decode(r[1]))

    try:
        for fn, p in pairs:
            pb.push(fn, bytes(p))
            drain(False)
        drain(True)
        pcm = np.concatenate(blocks) if blocks else np.zeros(0, "<i2")
    finally:
        dec.close()
    secs = len(pcm) / audio.RATE
    if secs < min_seconds:
        raise VoiceRejected("too_short", f"{secs:.2f} s")
    t0 = time.perf_counter()
    ogg = audio.pcm_to_ogg_opus(pcm)
    st = dataclasses.asdict(pb.stats) | {"concealed": dec.concealed, "muted": dec.muted,
                                         "encode_ogg_ms": round((time.perf_counter() - t0) * 1000, 1)}
    return CallResult(ogg, pcm, round(secs, 3), st)
