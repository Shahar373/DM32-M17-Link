# SPDX-License-Identifier: MIT
"""Voice message audio: Telegram OGG/Opus <-> PCM <-> Codec 2 (the speaker's own voice, no speech-to-text).

Telegram -> radio:  OGG/Opus (or a browser recording: WebM/Opus, WAV) --ffmpeg--> 8 kHz mono s16 PCM
                    -> DC removal, peak normalisation with a gain cap -> Codec 2 (3200 or 1600) -> M17 stream
Radio -> Telegram:  M17 stream -> Codec 2 frames -> PCM 8 kHz -> ffmpeg -> OGG/Opus (mono, 24 kb/s) -> sendVoice

Codec 2 is the project's ctypes binding (``m17link.voice_msg.Codec2``, the reference libcodec2 loaded at run time,
LGPL, never linked). ffmpeg is a separate process (``voice.ffmpeg``); no audio library is linked into the gateway.
Every conversion has a time limit and input size limit; inputs are validated by ffprobe-free means (ffmpeg's own
decode must succeed and the decoded duration must be within ``voice.max_seconds``).
"""
from __future__ import annotations

import io
import shutil
import subprocess
import wave

import numpy as np

RATE = 8000


class AudioError(RuntimeError):
    pass


class AudioUnavailable(AudioError):
    pass


# ---- Codec 2 -------------------------------------------------------------------------------------------------------
class Codec:
    def __init__(self):
        from m17link.voice_msg import Codec2
        self._c = Codec2()

    @property
    def available(self) -> bool:
        return self._c.available

    @property
    def problem(self) -> str:
        return self._c.problem or ""

    def geometry(self, mode: int) -> tuple[int, int]:
        """(samples per frame, bytes per frame)."""
        return self._c.geometry(mode)

    def encode(self, pcm: np.ndarray, mode: int) -> bytes:
        if not self.available:
            raise AudioUnavailable(f"Codec 2 is not available: {self.problem}")
        return self._c.encode(np.asarray(pcm, dtype=np.int16), mode)

    def decode(self, frames: bytes, mode: int) -> np.ndarray:
        if not self.available:
            raise AudioUnavailable(f"Codec 2 is not available: {self.problem}")
        return np.asarray(self._c.decode(frames, mode), dtype=np.int16)

    def duration(self, frames: bytes, mode: int) -> float:
        spf, bpf = self.geometry(mode)
        return (len(frames) // bpf) * spf / RATE


# ---- PCM helpers ----------------------------------------------------------------------------------------------------
def normalize(pcm: np.ndarray, peak_dbfs: float = -1.0, max_gain_db: float = 20.0) -> np.ndarray:
    """Remove DC and scale the peak to ``peak_dbfs``, never amplifying more than ``max_gain_db`` (noise stays noise)."""
    x = np.asarray(pcm, dtype=np.float32)
    if not len(x):
        return np.asarray(pcm, dtype=np.int16)
    x = x - float(np.mean(x))
    peak = float(np.max(np.abs(x))) or 1.0
    target = 32767.0 * 10 ** (peak_dbfs / 20)
    g = min(target / peak, 10 ** (max_gain_db / 20))
    return np.clip(x * g, -32768, 32767).astype(np.int16)


def peaks(pcm: np.ndarray, bins: int = 64) -> list[float]:
    """Waveform summary for the UI: the peak of each of ``bins`` slices, 0..1."""
    x = np.abs(np.asarray(pcm, dtype=np.float32)) / 32768.0
    if not len(x):
        return []
    edges = np.linspace(0, len(x), bins + 1).astype(int)
    return [round(float(x[a:b].max()) if b > a else 0.0, 3) for a, b in zip(edges[:-1], edges[1:])]


def wav_bytes(pcm: np.ndarray, rate: int = RATE) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.asarray(pcm, dtype=np.int16).tobytes())
    return b.getvalue()


def read_wav(data: bytes) -> np.ndarray:
    """A 16-bit mono 8 kHz WAV without ffmpeg (other WAVs go through ffmpeg)."""
    with wave.open(io.BytesIO(data)) as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1 or w.getframerate() != RATE:
            raise AudioError("needs ffmpeg: not 16-bit mono 8 kHz")
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).copy()


# ---- ffmpeg ---------------------------------------------------------------------------------------------------------
class Converter:
    def __init__(self, ffmpeg: str = "ffmpeg", timeout_s: float = 30.0):
        self.ffmpeg = shutil.which(ffmpeg) or (ffmpeg if shutil.which(ffmpeg) else None)
        self.timeout_s = timeout_s

    @property
    def available(self) -> bool:
        return self.ffmpeg is not None

    def _run(self, args: list[str], data: bytes) -> bytes:
        if not self.ffmpeg:
            raise AudioUnavailable("ffmpeg is not installed")
        try:
            p = subprocess.run([self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", *args],
                               input=data, capture_output=True, timeout=self.timeout_s, check=False)
        except subprocess.TimeoutExpired:
            raise AudioError("audio conversion timed out") from None
        if p.returncode != 0:
            msg = p.stderr.decode("utf-8", "replace").strip().splitlines()
            raise AudioError(f"audio conversion failed: {msg[-1] if msg else p.returncode}")
        return p.stdout

    def to_pcm(self, data: bytes, max_seconds: float) -> np.ndarray:
        """Any audio ffmpeg can read (OGG/Opus, WebM, WAV, MP3, M4A) -> 8 kHz mono int16, at most max_seconds."""
        if data[:4] == b"RIFF":
            try:
                pcm = read_wav(data)
                return self._limit(pcm, max_seconds)
            except AudioError:
                pass
        raw = self._run(["-i", "pipe:0", "-t", f"{max_seconds + 0.5:.2f}", "-vn", "-ac", "1", "-ar", str(RATE),
                         "-f", "s16le", "pipe:1"], data)
        pcm = np.frombuffer(raw, dtype=np.int16).copy()
        if not len(pcm):
            raise AudioError("no audio in the file")
        return self._limit(pcm, max_seconds)

    @staticmethod
    def _limit(pcm: np.ndarray, max_seconds: float) -> np.ndarray:
        if len(pcm) > (max_seconds + 0.25) * RATE:
            raise AudioError(f"longer than {max_seconds:g} s")
        return pcm

    def to_ogg_opus(self, pcm: np.ndarray, bitrate: str = "24k") -> bytes:
        """8 kHz PCM -> OGG/Opus as Telegram expects for a voice note (sendVoice)."""
        return self._run(["-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0", "-c:a", "libopus",
                          "-b:a", bitrate, "-application", "voip", "-f", "ogg", "pipe:1"],
                         np.asarray(pcm, dtype=np.int16).tobytes())


def tone_pcm(seconds: float, freq: float = 440.0) -> np.ndarray:
    """A plain test tone (fixtures only)."""
    t = np.arange(int(seconds * RATE)) / RATE
    return (np.sin(2 * np.pi * freq * t) * 12000).astype(np.int16)


def speech_like_pcm(seconds: float, seed: int = 0) -> np.ndarray:
    """Synthetic, speech-shaped test audio (the SDK's generator; never a recording of a person)."""
    from m17link.voice_msg import synthetic_speech
    try:
        return np.asarray(synthetic_speech(seconds, seed=seed), dtype=np.int16)
    except TypeError:
        return np.asarray(synthetic_speech(seconds), dtype=np.int16)
