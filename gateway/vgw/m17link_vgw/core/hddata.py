# SPDX-License-Identifier: MIT
"""HD DATA in the gateway. **SIMULATION, off by default** (``[hddata] enabled``), refused on every physical backend.

The transport is the prototype in ``hddata/m17link_hd`` (docs/hd-data/README.md): a real ARQ, store and frame coding over a simulated radio and
air, with one simulated partner station. It does not use the gateway's radio, scheduler or simulated world. Every burst it "sends", answers
included, asks the TX gate and is counted against its budgets, as it would have to be with a real radio.

The package is optional: a deployed gateway does not ship it, and then the service says so and nothing else changes. Transfers and received
objects are kept in ``<data_dir>/hddata.sqlite``, apart from the gateway's database."""
from __future__ import annotations

import os
import time

from .. import _paths
from ..config import Config
from ..events import EventBus
from .messages import MessageError


class HdDataService:
    def __init__(self, cfg: Config, bus: EventBus, gate):
        self.cfg, self.bus, self.gate = cfg, bus, gate
        self.session = None
        self.why = ""

    # ---- life cycle ---------------------------------------------------------------------------------------------
    def start(self) -> None:
        c = self.cfg.hddata
        if not c.enabled or self.session:
            return
        if not self.cfg.simulated:                       # the configuration refuses this already
            self.why = "HD DATA runs on the simulator backend only"
            return
        if not _paths.have("m17link_hd"):
            self.why = "the HD DATA prototype (hddata/) is not installed here"
            return
        try:
            from m17link_hd.session import SimSession
            self.session = SimSession(self.cfg.gateway.callsign, c.partner, c.link, c.speed or None, os.path.join(self.cfg.gateway.data_dir, "hddata.sqlite"),
                                      permit=self._permit, note_tx=lambda s: self.gate.note_tx(s, activity=False), on_event=self._event, answer=c.receipts)
        except Exception as e:  # noqa: BLE001 - an experiment never stops the gateway
            self.session, self.why = None, f"HD DATA did not start: {e}"

    def stop(self) -> None:
        s, self.session = self.session, None
        if s:
            s.close()

    def _permit(self, _seconds: float) -> str:
        try:
            d = self.gate.check()
        except IndexError:                               # the gate trimmed its history in the event loop's thread: ask again later
            return "gate_busy"
        return "" if d.allowed else d.reason

    def _event(self, kind: str, info: dict) -> None:
        self.bus.publish("hddata.update", {"kind": kind} | info)

    # ---- what the API shows -------------------------------------------------------------------------------------
    def info(self) -> dict:
        codecs = {}
        if self.session:
            from m17link_hd import voice
            codecs = {n: voice.available(n) for n in voice.CODECS}
        return {"stage": "simulation", "enabled": self.cfg.hddata.enabled, "running": self.session is not None, "real_transmission": False,
                "reason": self.why, "voice_codecs": codecs,
                "note": "Prototype over a simulated radio with one simulated partner. No radio carries HD DATA; real transmission is disabled in code."}

    def snapshot(self) -> dict:
        return {"info": self.info()} | (self.session.snapshot() if self.session else {"transfers": [], "received": []})

    def _s(self):
        if not self.session:
            raise MessageError("hddata_off", self.why or "HD DATA is off ([hddata] enabled = false)", 409)
        return self.session

    # ---- sending ------------------------------------------------------------------------------------------------
    def send(self, kind: str, mcs: int | None = None, **v) -> dict:
        s = self._s()
        from m17link.telemetry import devtel
        from m17link.voice_msg import VoiceError as WavError
        from m17link.voice_msg import read_wav
        from m17link_hd import objects, voice
        now = int(time.time())
        try:
            if kind == "text":
                o = objects.text(v["text"], now)
            elif kind == "position":
                o = objects.position(v["lat"], v["lon"], alt_m=v.get("alt_m"), fix_time=v.get("fix_time"), source=v.get("source") or "fixed", created=now)
            elif kind == "telemetry":
                o = objects.telemetry(devtel.DT1(**v), now)
            elif kind == "file":
                if len(v["content"]) > self.cfg.hddata.max_file_bytes:
                    raise MessageError("too_large", f"{self.cfg.hddata.max_file_bytes} bytes at most", 413)
                o = objects.file(v["name"], v["content"], now)
            else:
                o = objects.voice_message(voice.encode(read_wav(v["content"], voice.MAX_SECONDS), v["codec"]), now)
            return {"id": s.send(o, mcs=mcs), "bytes": len(o.pack())}
        except voice.CodecUnavailable as e:
            raise MessageError("codec_unavailable", str(e), 503) from None
        except (ValueError, KeyError, WavError) as e:
            raise MessageError("bad_request", str(e), 422) from None

    def action(self, i: int, what: str, mcs: int | None = None) -> dict:
        s = self._s()
        try:
            n = s.send_again(i, mcs) if what == "send-again" else getattr(s, what)(i)
        except KeyError:
            raise MessageError("not_found", "no such transfer", 404) from None
        except ValueError as e:
            raise MessageError("bad_state", str(e), 409) from None
        return next(t for t in s.transfers() if t["id"] == (n or i))

    def set_link(self, name: str) -> dict:
        try:
            self._s().set_link(None if name == "off" else name)
        except KeyError:
            raise MessageError("bad_request", "link: strong, medium, weak, fading or off", 422) from None
        return {"link": name}

    # ---- received objects ---------------------------------------------------------------------------------------
    def content(self, i: int) -> tuple[bytes, str, str]:
        """A received file, or a received voice message as WAV -> (data, content type, file name)."""
        from m17link.voice_msg import write_wav
        from m17link_hd import objects, voice
        o = self._s().received_object(i)
        if o is None:
            raise MessageError("not_found", "no such object", 404)
        if o.kind == objects.FILE:
            v = o.value()
            return v["content"], "application/octet-stream", v["name"]
        if o.kind == objects.VOICE:
            try:
                return write_wav(voice.decode(voice.Recording.unpack(o.body))), "audio/wav", f"hd-voice-{i}.wav"
            except voice.CodecUnavailable as e:
                raise MessageError("codec_unavailable", str(e), 503) from None
        raise MessageError("bad_request", "only files and voice messages have content to download", 422)

    def delete(self, i: int) -> dict:
        if not self._s().delete_received(i):
            raise MessageError("not_found", "no such object", 404)
        return {"deleted": i}
