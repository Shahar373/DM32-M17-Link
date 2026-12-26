# SPDX-License-Identifier: MIT
"""Live push-to-talk from a browser (WebSocket ``/api/v1/audio/ptt``, administrators). SIMULATION: only a backend whose capabilities say
``live_voice`` takes it: the simulator (Codec 2), and a DM32 whose firmware takes HD LIVE from a computer (IMBE, ``[hdlive]``). Only the codecs that the
backend names are used; one is never put in the place of another.

The browser sends 40 ms of 8 kHz PCM at a time. Audio is transmitted while it is spoken or not at all: a browser that stalls, falls behind or
disappears ends the transmission, and nothing is kept to be sent later. The operator's gate is asked before the start and again every second."""
from __future__ import annotations

import asyncio
import time

import numpy as np

from ..radio.base import RadioError
from .live import UNIT, ImbeEncoder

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

    def close(self) -> None:
        pass


def encoder(codec: str):
    if codec != "imbe_4400":
        return Codec2Encoder(int(codec[-4:]))
    try:
        return ImbeEncoder()
    except (ImportError, RuntimeError, AttributeError) as e:
        raise PttRefused("imbe_unavailable", f"the IMBE codec is not installed on this computer: {e}"[:300]) from None


def is_simulated(b) -> bool:
    return not b.physical or bool(getattr(b, "device_simulated", False))


class PttService:
    def __init__(self, gw):
        self.gw, self.active = gw, None
        self.stats = {"started": 0, "refused": 0, "stopped_by_browser": 0, "stalled": 0, "overrun": 0, "gate_closed": 0, "too_long": 0, "disconnected": 0, "ended_by_radio": 0}
        gw.scheduler.holds.append(lambda: "a live voice call from the browser" if self.active else "")

    def info(self) -> dict:
        c = self.gw.backend.capabilities()
        return {"available": c.live_voice, "reason": c.live_voice_reason, "now": self.gw.voice.hd_live_now() if "imbe_4400" in c.live_codecs else "", "codecs": list(c.live_codecs) if c.live_voice else [],
                "max_seconds": self.gw.cfg.radio.max_voice_tx_seconds, "active": self.active, "stats": dict(self.stats), "simulated": is_simulated(self.gw.backend)}

    def begin(self, dst: str, codec: str, by: str):
        gw = self.gw
        from ..config import norm_callsign
        try:
            c = gw.backend.capabilities()
            if not c.live_voice:
                raise PttRefused("live_voice_unavailable", c.live_voice_reason or "this radio connection cannot carry live voice from a computer")
            if codec not in c.live_codecs:
                raise PttRefused("codec_not_supported", f"{codec}: this radio connection sends {', '.join(c.live_codecs)}")
            try:
                dst = "@ALL" if dst.strip().upper() == "@ALL" else norm_callsign(dst)
            except ValueError:
                raise PttRefused("bad_callsign", "choose a station, or @ALL") from None
            if not gw.stations.tx_allowed(dst):
                raise PttRefused("station_blocked", f"transmission to {dst} is disabled for this station")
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
            enc = encoder(codec)
        except PttRefused:
            self.stats["refused"] += 1
            raise
        self.active = {"dst": dst, "codec": codec, "by": by, "started": time.time(), "seconds": 0.0}
        self.stats["started"] += 1
        return enc

    async def run(self, dst: str, codec: str, by: str, receive, state) -> dict:
        """``receive()`` -> PCM bytes, or None when the operator let go; raises ConnectionError when the browser is gone.
        ``state(**)`` tells the browser. Returns the summary."""
        waited = await self._fresh_channel()
        enc = self.begin(dst, codec, by)
        gw, a = self.gw, self.active
        frames, why, t0, checked = [], "released", None, time.monotonic()
        limit = gw.cfg.radio.max_voice_tx_seconds
        opened, sim, res, told = False, is_simulated(gw.backend), None, False
        try:
            try:
                await gw.backend.live_open(gw.cfg.gateway.callsign, a["dst"], codec)
            except RadioError as e:
                self.stats["refused"] += 1
                raise PttRefused(getattr(e, "code", "radio_error"), str(e)[:200]) from None
            opened = True
            if waited and not await self._drop_old(receive):            # the key was let go while the channel was looked at
                return {"type": "end", "why": "released", "seconds": 0.0, "voice_id": None, "simulated": sim}
            told = gw.backend.live_status() is None                     # a backend that does not know says it is on air at once
            await state(type="state", state="on_air" if told else "asking", simulated=sim, dst=a["dst"], codec=codec)
            gw.bus.publish("radio.tx", {"phase": "start", "ref": "ptt", "kind": "voice", "dst": a["dst"], "simulated": sim})
            while True:
                if not told and (s := gw.backend.live_status()) is not None:
                    if s["state"] == "on_air":
                        told = True
                        await state(type="state", state="on_air", simulated=sim, dst=a["dst"], codec=codec)
                if (s := gw.backend.live_status()) is not None and s["state"] in ("done", "refused", "aborted", "expired"):
                    why = "radio"
                    self.stats["ended_by_radio"] += 1
                    break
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
                        said = gw.backend.live_status()
                        # a call the radio has already ended keeps the radio's reason: the gate only closed after it
                        if not said or said["state"] in ("asked", "accepted", "on_air"):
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
            enc.close()
            secs = len(frames) * .04
            try:
                if opened:
                    res = await gw.backend.live_close(why)
                    if res is not None:                                       # the radio's own count
                        secs = res["units"] * .04
                    if secs:
                        gw.gate.note_tx(secs)
                        gw.db.insert("tx_log", {"at": time.time(), "airtime_s": round(secs, 3), "kind": "voice", "ref": None,
                                                "ok": int(res is None or res["state"] == "done"), "simulated": int(sim)})
            finally:
                self.active = None
            gw.bus.publish("radio.tx", {"phase": "end", "ref": "ptt", "kind": "voice", "dst": a["dst"], "ok": opened, "detail": why,
                                        "simulated": sim, "airtime_s": round(secs, 2)})
        if res is not None and res["state"] != "done" and not why.startswith("gate:"):
            why = res["reason"] or res["state"]
            if not secs:                                                      # it never was on air, so it is not in the history as sent
                return {"type": "refused", "reason": why, "detail": f"the radio: {res['state']}"}
        v = None
        if len(frames) >= 3 and (secs or res is None):
            v = await asyncio.to_thread(gw.voice.record_live, a["dst"], b"".join(frames), int(codec[-4:]), by, why, sim, res)
        return {"type": "end", "why": why, "seconds": round(secs, 2), "voice_id": v["id"] if v else None, "simulated": sim}

    async def _fresh_channel(self) -> bool:
        """A radio that is asked for the channel only now and then: give it a moment for a fresh answer. -> True when it took a while."""
        t0 = time.monotonic()
        if self.gw.backend.capabilities().channel_occupancy:
            while time.monotonic() - t0 < 1.5 and self.gw.scheduler.check(channel=True).reason in ("channel_stale", "channel_unknown"):
                await asyncio.sleep(.05)
        return time.monotonic() - t0 > .1

    @staticmethod
    async def _drop_old(receive) -> bool:
        """What was said before the radio was ready is not sent late. -> False: the key was let go."""
        for _ in range(200):
            try:
                if await asyncio.wait_for(receive(), .005) is None:
                    return False
            except asyncio.TimeoutError:
                return True
            except ConnectionError:
                return False
        return True
