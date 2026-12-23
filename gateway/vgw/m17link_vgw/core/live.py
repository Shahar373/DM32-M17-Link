# SPDX-License-Identifier: MIT
"""What is being received now, as PCM for browsers that listen (WebSocket ``/api/v1/audio/live``, signed-in users only).

A receiver calls ``feed(path)(kind, ...)`` from its own thread: start, then one call for each 40 ms unit (``None`` = lost), then end. Nothing is
decoded while nobody listens. Each listener has a bounded queue; a slow one loses the oldest audio (counted) and never slows a receiver down.
One call is played at a time for each path. A codec that is not installed is said so; another codec is never used in its place."""
from __future__ import annotations

import asyncio
import ctypes as C
import json
import threading
import time

import numpy as np

UNIT = 320                                            # samples of 40 ms at 8 kHz
QUIET = np.zeros(UNIT, np.int16)


class Codec2Stream:
    def __init__(self, mode: int):
        from m17link.voice_msg import Codec2
        self.c, self.mode = Codec2(), mode
        if not self.c.available:
            raise RuntimeError(f"Codec 2 is not available: {self.c.problem}")
        self.unit = 16 if mode == 3200 else 8
        self.last = None

    def decode(self, data: bytes) -> np.ndarray:
        # the library binding starts a new decoder each time, so the unit before is decoded too and dropped: no click at the seams
        prev = self.last or data
        self.last = data
        return np.asarray(self.c.decode(prev[:self.unit] + data[:self.unit], self.mode), np.int16)[-UNIT:]

    def close(self) -> None:
        pass


class ImbeStream:
    def __init__(self):
        from m17link_hd import voice
        self.L = voice._mbe()                         # raises CodecUnavailable with what is missing
        self.h = self.L.shim_open(4400)

    def decode(self, data: bytes) -> np.ndarray:
        out = np.zeros(UNIT, np.int16)
        for i in (0, 1):
            self.L.shim_decode(self.h, data[11 * i:11 * i + 11], out[160 * i:].ctypes.data_as(C.c_void_p))
        return out

    def close(self) -> None:
        if self.h:
            self.L.shim_close(self.h)
            self.h = None


class ImbeEncoder:
    """Speech -> 22-byte units of 40 ms, one after the other: the codec keeps its state over the call."""

    def __init__(self):
        from m17link_hd import voice
        self.L = voice._mbe()                         # raises CodecUnavailable with what is missing
        self.h = self.L.shim_open(4400)

    def encode(self, pcm: np.ndarray) -> bytes:
        x, out = np.ascontiguousarray(pcm, np.int16), []
        for i in (0, 160):
            b = C.create_string_buffer(11)
            self.L.shim_encode(self.h, x[i:].ctypes.data_as(C.c_void_p), b)
            out.append(b.raw)
        return b"".join(out)

    def close(self) -> None:
        if self.h:
            self.L.shim_close(self.h)
            self.h = None


def opener(codec: str):
    if codec == "imbe_4400":
        return ImbeStream()
    if codec in ("codec2_3200", "codec2_1600"):
        return Codec2Stream(int(codec[-4:]))
    raise RuntimeError(f"unknown codec {codec}")


def imbe_pcm(frames: bytes, lost: set[int]) -> np.ndarray:
    """A stored HD LIVE call -> PCM. A lost unit is silence: what was not received is not invented."""
    d = ImbeStream()
    try:
        return np.concatenate([QUIET if i in lost else d.decode(frames[22 * i:22 * i + 22]) for i in range(len(frames) // 22)] or [QUIET[:0]])
    finally:
        d.close()


class Listener:
    LIMIT = 75                                        # 3 s of units

    def __init__(self, loop):
        self.loop, self.q, self.dropped = loop, asyncio.Queue(), 0

    def put(self, item) -> None:                      # in the event loop
        if self.q.qsize() >= self.LIMIT:
            old = self.q.get_nowait()
            self.dropped += isinstance(old, bytes)
            if isinstance(old, str):                  # a start or an end is never lost
                item, old = (item, old) if isinstance(item, str) else (old, item)
        self.q.put_nowait(item)


class LiveAudio:
    IDLE_S = 3.0

    def __init__(self, bus):
        self.bus, self.lock, self.listeners, self.streams, self.seq = bus, threading.RLock(), set(), {}, 0
        self.stats = {"calls": 0, "units": 0, "units_lost": 0, "listeners_peak": 0, "codec_unavailable": 0, "dropped_units": 0}

    # ---- listeners (event loop) ----
    def join(self) -> Listener:
        li = Listener(asyncio.get_running_loop())
        with self.lock:
            self.listeners.add(li)
            self.stats["listeners_peak"] = max(self.stats["listeners_peak"], len(self.listeners))
            for s in self.streams.values():
                li.put(json.dumps({"type": "start", **s["info"]}))
        return li

    def leave(self, li: Listener) -> None:
        with self.lock:
            self.listeners.discard(li)
            self.stats["dropped_units"] += li.dropped

    def _all(self, item) -> None:
        for li in list(self.listeners):
            try:
                li.loop.call_soon_threadsafe(li.put, item)
            except RuntimeError:                      # its loop is closed
                self.listeners.discard(li)

    # ---- receivers (any thread) ----
    def feed(self, path: str):
        return lambda kind, **k: self._on(path, kind, **k)

    def _on(self, path: str, kind: str, **k) -> None:
        with self.lock:
            s = self.streams.get(path)
            if kind == "start":
                if s:
                    self._on(path, "end", why="a new call")
                self.seq = (self.seq + 1) & 0xFF
                info = {"id": self.seq, "path": path, "src": k["src"], "dst": k["dst"], "codec": k["codec"], "simulated": bool(k.get("simulated")),
                        "rate": 8000, "at": time.time(), "problem": ""}
                self.streams[path] = {"info": info, "dec": None, "n": 0}
                self.stats["calls"] += 1
                self._all(json.dumps({"type": "start", **info}))
                self.bus.publish("audio.live", {"phase": "start", **info})
            elif s is None:
                return
            elif kind == "frame":
                self.stats["units"] += 1
                self.stats["units_lost"] += k["data"] is None
                s["n"] += 1
                if not self.listeners or s["info"]["problem"]:
                    return
                if s["dec"] is None:
                    try:
                        s["dec"] = opener(s["info"]["codec"])
                    except Exception as e:  # noqa: BLE001
                        self.stats["codec_unavailable"] += 1
                        s["info"]["problem"] = "codec_unavailable"
                        self._all(json.dumps({"type": "problem", "id": s["info"]["id"], "problem": "codec_unavailable", "detail": str(e)[:200]}))
                        return
                pcm = QUIET if k["data"] is None else s["dec"].decode(k["data"])
                self._all(bytes([s["info"]["id"], int(k["data"] is None)]) + pcm.astype("<i2").tobytes())
            else:
                del self.streams[path]
                if s["dec"]:
                    s["dec"].close()
                e = {"id": s["info"]["id"], "path": path, "why": str(k.get("why", ""))[:80], "seconds": round(s["n"] * .04, 2)}
                self._all(json.dumps({"type": "end", **e}))
                self.bus.publish("audio.live", {"phase": "end", **e})

    def to_dict(self) -> dict:
        with self.lock:
            return {"listeners": len(self.listeners), "calls": [s["info"] | {"seconds": round(s["n"] * .04, 2)} for s in self.streams.values()], "stats": dict(self.stats)}
