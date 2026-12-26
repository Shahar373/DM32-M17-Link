# SPDX-License-Identifier: MIT
"""Voice messages (asynchronous): store, convert, queue, transmit, forward. The original voice, never TTS/STT.

States, outbound: CONVERTING -> QUEUED -> TRANSMITTING -> TRANSMITTED; FAILED | EXPIRED | CANCELLED;
DELIVERY_UNKNOWN when a transmission was under way at a restart. Inbound: RECEIVED.

Voice is never transmitted again automatically after a restart: QUEUED voice is held (an operator releases it),
TRANSMITTING becomes DELIVERY_UNKNOWN. A voice message expires after ``voice.ttl_s`` (default 30 minutes): an old
voice message arriving on the radio long after it was spoken is more confusing than useful.

Files: ``<data_dir>/voice/<id>.c2`` (Codec 2 frames, what goes on air or came off it) and ``<id>.ogg`` (OGG/Opus for
the browser and Telegram), owner-only permissions.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import shutil
import time

from ..audio import AudioError, Codec, Converter, normalize, peaks
from ..aio import stop_task, wait_event
from ..config import Config, norm_callsign
from ..events import EventBus
from ..radio.base import RxFrame, TxFrame
from ..radio.scheduler import RadioScheduler, TxRefused, TxRejected
from ..storage import Database, new_id
from .messages import MessageError
from .voice_engine import EngineRejected, load as load_engine

CONVERTING, QUEUED, TRANSMITTING, TRANSMITTED = "CONVERTING", "QUEUED", "TRANSMITTING", "TRANSMITTED"
FAILED, EXPIRED, CANCELLED, DELIVERY_UNKNOWN, RECEIVED = "FAILED", "EXPIRED", "CANCELLED", "DELIVERY_UNKNOWN", \
    "RECEIVED"
# every state change goes through _set, which refuses anything not listed here (as for text messages)
TRANSITIONS = {
    CONVERTING: {QUEUED, FAILED},
    QUEUED: {TRANSMITTING, EXPIRED, CANCELLED, FAILED},
    TRANSMITTING: {TRANSMITTED, FAILED, QUEUED, DELIVERY_UNKNOWN, CANCELLED},   # QUEUED: the gate closed before key-up
    TRANSMITTED: set(),
    FAILED: {QUEUED},                 # operator retry
    EXPIRED: {QUEUED},
    CANCELLED: {QUEUED},
    DELIVERY_UNKNOWN: {QUEUED, CANCELLED},
    RECEIVED: set(),
}


HD_WAIT = ("radio_disconnected", "radio_not_ready")          # a queued HD LIVE message waits for these to pass
IMBE_MODE = 4400                      # voice.codec_mode of an HD LIVE call; Codec 2 has 3200 and 1600


class VoiceService:
    def __init__(self, cfg: Config, db: Database, bus: EventBus, stations, scheduler: RadioScheduler):
        self.cfg, self.db, self.bus, self.stations, self.sched = cfg, db, bus, stations, scheduler
        self.codec = Codec()
        self.conv = Converter(cfg.voice.ffmpeg)
        self.dir = os.path.join(cfg.gateway.data_dir, "voice")
        os.makedirs(self.dir, mode=0o750, exist_ok=True)
        self.engine, self.engine_note = load_engine(cfg.voice.engine)
        self.inbound_hooks: list = []
        self.hd_live = lambda: "firmware_interface"         # set by the gateway: why this radio connection cannot send HD LIVE; "" when it can
        self.hd_live_now = lambda: ""                       # ... and what the radio's operator would have to change
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self.counters = {"received": 0, "sent": 0, "failed": 0, "conversion_errors": 0, "expired": 0}

    def info(self) -> dict:
        return {"codec2": self.codec.available, "codec2_problem": self.codec.problem, "imbe": _imbe_problem() == "", "imbe_problem": _imbe_problem(), "ffmpeg": self.conv.available,
                "engine": {"requested": self.cfg.voice.engine, "active": self.engine.name if self.engine else "builtin",
                           "note": self.engine_note},
                "hd_live": self.hd_live(), "outbound": self.cfg.hdlive.outbound,
                "mode": self.cfg.voice.codec_mode, "max_seconds": self.cfg.voice.max_seconds,
                "max_voice_tx_seconds": self.cfg.radio.max_voice_tx_seconds,        # the scheduler refuses a longer transmission
                "ttl_s": self.cfg.voice.ttl_s}

    def recover(self) -> dict:
        n_u = self.db.execute("UPDATE voice SET state=?, error='the gateway stopped during the transmission' "
                              "WHERE state=?", (DELIVERY_UNKNOWN, TRANSMITTING)).rowcount
        n_h = self.db.execute("UPDATE voice SET held=1 WHERE state=? AND held=0", (QUEUED,)).rowcount
        n_c = self.db.execute("UPDATE voice SET state=?, error='interrupted conversion' WHERE state=?",
                              (FAILED, CONVERTING)).rowcount
        return {"delivery_unknown": n_u, "held": n_h, "failed_conversion": n_c}

    # ---- files ----------------------------------------------------------------------------------------------
    def _path(self, vid: str, ext: str) -> str:
        return os.path.join(self.dir, f"{vid}.{ext}")

    @staticmethod
    def _write(path: str, data: bytes) -> None:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
        with os.fdopen(fd, "wb") as f:
            f.write(data)

    def audio(self, vid: str) -> tuple[bytes, str]:
        """OGG/Opus when available, else WAV decoded from the Codec 2 frames."""
        v = self.db.one("SELECT * FROM voice WHERE id=?", (vid,))
        if not v:
            raise MessageError("not_found", "no such voice message", 404)
        if v["ogg_path"] and os.path.exists(v["ogg_path"]):
            with open(v["ogg_path"], "rb") as f:
                return f.read(), "audio/ogg"
        if v["c2_path"] and os.path.exists(v["c2_path"]):
            return self.wav(vid), "audio/wav"
        raise MessageError("gone", "the audio file is no longer stored", 410)

    def wav(self, vid: str) -> bytes:
        """WAV decoded from the stored codec frames (Codec 2, or IMBE for an HD LIVE call), 8 kHz mono."""
        v = self.db.one("SELECT * FROM voice WHERE id=?", (vid,))
        if not v:
            raise MessageError("not_found", "no such voice message", 404)
        if not (v["c2_path"] and os.path.exists(v["c2_path"])):
            raise MessageError("gone", "the audio file is no longer stored", 410)
        from ..audio import wav_bytes
        if v["codec_mode"] == IMBE_MODE:
            with open(v["c2_path"], "rb") as f:
                return wav_bytes(self._imbe(f.read(), json.loads(v["evidence"] or "{}").get("receiver") or {}))
        if not self.codec.available:
            raise MessageError("unavailable", f"Codec 2 is not available: {self.codec.problem}", 503)
        with open(v["c2_path"], "rb") as f:
            return wav_bytes(self.codec.decode(f.read(), v["codec_mode"]))

    @staticmethod
    def _imbe(frames: bytes, rx: dict):
        """HD LIVE speech. Never played with another codec: without the IMBE library the frames stay stored and the answer says why."""
        from .live import imbe_pcm
        try:
            return imbe_pcm(frames, {int(i) for i in rx.get("lost_at") or ()})
        except (ImportError, RuntimeError) as e:
            raise MessageError("codec_unavailable", f"the IMBE codec is not installed on this computer: {e}"[:300], 503) from None

    HD_MAX_S = 29.9                                          # the radio ends a call at 30 s

    @staticmethod
    def _imbe_encode(pcm) -> bytes:
        import numpy as np

        from .live import UNIT, ImbeEncoder
        e = ImbeEncoder()
        try:
            pcm = np.concatenate([pcm, np.zeros(-len(pcm) % UNIT, np.int16)]).astype(np.int16)
            return b"".join(e.encode(pcm[i:i + UNIT]) for i in range(0, len(pcm), UNIT))
        finally:
            e.close()

    def media(self, vid: str) -> tuple[bytes, str, str] | None:
        """(audio, mime type, file ending) to give to Telegram, or None when this computer cannot make any."""
        ogg = self.ogg_bytes(vid)
        if ogg is not None:
            return ogg, "audio/ogg", "ogg"
        try:
            return self.wav(vid), "audio/wav", "wav"
        except (MessageError, AudioError):
            return None

    def record_live(self, dst: str, frames: bytes, mode: int, by: str, why: str, simulated: bool | None = None, radio: dict | None = None) -> dict:
        """What was spoken live from the browser, for the history. It went out already; nothing here can send it again."""
        vid, now = new_id(), time.time()
        sim = self.cfg.simulated if simulated is None else simulated
        path = self._path(vid, "imbe" if mode == IMBE_MODE else "c2")
        self._write(path, frames)
        row = {"id": vid, "direction": "out", "station_id": dst, "origin": "ptt", "state": TRANSMITTED, "created_at": now, "updated_at": now,
               "codec_mode": mode, "c2_path": path, "author": by[:80], "simulated": int(sim),
               "evidence": json.dumps({"live": True, "end_reason": why, "transmitted": "radio_reported" if radio else "simulated" if sim else "unknown"}
                                      | ({"radio": radio} if radio else {}))}
        try:
            if mode == IMBE_MODE:
                row.update(duration_s=round(len(frames) // 22 * self.FRAME_S, 2), frames=len(frames) // 11)
                pcm = self._imbe(frames, {})
            else:
                pcm = self.codec.decode(frames, mode)
                row.update(duration_s=round(len(pcm) / 8000, 2), frames=len(frames) // self.codec.geometry(mode)[1])
            row["peaks"] = json.dumps(peaks(pcm))
        except (AudioError, MessageError) as e:
            row["error"] = str(e)
        self.db.insert("voice", row)
        v = self.get(vid)
        self.bus.publish("voice.new", v)
        return v

    def _inbound_imbe(self, f: RxFrame) -> dict | None:
        """A received HD LIVE call: its IMBE frames are kept as they came."""
        n = min(len(f.voice_frames) // 22, int(self.RX_MAX_S / self.FRAME_S))
        frames, vid, now = f.voice_frames[:n * 22], new_id(), time.time()
        path = self._path(vid, "imbe")
        self._write(path, frames)
        ev = {"raw_id": f.raw_id, "rx": f.signal.to_dict(), "dst": f.dst, "can": f.can, "path": f.path, "receiver": f.voice_rx or {},
              "engine": {"name": "imbe", "stats": self._with_rx_loss({"lost": 0}, f, n)}}
        row = {"id": vid, "direction": "in", "station_id": f.src.upper(), "origin": "radio", "state": RECEIVED, "created_at": f.rx_time, "updated_at": now,
               "codec_mode": IMBE_MODE, "c2_path": path, "duration_s": round(n * self.FRAME_S, 2), "frames": 2 * n, "simulated": int(f.simulated)}
        try:
            pcm = self._imbe(frames, f.voice_rx or {})
            row["peaks"] = json.dumps(peaks(pcm))
            if self.conv.available:
                self._write(self._path(vid, "ogg"), self.conv.to_ogg_opus(pcm))
                row["ogg_path"] = self._path(vid, "ogg")
        except MessageError as e:
            self.counters["imbe_not_playable"] = self.counters.get("imbe_not_playable", 0) + 1
            row["error"] = e.detail
        except AudioError as e:
            self.counters["conversion_errors"] += 1
            row["error"] = str(e)
        row["evidence"] = json.dumps(ev)
        self.db.insert("voice", row)
        self.counters["received"] += 1
        self.stations.touch(row["station_id"], kind="voice", simulated=f.simulated, message=True)
        v = self.get(vid)
        self.bus.publish("voice.new", v)
        for fn in self.inbound_hooks:
            try:
                fn(v)
            except Exception as e:  # noqa: BLE001 - never breaks reception; only the type is logged
                self.bus.publish("log", {"level": "error", "kind": "forwarding", "message": type(e).__name__})
        return v

    def ogg_bytes(self, vid: str) -> bytes | None:
        v = self.db.one("SELECT ogg_path FROM voice WHERE id=?", (vid,))
        if v and v["ogg_path"] and os.path.exists(v["ogg_path"]):
            with open(v["ogg_path"], "rb") as f:
                return f.read()
        return None

    # ---- inbound --------------------------------------------------------------------------------------------
    # ---- G-6: the receiver's loss metadata is data from another process: validate it before it is shown or acted on ---------------
    RX_MAX_S = 125.0                 # longest received stream the Gateway converts (the upper bound of radio.max_voice_tx_seconds)
    FRAME_S = 0.04                   # one M17 stream frame

    @classmethod
    def sanitize_rx(cls, rx: dict | None, n_frames: int) -> tuple[dict | None, list[str]]:
        """Return (clean metadata, anomalies). Counts must be non-negative integers no larger than the stream the receiver
        delivered plus a small margin and no larger than ``RX_MAX_S``; ``frames_missing`` can never exceed the span; a
        ``frames_span`` that disagrees with the frames actually delivered is implausible. A field that fails is dropped (UNKNOWN,
        never a default) and listed in the anomalies; ``tail_unknown`` is kept exactly as reported (absent -> True, the safe
        reading). Nothing here inserts silence or lengthens audio: the audio always has exactly the frames delivered."""
        if not isinstance(rx, dict) or not rx:
            return None, []
        cap = int(cls.RX_MAX_S / cls.FRAME_S)
        margin = max(4, n_frames // 10)
        out: dict = {}
        bad: list[str] = []

        def count(key: str, hi: int) -> int | None:
            v = rx.get(key)
            if v is None:
                return None
            if isinstance(v, bool) or not isinstance(v, int | float) or v != v or v < 0 or v != int(v) or v > hi:
                bad.append(f"{key}={v!r}")
                return None
            return int(v)

        span = count("frames_span", min(cap, n_frames + margin))
        if span is not None and abs(span - n_frames) > margin:
            bad.append(f"frames_span={span} but {n_frames} frames were delivered")
            span = None
        hi = span if span is not None else min(cap, n_frames + margin)
        for k in ("frames_ok", "frames_untrusted", "frames_missing", "duplicates", "out_of_order"):
            out[k] = count(k, hi if k not in ("duplicates", "out_of_order") else cap)
        out["frames_span"] = span
        if None not in (span, out["frames_ok"], out["frames_untrusted"], out["frames_missing"]) \
                and out["frames_ok"] + out["frames_untrusted"] + out["frames_missing"] > span + margin:
            bad.append("frame classes add up to more than the span")
            out["frames_ok"] = out["frames_untrusted"] = out["frames_missing"] = None
        out["frames_implausible"] = count("frames_implausible", cap)
        out["frames_lead_missing"] = count("frames_lead_missing", cap)
        out["frames_lost_min"] = count("frames_lost_min", cap)
        out["tail_unknown"] = bool(rx.get("tail_unknown", True))
        for k in ("eos_seen", "end_reason", "fec_corrected_mean"):
            if k in rx:
                out[k] = rx[k] if isinstance(rx[k], str | bool | int | float | type(None)) else None
        out["valid"] = not bad
        return out, bad

    @classmethod
    def _with_rx_loss(cls, stats: dict, f: RxFrame, n_frames: int | None = None) -> dict:
        """G-3/G-6: the receiver hands the engine a stream whose missing frames are already concealed in place (timing kept), so
        the engine cannot see the loss. What the receiver observed is carried into the record, validated first.

        ``loss.measured`` = frame numbers the receiver saw skipped (a count, trustworthy only when ``rx_valid``);
        ``loss.inferred`` = what the decoder guessed from the audio (``engine_lost``); ``loss.lead`` = frames before the first one
        heard (a lower bound only); ``tail_unknown`` = the end of the stream was never heard, so frames lost at the end cannot be
        counted at all. ``lost`` stays the sum the earlier versions reported (measured + inferred)."""
        rx, bad = cls.sanitize_rx(f.voice_rx, n_frames if n_frames is not None else 0)
        if rx is None and not f.voice_rx:
            return stats
        stats["engine_lost"] = stats.get("lost", 0)
        measured = (rx or {}).get("frames_missing") if not bad else None
        stats["lost"] = int(measured or 0) + int(stats["engine_lost"])
        stats["untrusted"] = int((rx or {}).get("frames_untrusted") or 0)
        stats["rx"] = rx
        stats["rx_valid"] = not bad
        if bad:
            stats["rx_anomalies"] = bad[:8]
        stats["loss"] = {"measured": measured, "inferred": int(stats["engine_lost"]), "lead": (rx or {}).get("frames_lead_missing"),
                         "tail_unknown": (rx or {}).get("tail_unknown", True),
                         "basis": "receiver frame numbers" if measured is not None else "unknown: the receiver's counts were refused"
                         if bad else "none reported"}
        return stats

    def inbound(self, f: RxFrame) -> dict | None:
        src = f.src.upper()
        mode = f.voice_mode or 3200
        if not f.voice_frames:
            return None
        frames = f.voice_frames
        if f.voice_codec == "codec2" and mode not in (3200, 1600):
            raise ValueError(f"Codec 2 mode {mode} is not supported: the call was not stored")
        clamp = 0
        fbytes = 16 if mode == 3200 else 8                 # codec bytes in one 40 ms M17 stream frame (3200: two 20 ms frames)
        max_bytes = int(self.RX_MAX_S / self.FRAME_S) * fbytes
        if len(frames) > max_bytes and f.voice_codec == "codec2":                       # a stream longer than any real call: bounded, never converted whole
            clamp = (len(frames) - max_bytes) // fbytes     # stream frames cut off
            frames = frames[:max_bytes]
            f = dataclasses.replace(f, voice_frames=frames,
                                    voice_rx=dict(f.voice_rx or {}, tail_unknown=True))
            self.counters["rx_clamped"] = self.counters.get("rx_clamped", 0) + 1
        if self.db.one("SELECT id FROM voice WHERE evidence LIKE ?", (f'%"raw_id": "{f.raw_id}"%',)) and f.raw_id:
            return None
        if f.voice_codec == "imbe_4400":
            return self._inbound_imbe(f)
        if f.voice_codec != "codec2":
            self.counters["codec_not_supported"] = self.counters.get("codec_not_supported", 0) + 1
            raise ValueError(f"voice codec {f.voice_codec!r} is not supported: the call was not stored")
        vid = new_id()
        now = time.time()
        c2 = self._path(vid, "c2")
        self._write(c2, f.voice_frames)
        row = {"id": vid, "direction": "in", "station_id": src, "origin": "radio", "state": RECEIVED,
               "created_at": f.rx_time, "updated_at": now, "codec_mode": mode, "c2_path": c2,
               "evidence": json.dumps({"raw_id": f.raw_id, "rx": f.signal.to_dict(), "dst": f.dst, "can": f.can} | ({"path": f.path} if f.path else {})
                                  | ({"receiver": f.voice_rx} if f.voice_rx else {})),
               "simulated": int(f.simulated)}
        if self.engine is not None:
            try:
                r = self.engine.to_telegram(f.voice_frames, mode)
                self._write(self._path(vid, "ogg"), r.ogg)
                row.update(ogg_path=self._path(vid, "ogg"), duration_s=round(r.seconds, 2),
                           frames=len(f.voice_frames) // (self.codec.geometry(mode)[1] if self.codec.available else 8), peaks=json.dumps(peaks(r.pcm)))
                ev = json.loads(row["evidence"])
                ev["engine"] = {"name": "dv", "stats": self._with_rx_loss(dict(r.stats), f, len(f.voice_frames) // fbytes)}
                if clamp:
                    ev["engine"]["stats"]["span_clamped"] = clamp
                row["evidence"] = json.dumps(ev)
            except EngineRejected as e:
                if e.reason == "too_short":
                    self.counters["too_short"] = self.counters.get("too_short", 0) + 1
                    return None                          # a key click is not a message
                self.counters["conversion_errors"] += 1
                row["error"] = str(e)
            except Exception as e:  # noqa: BLE001
                self.counters["conversion_errors"] += 1
                row["error"] = f"{type(e).__name__}: {e}"
            self.db.insert("voice", row)
            self.counters["received"] += 1
            self.stations.touch(src, kind="voice", rssi_dbm=f.signal.rssi_dbm, snr_db=f.signal.snr_db,
                                simulated=f.simulated, message=True)
            v = self.get(vid)
            self.bus.publish("voice.new", v)
            for fn in self.inbound_hooks:
                try:
                    fn(v)
                except Exception as e:  # noqa: BLE001 - never breaks reception; only the type is logged
                    self.bus.publish("log", {"level": "error", "kind": "forwarding", "message": type(e).__name__})
            return v
        try:
            pcm = self.codec.decode(f.voice_frames, mode)
            row["duration_s"] = round(len(pcm) / 8000, 2)
            row["frames"] = len(f.voice_frames) // self.codec.geometry(mode)[1]
            row["peaks"] = json.dumps(peaks(pcm))
            if f.voice_rx:                               # the built-in conversion infers nothing, but the receiver's measured loss is kept
                ev = json.loads(row["evidence"])
                ev["engine"] = {"name": "builtin", "stats": self._with_rx_loss({"lost": 0}, f, len(f.voice_frames) // fbytes)}
                row["evidence"] = json.dumps(ev)
            if self.conv.available:
                ogg = self.conv.to_ogg_opus(pcm)
                self._write(self._path(vid, "ogg"), ogg)
                row["ogg_path"] = self._path(vid, "ogg")
        except AudioError as e:
            self.counters["conversion_errors"] += 1
            row["error"] = str(e)
        self.db.insert("voice", row)
        self.counters["received"] += 1
        self.stations.touch(src, kind="voice", rssi_dbm=f.signal.rssi_dbm, snr_db=f.signal.snr_db,
                            simulated=f.simulated, message=True)
        v = self.get(vid)
        self.bus.publish("voice.new", v)
        for fn in self.inbound_hooks:
            try:
                fn(v)
            except Exception as e:  # noqa: BLE001 - never breaks reception; only the type is logged
                self.bus.publish("log", {"level": "error", "kind": "forwarding", "message": type(e).__name__})
        return v

    # ---- outbound -------------------------------------------------------------------------------------------
    def create(self, station: str, data: bytes, *, origin: str, author: str = "", tg_chat_id: int | None = None,
               tg_message_id: int | None = None, codec: str = "") -> dict:
        """``codec``: "codec2" or "imbe_4400", else ``hdlive.outbound``. What cannot be sent with it is refused, not sent with the other."""
        if self.cfg.rx_only:
            raise MessageError("rx_only", "this gateway is receive-only: nothing can be transmitted", 409)
        try:
            dst = norm_callsign(station) if station.upper() != "@ALL" else "@ALL"
        except ValueError:
            raise MessageError("bad_callsign", f"not a valid callsign: {station!r}", 422) from None
        if not self.stations.tx_allowed(dst):
            raise MessageError("station_blocked", f"transmission to {dst} is disabled for this station", 403)
        if len(data) > self.cfg.voice.max_upload_bytes:
            raise MessageError("too_large", "audio file too large", 413)
        if not data:
            raise MessageError("empty", "no audio", 422)
        imbe = (codec or self.cfg.hdlive.outbound) == "imbe_4400"
        if imbe and (why := next((w for w in (self.hd_live(), _imbe_problem()) if w and w not in HD_WAIT), "")):
            raise MessageError("hd_live_unavailable", f"HD LIVE cannot be sent here: {why}", 409)
        if not imbe and self.engine is None and not self.codec.available:
            raise MessageError("unavailable", f"Codec 2 is not available: {self.codec.problem}", 503)
        try:
            free_mb = shutil.disk_usage(self.cfg.gateway.data_dir).free / 1e6
        except OSError:
            free_mb = None
        if free_mb is not None and free_mb < self.cfg.retention.min_free_disk_mb:
            raise MessageError("disk_full", f"only {free_mb:.0f} MB free; voice messages need "
                               f"{self.cfg.retention.min_free_disk_mb} MB", 507)
        depth = self.db.scalar("SELECT COUNT(*) FROM voice WHERE direction='out' AND state IN (?,?)",
                               (QUEUED, CONVERTING))
        if depth >= self.cfg.voice.queue_limit:
            raise MessageError("queue_full", f"{depth} voice messages are already queued", 429)
        mode = IMBE_MODE if imbe else self.cfg.voice.codec_mode
        engine = None if imbe else self.engine
        plan_report = None
        if engine is not None:
            try:
                o = self.engine.to_radio(data, mode, self.cfg.voice.max_seconds)
            except EngineRejected as e:
                self.counters["conversion_errors"] += 1
                raise MessageError(e.reason, str(e), 422) from None
            pcm, frames, plan_report = o.pcm, o.frames, o.report
        try:
            if engine is None:
                pcm = self.conv.to_pcm(data, min(self.cfg.voice.max_seconds, self.HD_MAX_S) if imbe else self.cfg.voice.max_seconds)
        except AudioError as e:
            self.counters["conversion_errors"] += 1
            raise MessageError("bad_audio", str(e), 422) from None
        if len(pcm) < 0.3 * 8000:
            raise MessageError("too_short", "shorter than 0.3 s", 422)
        if engine is None:
            pcm = normalize(pcm)
            frames = self._imbe_encode(pcm) if imbe else self.codec.encode(pcm, mode)
        vid = new_id()
        now = time.time()
        c2 = self._path(vid, "imbe" if imbe else "c2")
        self._write(c2, frames)
        ogg_path = None
        if engine is not None:
            if o.ogg:
                self._write(self._path(vid, "ogg"), o.ogg)
                ogg_path = self._path(vid, "ogg")
        elif self.conv.available:
            # what the radio will play: the Codec 2 version, decoded (so the operator hears the real quality)
            try:
                self._write(self._path(vid, "ogg"), self.conv.to_ogg_opus(self._imbe(frames, {}) if imbe else self.codec.decode(frames, mode)))
                ogg_path = self._path(vid, "ogg")
            except AudioError:
                pass
        self.db.insert("voice", {"id": vid, "direction": "out", "station_id": dst, "origin": origin, "state": QUEUED,
                                 "created_at": now, "updated_at": now, "expires_at": now + self.cfg.voice.ttl_s,
                                 "duration_s": round(len(pcm) / 8000, 2), "codec_mode": mode,
                                 "frames": len(frames) // (11 if imbe else self.codec.geometry(mode)[1]), "c2_path": c2,
                                 "ogg_path": ogg_path, "peaks": json.dumps(peaks(pcm)), "author": author[:80],
                                 "tg_chat_id": tg_chat_id, "tg_message_id": tg_message_id,
                                 "simulated": int(self.cfg.simulated),
                                 **({"evidence": json.dumps({"engine": {"name": "dv", "plan": plan_report}})}
                                    if plan_report else {})})
        v = self.get(vid)
        self.bus.publish("voice.new", v)
        self._wake.set()
        return v

    def cancel(self, vid: str, by: str = "") -> dict:
        v = self.get(vid)
        if not v:
            raise MessageError("not_found", "no such voice message", 404)
        if v["state"] == TRANSMITTING and (self.sched.cancel(vid) or self.sched.stop_active(vid, by)):
            return self.get(vid)                             # ends by what the radio says: CANCELLED, or DELIVERY_UNKNOWN when a part was on air
        if v["state"] not in (QUEUED, DELIVERY_UNKNOWN):
            raise MessageError("conflict", f"cannot cancel in state {v['state']}", 409)
        self.sched.cancel(vid)
        self._set(vid, CANCELLED, f"cancelled by {by}")
        return self.get(vid)

    def retry(self, vid: str, by: str = "") -> dict:
        v = self.get(vid)
        if not v:
            raise MessageError("not_found", "no such voice message", 404)
        if v["direction"] != "out" or v["state"] not in (FAILED, EXPIRED, CANCELLED, DELIVERY_UNKNOWN):
            raise MessageError("conflict", f"cannot retry in state {v['state']}", 409)
        self.db.update("voice", "id", vid, {"expires_at": time.time() + self.cfg.voice.ttl_s, "held": 0,
                                            "attempts": 0, "error": ""})
        self._set(vid, QUEUED, f"retry by {by}")
        self._wake.set()
        return self.get(vid)

    def release(self, vid: str | None = None) -> int:
        if vid:
            n = self.db.execute("UPDATE voice SET held=0 WHERE id=? AND held=1", (vid,)).rowcount
        else:
            n = self.db.execute("UPDATE voice SET held=0 WHERE held=1 AND state=?", (QUEUED,)).rowcount
        self._wake.set()
        return n

    # ---- pump -----------------------------------------------------------------------------------------------
    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="voice")

    async def stop(self) -> None:
        t, self._task = self._task, None
        await stop_task(t)

    async def _run(self) -> None:
        while True:
            await wait_event(self._wake, 1.0)
            self._wake.clear()
            try:
                await self.process()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                self.bus.publish("log", {"level": "error", "kind": "voice", "message": repr(e)})

    async def process(self) -> None:
        now = time.time()
        for r in self.db.all("SELECT id FROM voice WHERE state=? AND expires_at < ?", (QUEUED, now)):
            self._set(r["id"], EXPIRED, "time to live passed")
            self.counters["expired"] += 1
        v = self.db.one("SELECT * FROM voice WHERE direction='out' AND state=? AND held=0 ORDER BY created_at LIMIT 1",
                        (QUEUED,))
        if not v:
            return
        if not self.stations.tx_allowed(v["station_id"]):
            self._set(v["id"], FAILED, f"station_blocked: transmission to {v['station_id']} was disabled while this waited")
            return
        if v["codec_mode"] == IMBE_MODE:                          # never sent as something else
            why = self.hd_live()
            if why in HD_WAIT or not why and (why := self.hd_live_now()):
                self.db.update("voice", "id", v["id"], {"error": f"waiting: {why}"})
                return
            if why:
                self._set(v["id"], FAILED, f"codec_not_supported: HD LIVE cannot be sent here ({why})")
                return
        d = self.sched.check(channel=True)
        if d.allowed:
            # voice is never urgent: it leaves the reserved share of the budgets to urgent text messages
            ok, why = self.sched.gate.headroom(self.cfg.messaging.urgent_reserve)
            if not ok:
                d = type(d)(False, "budget_reserved", why)
        if not d.allowed:
            self.db.update("voice", "id", v["id"], {"error": f"waiting: {d.reason}"})
            return
        with open(v["c2_path"], "rb") as f:
            frames = f.read()
        self.db.update("voice", "id", v["id"], {"attempts": v["attempts"] + 1})
        self._set(v["id"], TRANSMITTING, "")
        try:
            res = await self.sched.submit(TxFrame("voice", self.cfg.gateway.callsign, v["station_id"],
                                                  voice_frames=frames, voice_mode=v["codec_mode"], ref=v["id"],
                                                  accepted_at=v.get("created_at") or 0.0),
                                          prio=4)
        except TxRefused as e:
            # the gate closed between the check and key-up: not an attempt (as for text messages)
            self.db.update("voice", "id", v["id"], {"attempts": v["attempts"]})
            self._set(v["id"], QUEUED, "")
            self.db.update("voice", "id", v["id"], {"error": f"waiting: {e.decision.reason}"})
            return
        except TxRejected as e:
            if e.code == "cancelled":
                cur = self.get(v["id"])
                if cur and cur["state"] == TRANSMITTING:
                    self._set(v["id"], CANCELLED, "cancelled before the radio transmitted anything of it")
                return
            # voice is not retried automatically (a long transmission; an operator decides)
            self.counters["failed"] += 1
            self._set(v["id"], FAILED, f"{e.code}: {e.detail}")
            return
        gaps = {"filled_units": res.filled} if res.filled else {}       # silence went out where the recording should have
        if res.ok:
            self.counters["sent"] += 1
            self._set(v["id"], TRANSMITTED, res.detail, {"transmitted": res.evidence,
                                                        "airtime_s": round(res.airtime_s, 2),
                                                        "simulated": res.simulated, **gaps})
        elif res.ambiguous:
            self._set(v["id"], DELIVERY_UNKNOWN, f"outcome unknown, part or all may have been transmitted: {res.detail}",
                      {"delivery_unknown": "transmission", **gaps})
        else:
            self.counters["failed"] += 1
            self._set(v["id"], FAILED, res.detail)

    def _set(self, vid: str, state: str, detail: str, evidence: dict | None = None) -> None:
        cur = self.db.one("SELECT state FROM voice WHERE id=?", (vid,))
        if cur is None:
            return
        if state != cur["state"] and state not in TRANSITIONS.get(cur["state"], set()):
            raise MessageError("bad_transition", f"voice {cur['state']} -> {state}", 500)
        f = {"state": state, "updated_at": time.time()}
        if state in (FAILED, CANCELLED, EXPIRED) or detail:
            f["error"] = detail if state in (FAILED, EXPIRED, DELIVERY_UNKNOWN) else ""
        if evidence:
            r = self.db.one("SELECT evidence FROM voice WHERE id=?", (vid,))
            ev = json.loads((r or {}).get("evidence") or "{}")
            ev.update(evidence)
            f["evidence"] = json.dumps(ev)
        self.db.update("voice", "id", vid, f)
        self.bus.publish("voice.state", {"id": vid, "state": state, "detail": detail, "voice": self.get(vid)})

    def get(self, vid: str) -> dict | None:
        r = self.db.one("SELECT * FROM voice WHERE id=?", (vid,))
        return _row(r) if r else None

    def list(self, station: str | None = None, direction: str | None = None, limit: int = 100) -> list[dict]:
        sql, args = "SELECT * FROM voice WHERE 1=1", []
        if station:
            sql += " AND station_id=?"
            args.append(station.upper())
        if direction in ("in", "out"):
            sql += " AND direction=?"
            args.append(direction)
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(max(1, min(limit, 500)))
        return [_row(r) for r in self.db.all(sql, tuple(args))]

    def queue_depth(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM voice WHERE direction='out' AND state IN (?,?)",
                                  (QUEUED, TRANSMITTING)))


def _imbe_problem() -> str:
    try:
        from m17link_hd import voice
        voice._mbe()
        return ""
    except ImportError:
        return "the HD package (hddata/) is not installed here"
    except (RuntimeError, AttributeError) as e:
        return str(e)[:200]


def _loss_view(ev: dict) -> dict | None:
    """One consistent loss summary for the API and the page (``None`` for a stream with no receiver metadata, e.g. our own TX).

    measured = frame numbers the receiver saw skipped; inferred = what the decoder guessed from the audio; lead = frames before the
    first one heard (a lower bound); tail_unknown = the end of the stream was never heard, so a lost tail cannot be counted.
    ``metadata_valid`` False means the receiver's counts were refused (implausible): measured is then None, never a made-up number."""
    st = ((ev.get("engine") or {}).get("stats")) or {}
    loss = st.get("loss")
    if not isinstance(loss, dict):
        return None
    return {"measured_frames": loss.get("measured"), "inferred_frames": loss.get("inferred"), "lead_missing_frames": loss.get("lead"),
            "tail_unknown": bool(loss.get("tail_unknown", True)), "metadata_valid": bool(st.get("rx_valid", False)),
            "clamped_frames": int(st.get("span_clamped") or 0), "untrusted_frames": int(st.get("untrusted") or 0),
            "basis": loss.get("basis")}


def _row(r: dict) -> dict:
    d = dict(r)
    d["peaks"] = json.loads(d.get("peaks") or "[]")
    d["evidence"] = json.loads(d.get("evidence") or "{}")
    d["held"] = bool(d["held"])
    d["simulated"] = bool(d["simulated"])
    m = d.get("codec_mode")
    d["codec"] = "imbe_4400" if m == IMBE_MODE else f"codec2_{m}" if m else None
    d["protocol"] = "hd_live" if m == IMBE_MODE else "m17_voice"
    d["dst"] = d["evidence"].get("dst") if d["direction"] == "in" else d["station_id"]
    d["loss"] = _loss_view(d["evidence"])
    d["has_audio"] = bool((d.get("ogg_path") and os.path.exists(d["ogg_path"])) or
                          (d.get("c2_path") and os.path.exists(d["c2_path"])))
    d.pop("ogg_path", None)
    d.pop("c2_path", None)
    return d
