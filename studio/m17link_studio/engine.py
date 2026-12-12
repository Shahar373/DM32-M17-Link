# SPDX-License-Identifier: MIT
"""Studio engine (no Qt): sources -> M17Link Core receiver -> bounded queues -> views.

Sources run in one worker thread. The GUI polls `Engine.drain()`; every queue is bounded and
overflow is counted, so a slow GUI can never stall decoding or grow memory without limit.
"""
from __future__ import annotations

import array
import collections
import pathlib
import threading
import time

import numpy as np

from m17link import core

FS = 48_000.0
SPS = 10


class Source:
    name = "source"
    synthetic = False
    kind = "baseband"        # baseband (Hz deviation @48k) | iq | events

    def chunks(self, stop: threading.Event):
        raise NotImplementedError


class DemoSource(Source):
    """SYNTHETIC: our own encoder's packets and streams, with noise. Clearly labelled in the UI."""
    synthetic = True

    def __init__(self, noise_hz: float = 120.0, realtime: bool = True, seed: int = 1, bursts: int | None = None):
        self.name = "Offline demo (SYNTHETIC)"
        self.noise, self.realtime, self.rng, self.bursts = noise_hz, realtime, np.random.default_rng(seed), bursts

    def _burst(self, i: int) -> array.array:
        src = ["W1AW", "N0CALL", "M17LNK-1"][i % 3]
        if i % 2 == 0:
            lsf = core.lsf_bytes(core.addr_encode("@ALL"), core.addr_encode(src), 0x02)
            text = f"Demo message {i} from {src}".encode()
            return core.synth_packet_baseband(lsf, b"\x05" + text + b"\x00")
        lsf = core.lsf_bytes(core.addr_encode("@ALL"), core.addr_encode(src), 0x05)
        n = 25
        pay = bytes((f * 16 + b) & 0xFF for f in range(n) for b in range(16))
        return core.synth_stream_baseband(lsf, pay, n)

    def chunks(self, stop):
        i = 0
        while not stop.is_set() and (self.bursts is None or i < self.bursts):
            sig = np.frombuffer(self._burst(i), dtype=np.float32)
            gap = np.zeros(int(FS * 0.3), dtype=np.float32)
            x = np.concatenate([gap, sig, gap])
            if self.noise:
                x = x + self.rng.normal(0.0, self.noise, len(x)).astype(np.float32)
            for k in range(0, len(x), 4800):
                if stop.is_set():
                    return
                yield x[k:k + 4800]
                if self.realtime:
                    time.sleep(0.1)
            i += 1


class FileSource(Source):
    """Replay of a recording: f32 deviation baseband, cf32 complex IQ, or sym (int8 symbols)."""

    def __init__(self, path: str, fmt: str, rate: float = FS, tune_hz: float = 0.0, realtime: bool = False):
        self.path, self.fmt, self.rate, self.tune, self.realtime = pathlib.Path(path), fmt, rate, tune_hz, realtime
        self.name = f"File {self.path.name} ({fmt})"
        meta = self.path.with_suffix(".sigmf-meta")
        self.synthetic = meta.exists() and '"m17link:synthetic": true' in meta.read_text()
        self.kind = "iq" if fmt == "cf32" else "baseband"

    def chunks(self, stop):
        dt = {"f32": np.float32, "cf32": np.float32, "sym": np.int8}[self.fmt]
        per = 2 if self.fmt == "cf32" else 1
        block = int(self.rate * 0.1) * per
        with open(self.path, "rb") as f:
            while not stop.is_set():
                b = f.read(block * np.dtype(dt).itemsize)
                if not b:
                    return
                yield np.frombuffer(b, dtype=dt).astype(np.float32)
                if self.realtime:
                    time.sleep(0.1)


