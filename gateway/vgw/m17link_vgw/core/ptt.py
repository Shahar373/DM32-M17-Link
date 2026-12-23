# SPDX-License-Identifier: MIT
"""Live push-to-talk from a browser (WebSocket ``/api/v1/audio/ptt``, administrators). SIMULATION: only a backend whose capabilities say
``live_voice`` takes it, and no backend for a physical radio does.

The browser sends 40 ms of 8 kHz PCM at a time. Audio is transmitted while it is spoken or not at all: a browser that stalls, falls behind or
disappears ends the transmission, and nothing is kept to be sent later. The operator's gate is asked before the start and again every second."""
from __future__ import annotations

import asyncio
import time

import numpy as np

from .live import UNIT

FIRST_S, GAP_S, AHEAD_S = 1.5, 0.6, 1.0              # to the first audio; between units; audio that arrives this much faster than it is spoken


class PttRefused(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail


class Codec2Encoder:
    def __init__(self, mode: int):
        from m17link.voice_msg import Codec2
        self.c = Codec2()
        if not self.c.available:
            raise PttRefused("codec_unavailable", f"Codec 2 is not available: {self.c.problem}")
        self.mode, self.prev = mode, np.zeros(UNIT, np.int16)
        self.n = 16 if mode == 3200 else 8

    def encode(self, pcm: np.ndarray) -> bytes:
        out = self.c.encode(np.concatenate([self.prev, pcm]), self.mode)[-self.n:]       # the unit before warms the encoder up
        self.prev = pcm
        return out


class PttService:
    def __init__(self, gw):
        self.gw, self.active = gw, None
        self.stats = {"started": 0, "refused": 0, "stopped_by_browser": 0, "stalled": 0, "overrun": 0, "gate_closed": 0, "too_long": 0, "disconnected": 0}
        gw.scheduler.holds.append(lambda: "a live voice call from the browser" if self.active else "")

    def info(self) -> dict:
        c = self.gw.backend.capabilities()
        return {"available": c.live_voice, "reason": c.live_voice_reason, "codecs": ["codec2_3200", "codec2_1600"] if c.live_voice else [],
                "max_seconds": self.gw.cfg.radio.max_voice_tx_seconds, "active": self.active, "stats": dict(self.stats), "simulated": not self.gw.backend.physical}

    def begin(self, dst: str, codec: str, by: str) -> Codec2Encoder:
        gw = self.gw
        from ..config import norm_callsign
        try:
            c = gw.backend.capabilities()
            if not c.live_voice:
                raise PttRefused("live_voice_unavailable", c.live_voice_reason or "this radio connection cannot carry live voice from a computer")
            if codec not in ("codec2_3200", "codec2_1600"):
                raise PttRefused("codec_not_supported", f"{codec}: live transmission is possible with Codec 2 only")
            try:
                dst = "@ALL" if dst.strip().upper() == "@ALL" else norm_callsign(dst)
            except ValueError:
                raise PttRefused("bad_callsign", "choose a station, or @ALL") from None
            if self.active:
                raise PttRefused("busy", f"{self.active['by']} is speaking")
            if gw.scheduler.tx_active or gw.scheduler.depth:
                raise PttRefused("busy", "a queued transmission goes first")
            d = gw.scheduler.check(channel=True)
            if not d.allowed:
                raise PttRefused(d.reason, d.detail)
            clear, code, why = gw.scheduler.channel()
            if not clear:
                raise PttRefused(code, why)
            enc = Codec2Encoder(int(codec[-4:]))
        except PttRefused:
            self.stats["refused"] += 1
            raise
        self.active = {"dst": dst, "codec": codec, "by": by, "started": time.time(), "seconds": 0.0}
        self.stats["started"] += 1
        return enc

    async def run(self, dst: str, codec: str, by: str, receive, state) -> dict:
        """``receive()`` -> PCM bytes, or None when the operator let go; raises ConnectionError when the browser is gone.
        ``state(**)`` tells the browser. Returns the summary."""
        enc = self.begin(dst, codec, by)
        gw, a = self.gw, self.active
        frames, why, t0, checked = [], "released", None, time.monotonic()
        limit = gw.cfg.radio.max_voice_tx_seconds
        opened = False
        try:
            await gw.backend.live_open(gw.cfg.gateway.callsign, a["dst"], codec)
            opened = True
            await state(type="state", state="on_air", simulated=not gw.backend.physical, dst=a["dst"], codec=codec)
            gw.bus.publish("radio.tx", {"phase": "start", "ref": "ptt", "kind": "voice", "dst": a["dst"], "simulated": not gw.backend.physical})
            while True:
                try:
                    pcm = await asyncio.wait_for(receive(), FIRST_S if t0 is None else GAP_S)
                except asyncio.TimeoutError:
                    why = "stalled"
                    self.stats["stalled"] += 1
                    break
                except ConnectionError:
                    why = "disconnected"
                    self.stats["disconnected"] += 1
                    break
                if pcm is None:
                    self.stats["stopped_by_browser"] += 1
                    break
                now = time.monotonic()
                t0 = now if t0 is None else t0
                if len(pcm) != 2 * UNIT:
                    why = "bad_audio"
                    break
                if len(frames) * .04 - (now - t0) > AHEAD_S:                 # old audio from a queue somewhere: not what is being said now
                    why = "overrun"
                    self.stats["overrun"] += 1
                    break
                if now - checked > 1:
                    checked = now
                    d = gw.scheduler.check()
                    if not d.allowed:
                        why = f"gate:{d.reason}"
                        self.stats["gate_closed"] += 1
                        break
                unit = enc.encode(np.frombuffer(pcm, "<i2"))
                await gw.backend.live_frame(unit)
                frames.append(unit)
                a["seconds"] = round(len(frames) * .04, 2)
                if a["seconds"] >= limit:
                    why = "too_long"
                    self.stats["too_long"] += 1
                    break
        finally:
            self.active = None
            secs = len(frames) * .04
            if opened:
                await gw.backend.live_close(why)
                gw.gate.note_tx(secs)
                gw.db.insert("tx_log", {"at": time.time(), "airtime_s": round(secs, 3), "kind": "voice", "ref": None, "ok": 1,
                                        "simulated": int(not gw.backend.physical)})
            gw.bus.publish("radio.tx", {"phase": "end", "ref": "ptt", "kind": "voice", "dst": a["dst"], "ok": opened, "detail": why,
                                        "simulated": not gw.backend.physical, "airtime_s": round(secs, 2)})
        v = None
        if len(frames) >= 3:
            v = await asyncio.to_thread(gw.voice.record_live, a["dst"], b"".join(frames), int(codec[-4:]), by, why)
        return {"type": "end", "why": why, "seconds": round(secs, 2), "voice_id": v["id"] if v else None, "simulated": not gw.backend.physical}
