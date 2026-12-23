# SPDX-License-Identifier: MIT
"""HD DATA in the gateway, off by default (``[hddata] enabled``). Two sources (docs/hd-data/README.md):

* ``simulator``: SIMULATION. A real ARQ, store and frame coding over a simulated radio and air, with one simulated partner station. Every burst
  it "sends", answers included, asks the TX gate, is counted against its budgets and takes turns with the M17 queue (``_permit``, ``_hold``),
  as it would have to be with a real radio.
* ``dm32``: RECEIVE ONLY over the raw frames (KISS port 3) of the DM32 that the gateway already uses. It cannot send, so there are no receipts.

The package is optional: a deployed gateway does not ship it, and then the service says so and nothing else changes. Transfers and received
objects are kept in ``<data_dir>/hddata*.sqlite``, one file per source, apart from the gateway's database. Received positions and telemetry are
also put into the gateway's own tables, marked ``hd-data``. Nothing of HD DATA is ever given to Telegram."""
from __future__ import annotations

import json
import os
import threading
import time
from collections import Counter

from .. import _paths
from ..config import Config
from ..events import EventBus
from .messages import MessageError


class HdDataService:
    CATCH_UP_S = 86400.0

    def __init__(self, cfg: Config, bus: EventBus, gate, gw=None):
        self.cfg, self.bus, self.gate, self.gw = cfg, bus, gate, gw
        self.session = None
        self.why = ""
        self.counters: Counter = Counter()
        self._db = threading.Lock()                      # one object at a time into the gateway's tables
        self._air_until = 0.0                            # monotonic: an HD burst of ours is on air until then
        if gw and cfg.hddata.enabled and cfg.hddata.source == "simulator":
            gw.scheduler.hold = self._hold

    # ---- life cycle ---------------------------------------------------------------------------------------------
    def start(self) -> None:
        c = self.cfg.hddata
        if not c.enabled or self.session:
            return
        link = getattr(self.gw.backend, "hdraw", None) if self.gw else None
        if self.receive_only and link is None or not self.receive_only and not self.cfg.simulated:      # the configuration refuses this already
            self.why = "HD DATA needs the DM32 backend here" if self.receive_only else "this HD DATA source runs on the simulator backend only"
            return
        if not _paths.have("m17link_hd"):
            self.why = "the HD DATA prototype (hddata/) is not installed here"
            return
        try:
            me, path = self.cfg.gateway.callsign, os.path.join(self.cfg.gateway.data_dir, "hddata%s.sqlite")
            if self.receive_only:
                from m17link_hd.rxsession import RxSession
                self.session = RxSession(me, link, path % ("-dm32-sim" if link.simulated else "-dm32"), on_event=self._event)
                link.on_open = self.session.reopened
            else:
                from m17link_hd.session import SimSession
                self.session = SimSession(me, c.partner, c.link, c.speed or None, path % "", permit=self._permit, note_tx=self._sent, on_event=self._event,
                                          answer=c.receipts)
            for r in self.session.received():            # what a crash kept out of the gateway's tables; anything already there is a duplicate
                if r["received"] > time.time() - self.CATCH_UP_S:
                    self._ingest(r)
        except Exception as e:  # noqa: BLE001 - an experiment never stops the gateway
            self.session, self.why = None, f"HD DATA did not start: {e}"

    def stop(self) -> None:
        s, self.session = self.session, None
        if s:
            s.close()

    # ---- turns with M17: an HD burst starts only when no M17 transmission is queued or on air, so none waits longer than one HD burst --------
    def _permit(self, seconds: float) -> str:
        try:
            d = self.gate.check()
        except IndexError:                               # the gate trimmed its history in the event loop's thread: ask again later
            return "gate_busy"
        if not d.allowed:
            return d.reason
        speed = self.cfg.hddata.speed
        self._air_until = time.monotonic() + (seconds / speed + 1 if speed else 0)       # first take the channel, then look: M17 does the same
        if self.gw and (self.gw.scheduler.tx_active or self.gw.scheduler.depth):
            self._air_until = 0.0
            return "m17_turn"
        return ""

    def _sent(self, seconds: float) -> None:
        self._air_until = 0.0
        self.gate.note_tx(seconds, activity=False)

    def _hold(self) -> str:
        return "an HD DATA burst is on air" if self.session and time.monotonic() < self._air_until else ""

    def _event(self, kind: str, info: dict) -> None:
        if kind == "received" and self.session:
            r = next((r for r in self.session.received() if r["id"] == info["id"]), None)
            if r:
                self._ingest(r)
        self.bus.publish("hddata.update", {"kind": kind} | info)

    # ---- positions and telemetry into the gateway's own tables ----------------------------------------------------
    @property
    def simulated(self) -> bool:
        return self.gw is None or not self.gw.backend.physical or bool(getattr(self.gw.backend, "device_simulated", False))

    def _ingest(self, r: dict) -> None:
        if self.gw is None or r["kind"] not in ("position", "telemetry"):
            return
        try:
            with self._db:
                what = self._position(r) if r["kind"] == "position" else self._telemetry(r)
        except Exception as e:  # noqa: BLE001 - the object stays on the HD DATA page whatever happens here
            what = "failed"
            self.bus.publish("log", {"level": "warning", "kind": "hddata", "message": f"{r['from']}: {type(e).__name__}: {e}"})
        self.counters[f"{r['kind']}_{what}"] += 1

    def _mixed(self, sid: str) -> bool:
        """A simulated report never goes to a real station, nor the other way round."""
        st = self.gw.stations.get(sid)
        return bool(st and st["last_seen"] and bool(st["simulated"]) != self.simulated)

    def _position(self, r: dict) -> str:
        from ..location import HD_SOURCE
        from ..radio.base import RxFrame
        if self._mixed(r["from"]):
            return "refused_mixed"
        v = r["value"]
        loc = {"lat": v["latitude"], "lon": v["longitude"], "alt_m": v["altitude_m"], "fix_time": v["fix_time"],
               "protocol": f"{HD_SOURCE}/{v['position_source']}"}
        n = dict(self.gw.location.counters)
        self.gw.location.ingest(RxFrame("location", r["from"], self.cfg.gateway.callsign, location=loc, rx_time=r["received"], simulated=self.simulated,
                                        raw_id=f"hd:{r['from']}:{r['object_id']}"))
        return next((k for k in ("stored", "duplicates", "invalid", "future") if self.gw.location.counters[k] != n[k]), "refused")

    def _telemetry(self, r: dict) -> str:
        from m17link import kiss
        from m17link.telemetry import devtel, rc23rx

        from ..radio.base import RxFrame
        src, db = r["from"], self.gw.db
        if self._mixed(src):
            return "refused_mixed"
        if db.one("SELECT id FROM rc23_reports WHERE src=? AND path='hd_data' AND vd_id=?", (src, r["object_id"])):
            return "duplicates"
        body = self.session.received_object(r["id"]).body
        f = RxFrame("telemetry", src, self.cfg.gateway.callsign, payload=body, rx_time=r["received"], simulated=self.simulated)
        p = rc23rx.Rc23Packet(rc23rx.DT1, devtel.VD_TYPE_PROPOSED, r["object_id"], 0, body, devtel.decode(body))
        db.insert("rc23_reports", self.gw.rc23._row(f, src, f.dst, p, kiss.crc16(body)) | {"path": "hd_data"})
        self.gw.stations.touch(src, kind="telemetry", battery_pct=p.report.battery_pct, simulated=self.simulated, at=r["received"])
        self.bus.publish("telemetry.rc23", {"accepted": True, "src": src, "kind": rc23rx.DT1, "path": "hd_data", "field": src == self.gw.rc23.field})
        return "stored"

    # ---- what the API shows -------------------------------------------------------------------------------------
    @property
    def receive_only(self) -> bool:
        return self.cfg.hddata.source == "dm32"

    def info(self) -> dict:
        codecs, c, longest = {}, self.cfg.hddata, 0
        if self.session:
            from m17link_hd import voice
            codecs, longest = {n: voice.available(n) for n in voice.CODECS}, voice.MAX_SECONDS
        return {"stage": "receive_only" if self.receive_only else "simulation", "source": c.source, "simulated": self.simulated,
                "enabled": c.enabled, "running": self.session is not None, "real_transmission": False, "reason": self.why, "voice_codecs": codecs,
                "max_file_bytes": c.max_file_bytes, "max_voice_s": longest, "telegram": False, "ingested": dict(self.counters),
                "note": "Receive only, over the raw frames of the DM32. Nothing is sent, so the other station gets no receipt." if self.receive_only else
                        "Prototype over a simulated radio with one simulated partner. Real transmission is disabled in code."}

    def snapshot(self) -> dict:
        return {"info": self.info()} | (self.session.snapshot() if self.session else {"transfers": [], "received": []})

    def _s(self):
        if not self.session:
            raise MessageError("hddata_off", self.why or "HD DATA is off ([hddata] enabled = false)", 409)
        return self.session

    def _tx(self):
        if self.receive_only:
            raise MessageError("receive_only", "HD DATA is receive only on this radio: nothing can be sent", 409)
        return self._s()

    # ---- sending ------------------------------------------------------------------------------------------------
    def send(self, kind: str, mcs: int | None = None, **v) -> dict:
        s = self._tx()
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
        s = self._tx()
        try:
            n = s.send_again(i, mcs) if what == "send-again" else getattr(s, what)(i)
        except KeyError:
            raise MessageError("not_found", "no such transfer", 404) from None
        except ValueError as e:
            raise MessageError("bad_state", str(e), 409) from None
        return next(t for t in s.transfers() if t["id"] == (n or i))

    def set_link(self, name: str) -> dict:
        try:
            self._tx().set_link(None if name == "off" else name)
        except KeyError:
            raise MessageError("bad_request", "link: strong, medium, weak, fading, off or refusing", 422) from None
        return {"link": name}

    def simulate(self, kind: str) -> dict:
        """SIMULATION: the simulated partner sends one invented example object to this gateway. Refused with a real radio."""
        s = self._s()
        if not self.simulated:
            raise MessageError("not_simulated", "there is no simulated partner: the radio is real", 409)
        from m17link_hd import sim, voice
        try:
            o = sim.example(kind, time.time())
        except voice.CodecUnavailable as e:
            raise MessageError("codec_unavailable", str(e), 503) from None
        if self.receive_only:
            self.gw.backend.hd_receive(o)
        else:
            s.partner_sends(o)
        return {"object_id": o.object_id, "kind": o.kind_name, "bytes": len(o.pack()), "simulated": True}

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