class Engine:
    def __init__(self, max_events: int = 5000, scope_seconds: float = 1.0):
        self.events: collections.deque = collections.deque(maxlen=max_events)
        self.dropped_events = 0
        self.scope = np.zeros(int(FS * scope_seconds), dtype=np.float32)   # last second of baseband
        self.spectrum_src = np.zeros(4096, dtype=np.complex64)
        self.lock = threading.Lock()
        self.source: Source | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.rx = None
        self.counters: dict = {}
        self.samples = 0
        self._phase = 0.0
        self.error = ""

    # ---- control --------------------------------------------------------------
    def start(self, source: Source) -> None:
        self.stop()
        self.source, self.error = source, ""
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="m17link-studio-src", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._thread = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ---- worker ---------------------------------------------------------------
    def _on_event(self, d, _ev):
        d["t"] = time.time()
        with self.lock:
            if len(self.events) == self.events.maxlen:
                self.dropped_events += 1
            self.events.append(d)

    def _run(self):
        src = self.source
        try:
            if src.kind == "iq":
                self.rx = core.IqReceiver(src.rate, src.tune, on_event=self._on_event)
            elif getattr(src, "fmt", "") == "sym":
                self.rx = core.Receiver(4800.0, sps=1, matched_filter=False, on_event=self._on_event)
            else:
                self.rx = core.Receiver(getattr(src, "rate", FS), on_event=self._on_event)
            for x in src.chunks(self._stop):
                if src.kind == "iq":
                    self.rx.feed(array.array("f", x.tobytes()))
                    z = x[0::2] + 1j * x[1::2]
                    with self.lock:
                        n = min(len(z), len(self.spectrum_src))
                        self.spectrum_src = np.roll(self.spectrum_src, -n)
                        self.spectrum_src[-n:] = z[-n:]
                else:
                    self.rx.feed(array.array("f", x.tobytes()))
                    with self.lock:
                        n = min(len(x), len(self.scope))
                        self.scope = np.roll(self.scope, -n)
                        self.scope[-n:] = x[-n:]
                        # baseband (FM deviation in Hz): show the spectrum of the equivalent FM signal,
                        # i.e. the occupied RF bandwidth, by integrating the deviation to phase
                        ph = self._phase + np.cumsum(2 * np.pi * x.astype(np.float64) / FS)
                        self._phase = float(ph[-1]) % (2 * np.pi) if len(ph) else self._phase
                        z = np.exp(1j * ph).astype(np.complex64)
                        m = min(len(z), len(self.spectrum_src))
                        self.spectrum_src = np.roll(self.spectrum_src, -m)
                        self.spectrum_src[-m:] = z[-m:]
                self.samples += len(x)
                self.counters = self.rx.counters()
            self.rx.flush()
            self.counters = self.rx.counters()
        except Exception as e:  # surfaced in the UI status bar
            self.error = f"{type(e).__name__}: {e}"

    # ---- GUI side ---------------------------------------------------------------
    def drain(self, max_n: int = 500) -> list[dict]:
        out = []
        with self.lock:
            while self.events and len(out) < max_n:
                out.append(self.events.popleft())
        return out

    def snapshot(self):
        with self.lock:
            return self.scope.copy(), self.spectrum_src.copy()


# ---- analysis (numpy only, testable without Qt) -----------------------------------
_RRC = None


def matched(x: np.ndarray) -> np.ndarray:
    global _RRC
    if _RRC is None:
        t = np.array(core.rrc_taps(SPS, 8), dtype=np.float32)
        _RRC = t / t.sum()
    return np.convolve(x, _RRC, mode="same")


def symbol_phase(y: np.ndarray) -> int:
    """Sampling phase (0..SPS-1) with the most open eye: maximises the |y| spread ratio."""
    best, bp = -1.0, 0
    for p in range(SPS):
        s = np.abs(y[p::SPS])
        if len(s) < 8:
            continue
        # 4FSK at +-800/+-2400 Hz: |s| takes two values at the right phase, so two histogram bins dominate
        hist = np.histogram(s, bins=16)[0]
        score = float(np.sort(hist)[-2:].sum()) / max(1, len(s))
        if score > best:
            best, bp = score, p
    return bp


def eye_traces(x: np.ndarray, max_traces: int = 200) -> np.ndarray:
    """Matched-filtered baseband cut into 2-symbol traces centred on symbol instants. Shape (n, 2*SPS+1)."""
    y = matched(x)
    if np.max(np.abs(y)) < 200:       # nothing above the noise: no eye
        return np.zeros((0, 2 * SPS + 1), dtype=np.float32)
    p = symbol_phase(y)
    starts = np.arange(p + SPS, len(y) - 2 * SPS - 1, SPS)
    starts = starts[np.abs(y[starts]) > 200]
    starts = starts[-max_traces:]
    return np.stack([y[s - SPS:s + SPS + 1] for s in starts]) if len(starts) else np.zeros((0, 2 * SPS + 1))


def symbol_histogram(x: np.ndarray, bins: int = 64, lim: float = 3600.0):
    y = matched(x)
    p = symbol_phase(y)
    s = y[p::SPS]
    s = s[np.abs(s) > 200]
    h, edges = np.histogram(s, bins=bins, range=(-lim, lim))
    return h, edges


def spectrum_db(z: np.ndarray, fs: float = FS, n: int = 1024):
    z = z[-n:]
    w = np.hanning(len(z))
    f = np.fft.fftshift(np.fft.fft(z * w))
    p = 20 * np.log10(np.abs(f) / len(z) + 1e-12)
    freqs = np.fft.fftshift(np.fft.fftfreq(len(z), 1 / fs))
    return freqs, p


def lsf_fields(lsf_hex: str) -> dict:
    b = bytes.fromhex(lsf_hex)
    dst = core.addr_decode(int.from_bytes(b[0:6], "big"))[0]
    src = core.addr_decode(int.from_bytes(b[6:12], "big"))[0]
    t = int.from_bytes(b[12:14], "big")
    dtype = {0: "reserved", 1: "data", 2: "voice", 3: "voice+data"}[(t >> 1) & 3]
    return {"dst": dst, "src": src, "type": f"0x{t:04x}", "mode": "stream" if t & 1 else "packet",
            "data_type": dtype if t & 1 else "-", "encryption": (t >> 3) & 3, "can": (t >> 7) & 15,
            "signed": bool(t & (1 << 11)), "meta": b[14:28].hex()}
