# SPDX-License-Identifier: MIT
"""HD DATA in the gateway, off by default (``[hddata] enabled``). Two sources (docs/hd-data/README.md):

* ``simulator``: SIMULATION. A real ARQ, store and frame coding over a simulated radio and air, with one simulated partner station. Every burst
  it "sends", answers included, asks the TX gate, is counted against its budgets and takes turns with the M17 queue (``_permit``, ``_hold``),
  as it would have to be with a real radio.
* ``dm32``: over the raw frames (KISS port 3) of the DM32 that the gateway already uses. RECEIVE ONLY, so without receipts, unless
  ``[hddata] transmit`` is on. Then it sends when the radio's firmware has a transmitter and is armed, and the gateway's gate agrees. Through a
  real radio only with ``real_transmit = true`` as well (``hdtrx.py``).

The package is optional: a gateway without it says so and nothing else changes. Transfers and received objects are kept in
``<data_dir>/hddata*.sqlite``, one file per source, apart from the gateway's database. Received positions and telemetry are also put into the
gateway's own tables, marked ``hd-data``. Telegram gets nothing of HD DATA unless ``[hddata] telegram = true``: then texts, files and voice from
stations that may go to Telegram. Positions and telemetry never."""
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


TX_WHY = {
    "real_tx_off": "sending HD DATA through a real radio is off (hddata.real_transmit = false)",
    "firmware_too_old": "this radio's firmware does not answer STATUS_GET, so its readiness cannot be checked before a transmission",
    "tx_not_in_this_firmware": "this radio's firmware can only receive HD DATA",
    "radio_not_ready": "the radio has not answered on its raw-frame interface",
    "radio_disconnected": "the radio is not connected",
}


def call_allowed(rc, src: int, dst: str) -> bool:
    """The RSP1B's own filters (radio.rsp1b.allowed_*), as for its calls."""
    from m17link import bearer
    return (not rc.allowed_sources or bearer.decode_callsign(src).upper() in rc.allowed_sources) and \
        (not rc.allowed_destinations or dst.upper() in rc.allowed_destinations)


class HdDataService:
    CATCH_UP_S = 86400.0

    def __init__(self, cfg: Config, bus: EventBus, gate, gw=None):
        self.cfg, self.bus, self.gate, self.gw = cfg, bus, gate, gw
        self.session = None
        self.why = ""
        self.counters: Counter = Counter()
        self._db = threading.Lock()                      # one object at a time into the gateway's tables
        self._air_until = 0.0                            # monotonic: an HD burst of ours is on air until then
        self.heard_by_sdr = self.sdr_duplicates = self.only_sdr = 0
        self.inbound_hooks: list = []                    # fn(received object, content or None): Telegram, when [hddata] telegram
        if gw and cfg.hddata.enabled and (cfg.hddata.source == "simulator" or cfg.hddata.transmit):
            gw.scheduler.hold = self._hold

    # ---- life cycle ---------------------------------------------------------------------------------------------
    def start(self) -> None:
        c = self.cfg.hddata
        if not c.enabled or self.session:
            return
        link = getattr(self.gw.backend, "hdraw", None) if self.gw else None
        over_radio = c.source == "dm32"
        if c.source == "rsp1b":
            self._start_sdr()
            return
        if over_radio and link is None or not over_radio and not self.cfg.simulated:      # the configuration refuses this already
            self.why = "HD DATA needs the DM32 backend here" if over_radio else "this HD DATA source runs on the simulator backend only"
            return
        if not _paths.have("m17link_hd"):
            self.why = "the HD DATA prototype (hddata/) is not installed here"
            return
        try:
            me, path = self.cfg.gateway.callsign, os.path.join(self.cfg.gateway.data_dir, "hddata%s.sqlite")
            if over_radio:
                file = path % ("-dm32-sim" if link.simulated else "-dm32")
                if c.transmit:
                    from ..radio.dm32.hdtrx import TrxSession
                    s = TrxSession(me, link, file, on_event=self._event, permit=self._radio_permit, note_tx=self._sent, receipts=c.receipts,
                                   queue_ttl_s=c.queue_ttl_s, real_tx=c.real_transmit,
                                   gate_open=lambda: self.gw.backend.may_go_on()[0])
                    link.on_close, link.on_drop = s.lost, s.not_sent
                    self.gw.backend.hd_sending = lambda: s.sending
                else:
                    from m17link_hd.rxsession import RxSession
                    s = RxSession(me, link, file, on_event=self._event)
                self.session = s
                link.on_open = s.reopened
            else:
                from m17link_hd.session import SimSession
                self.session = SimSession(me, c.partner, c.link, c.speed or None, path % "", permit=self._permit, note_tx=self._sent, on_event=self._event,
                                          answer=c.receipts)
            self._keep_policy()
            self._limit_store()
            self._listen_monitor()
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

    # ---- an SDR that listens ----
    def _start_sdr(self) -> None:
        if not (_paths.have("m17link_hd") and _paths.have("m17link_sdr")):
            self.why = "the HD DATA prototype (hddata/) or the SDR receiver (sdr/) is not installed here"
            return
        b = self.gw.backend
        try:
            from .hdair_store import AirSession
            self.session = AirSession(self.cfg.gateway.callsign, os.path.join(self.cfg.gateway.data_dir, "hddata-rsp1b.sqlite"), self._event,
                                      lambda: b.hd, lambda: bool(getattr(b.demod, "simulated", False)))
            self._keep_policy()
            self._limit_store()
            for r in self.session.received():
                if time.time() - r["received"] < 86400:
                    self._ingest(r)
        except Exception as e:  # noqa: BLE001 - the page says why; the gateway runs without it
            self.why = f"{type(e).__name__}: {e}"[:200]
            return
        b.on_object = self._heard_by_sdr

    def _listen_monitor(self) -> None:
        m = getattr(self.gw, "monitor", None)
        if m is not None and self.cfg.radio.rsp1b.hd_data:
            m.backend.on_object = self._heard_by_monitor

    def _heard_by_sdr(self, key, data: bytes, dst: str) -> None:
        self.heard_by_sdr += 1
        s = self.session
        if s and call_allowed(self.cfg.radio.rsp1b, key[0], dst):
            s.heard(key, data)

    def _heard_by_monitor(self, key, data: bytes, dst: str) -> None:
        """The second receiver heard a whole object. The one for us that the DM32 missed is kept once; the store knows it if both heard it.
        It stays unacknowledged: only the DM32 can answer, so its sender may send it again, and that copy is a known one."""
        from .hdair_store import keep
        s = self.session
        self.heard_by_sdr += 1
        if s is None or dst.upper() != self.cfg.gateway.callsign.upper():
            return

        def store():
            i = keep(s, key, data)
            if i is None:
                self.sdr_duplicates += 1
                return
            self.only_sdr += 1
            from m17link import bearer
            s._events.append(("received", {"id": i, "peer": bearer.decode_callsign(key[0])}))
        try:
            s._do(store)
        except RuntimeError:                             # the session is closing
            pass

    def _radio_permit(self, seconds: float) -> str:
        """The same question for a burst through the DM32. Whether the channel is free is asked of the radio, which looks right before it keys;
        a channel that it reports as busy is respected here already."""
        gw, b = self.gw, self.gw.backend
        if gw.scheduler.stuck is not None:
            return "tx_stuck"
        try:
            d = self.gate.check(b.device_inhibited(), b.hd_tx_ready())
        except IndexError:
            return "gate_busy"
        if not d.allowed:
            return d.reason
        if gw.scheduler.tx_active or gw.scheduler.depth:
            return "m17_turn"
        b.want_channel_report()
        if b.local_tx_active() or b.channel_state().busy:
            return "channel_busy"
        return ""

    def _sent(self, seconds: float) -> None:
        self._air_until = 0.0
        self.gate.note_tx(seconds, activity=False)
        try:                                             # so that a restart does not forget what the hourly budgets already spent
            if self.gw:
                self.gw.db.insert("tx_log", {"at": time.time(), "airtime_s": round(seconds, 3), "kind": "hddata", "ref": None, "ok": 1,
                                             "simulated": int(self.simulated)})
        except Exception:  # noqa: BLE001 - the gateway is closing its database
            pass

    def _hold(self) -> str:
        if getattr(self.session, "sending", False):
            return "an HD DATA burst is on air"
        return "an HD DATA burst is on air" if self.session and time.monotonic() < self._air_until else ""

    def _event(self, kind: str, info: dict) -> None:
        if kind == "received" and self.session:
            r = next((r for r in self.session.received() if r["id"] == info["id"]), None)
            if r:
                self._ingest(r)
                self._hooks(r)
            self._limit_store()
        if kind == "transfer" and info.get("final") and getattr(self.gw, "telegram", None):
            self.gw.telegram.hd_outcome(info)
        self.bus.publish("hddata.update", {"kind": kind} | info)

    def _hooks(self, r: dict) -> None:
        if r["kind"] not in ("text", "file", "voice") or not self.inbound_hooks:
            return
        for fn in self.inbound_hooks:
            try:
                fn(r | {"simulated": self.simulated}, None if r["kind"] == "text" else self.content)
            except Exception as e:  # noqa: BLE001
                self.bus.publish("log", {"level": "warning", "kind": "hddata", "message": f"Telegram: {type(e).__name__}"})

    def diagnostics(self) -> dict:
        """Counters for the diagnostics page and the export: no texts, no file names, no contents."""
        s = self.session
        if s is None:
            return {"running": False, "why": self.why, "source": self.cfg.hddata.source}
        d = s.snapshot()
        done = [t for t in d["transfers"] if t["state"] == "DELIVERED" and t["air_s"]]
        link = getattr(self.gw.backend, "hdraw", None)
        return {"running": True, "source": self.cfg.hddata.source, "tx": self.tx_state(), "stats": d["stats"], "radio": d.get("radio"),
                "transfers": {x: sum(t["state"] == x for t in d["transfers"]) for x in sorted({t["state"] for t in d["transfers"]})},
                "waiting": sum(t["state"] in ("QUEUED", "HELD") for t in d["transfers"]), "repeated_frames": sum(t["repeats"] for t in d["transfers"]),
                "goodput_bps": round(sum(8 * t["bytes"] for t in done) / sum(t["air_s"] for t in done)) if done else None,
                "received": len(d["received"]), "stored_bytes": self.used_bytes(), "ingested": dict(self.counters), "line": dict(link.counters) if link else None,
                "heard_by_sdr": {"objects": self.heard_by_sdr, "duplicates": self.sdr_duplicates, "only_there": self.only_sdr}}

    # ---- how much is kept -------------------------------------------------------------------------------------------
    def used_bytes(self) -> int:
        s = self.session
        if not s:
            return 0
        with s._lock:
            return int(s.store.db.execute("SELECT COALESCE(SUM(LENGTH(data)),0) FROM inbox").fetchone()[0])

    def _keep_policy(self) -> None:
        """Storing off (C13): the HD DATA store writes no position either; what it received stays in memory."""
        store = getattr(self.session, "store", None)
        if self.gw is not None and store is not None:
            from m17link import bearer

            def keep(src: int | None = None) -> bool:        # the sender's address for a received position, none for a sent one
                return self.gw.may_store_position(None if src is None else bearer.decode_callsign(src).upper())
            store.keep_positions = keep

    def _limit_store(self) -> None:
        """Past ``max_store_mb`` nothing more is taken: the other station is told so. Nothing is deleted here."""
        s = self.session
        full = self.used_bytes() >= self.cfg.hddata.max_store_mb * 1_000_000
        if full and not getattr(s, "_full", False):
            s.station.rx.accept = lambda key, data: False
            self.bus.publish("log", {"level": "warning", "kind": "hddata", "message": "the HD DATA store is full: received objects are refused"})
        elif not full and getattr(s, "_full", False):
            s.station.rx.accept = s.station._accept
        s._full = full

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
        extra = {}
        if v.get("version") == "D1":                     # a radio's own report: how old the fix was when it was packed, so at least that old now
            loc |= {k: v[k] for k in ("accuracy_m", "speed_mps", "course_deg")}
            if v["age_s"] is not None:
                loc["fix_time"], extra["fix_time_kind"] = r["received"] - v["age_s"], "d1_older" if v["age_older"] else "d1_upper_bound"
        n = dict(self.gw.location.counters)
        self.gw.location.ingest(RxFrame("location", r["from"], self.cfg.gateway.callsign, location=loc, rx_time=r["received"], simulated=self.simulated,
                                        raw_id=f"hd:{r['from']}:{r['object_id']}"), extra=extra)
        return next((k for k in ("stored", "not_stored", "duplicates", "invalid", "future") if self.gw.location.counters[k] != n[k]), "refused")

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
        return self.cfg.hddata.source == "rsp1b" or self.cfg.hddata.source == "dm32" and not self.cfg.hddata.transmit

    def tx_state(self) -> dict:
        """May objects be sent now, and if not, why. ``locked``: no setting of the gateway can change the answer."""
        if self.receive_only:
            return {"possible": False, "problem": "receive_only", "locked": False}
        s = self.session
        if s is None:
            return {"possible": False, "problem": "off", "locked": False}
        if not hasattr(s, "tx_problem"):
            return {"possible": True, "problem": "", "locked": False}
        why = s.tx_problem()
        return {"possible": s.can_send, "problem": why, "locked": why in ("tx_not_in_this_firmware", "firmware_too_old")}

    def info(self) -> dict:
        codecs, c, longest = {}, self.cfg.hddata, 0
        if self.session:
            from m17link_hd import voice
            codecs, longest = {n: voice.available(n) for n in voice.CODECS}, voice.MAX_SECONDS
        real = c.source == "dm32" and c.transmit and c.real_transmit and not self.simulated
        return {"stage": "receive_only" if self.receive_only else "radio" if real else "simulation", "source": c.source, "simulated": self.simulated,
                "enabled": c.enabled, "running": self.session is not None, "real_transmission": real, "tx": self.tx_state(),
                "stored_bytes": self.used_bytes(), "max_store_bytes": c.max_store_mb * 1_000_000, "partner": c.partner, "reason": self.why, "voice_codecs": codecs,
                "max_file_bytes": c.max_file_bytes, "max_voice_s": longest, "telegram": bool(c.telegram), "ingested": dict(self.counters),
                "note": "Receive only, over the raw frames of the DM32. Nothing is sent, so the other station gets no receipt." if self.receive_only else
                        "Both directions over the raw frames of a REAL DM32. Every burst is a radio transmission." if real else
                        "Both directions over the raw frames of the DM32. Only a simulated radio is sent through (hddata.real_transmit is off)." if c.source == "dm32"
                        else "Prototype over a simulated radio with one simulated partner. Nothing is transmitted."}

    def snapshot(self) -> dict:
        snap = self.session.snapshot() if self.session else {"transfers": [], "received": []}
        shows = self.gw.location.shows_stored
        for r in snap["received"]:                           # rule 8: a station that said no since it was received
            if "latitude" in r["value"] and not shows(r["from"]):
                r["value"] = r["value"] | {"latitude": None, "longitude": None, "position_withheld": True}
        return {"info": self.info()} | snap

    def _s(self):
        if not self.session:
            raise MessageError("hddata_off", self.why or "HD DATA is off ([hddata] enabled = false)", 409)
        return self.session

    def _tx(self):
        if self.receive_only:
            raise MessageError("receive_only", "HD DATA is receive only on this radio: nothing can be sent", 409)
        s = self._s()
        t = self.tx_state()
        if not t["possible"]:
            raise MessageError(t["problem"] or "tx_unavailable", TX_WHY.get(t["problem"], "HD DATA cannot be sent now"), 409)
        return s

    # ---- sending ------------------------------------------------------------------------------------------------
    def send(self, kind: str, mcs: int | None = None, to: str | None = None, **v) -> dict:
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
            to = (to or self.cfg.hddata.partner).upper()
            if to == "@ALL" or to == self.cfg.gateway.callsign.upper():
                raise MessageError("bad_destination", "HD DATA goes to one other station; there is no broadcast", 422)
            if self.cfg.hddata.source == "simulator" and to != self.cfg.hddata.partner.upper():
                raise MessageError("bad_destination", f"the simulation has one partner, {self.cfg.hddata.partner}", 422)
            if self.gw and not self.gw.stations.tx_allowed(to):
                raise MessageError("station_blocked", f"transmission to {to} is disabled for this station", 403)
            return {"id": s.send(o, to, mcs=mcs), "bytes": len(o.pack()), "to": to}
        except voice.CodecUnavailable as e:
            raise MessageError("codec_unavailable", str(e), 503) from None
        except (ValueError, KeyError, WavError) as e:
            raise MessageError("bad_request", str(e), 422) from None

    def action(self, i: int, what: str, mcs: int | None = None) -> dict:
        s = self._s() if what == "cancel" and not self.receive_only else self._tx()      # stopping is always allowed
        try:
            n = s.send_again(i, mcs) if what == "send-again" else getattr(s, what)(i)
        except KeyError:
            raise MessageError("not_found", "no such transfer", 404) from None
        except ValueError as e:
            raise MessageError("bad_state", str(e), 409) from None
        return next(t for t in s.transfers() if t["id"] == (n or i))

    def set_link(self, name: str) -> dict:
        try:
            s = self._tx()
            if hasattr(s, "set_link"):
                s.set_link(None if name == "off" else name)
            elif self.simulated:
                with self.gw.backend.world.gateway_radio.medium.lock:
                    self.gw.backend.hd_radio.set_link(name)
            else:
                raise MessageError("not_simulated", "a real radio's link cannot be set", 409)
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
        if self.cfg.hddata.source == "dm32":
            self.gw.backend.hd_receive(o)
        elif self.cfg.hddata.source == "rsp1b":
            import zlib

            from m17link import bearer
            s.heard((bearer.encode_callsign(self.cfg.hddata.partner), o.object_id & 0xFFFF, zlib.crc32(o.pack())), o.pack())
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
