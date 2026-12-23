# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""HD reception beside the standard M17 receiver: EXPERIMENTAL, off by default, RECEIVE ONLY, research use only (sdr/docs/HD_RECEPTION.md).

``HdMonitor`` turns one IQ stream into events; it never touches the M17 decoder. ``Overheard`` puts HD DATA transfers together from the bursts of any
station. It is a passive listener: it answers nothing, and it says nothing about delivery unless it hears the addressee's own COMPLETE.

Every event has mode "HD", experimental true and the source's label (LIVE, REPLAY, SYNTHETIC):
  HD_CALL_START, HD_CALL_END      an HD LIVE call: who, how many frames, how many lost
  HD_BURST                        one burst of a transfer, and how much of the object is known now
  HD_OBJECT                       state complete | duplicate | damaged | unchecked | too_large; what was in it is under "body"
  HD_INTERRUPTED                  have of total frames, and why nothing more is expected now; a later burst continues it
  HD_ANSWER, HD_CONTROL           what the stations say to each other
  HD_DELIVERY_EVIDENCE            the addressee was heard saying COMPLETE for a transfer heard here
  HD_REFUSED, HD_ERROR"""
from __future__ import annotations

import pathlib
import struct
import sys
import zlib
from collections import OrderedDict

from m17link import core

from .hd_rx import COMPLETE, NOT_SEEN, WINDOW, HdReceiver, frame_count

MAX_OBJECT = 65536                               # bytes, as the computers' receivers of HD DATA
MAX_PARTIAL, MAX_KNOWN, MAX_SEEN = 16, 256, 1024
IDLE_S, KEEP_S = 30.0, 3600.0                    # seconds of samples without news: reported as interrupted; forgotten
MAX_SAVED = 200                                  # files a run
REASONS = {1: "too large", 2: "busy", 3: "object check failed", 4: "not accepted"}
CONTROLS = {1: "query", 2: "cancel"}


def objects_module():
    """(hddata/m17link_hd/objects.py, "") or (None, why): it knows the object bodies, and is not needed for receiving."""
    here = pathlib.Path(__file__).resolve().parents[2] / "hddata"
    for retry in (True, False):
        try:
            from m17link_hd import objects
            return objects, ""
        except ImportError as e:
            if not retry or not (here / "m17link_hd/objects.py").exists():
                return None, f"object bodies are not decoded: the package m17link_hd (hddata/) cannot be imported ({e})"
            sys.path.append(str(here))
    return None, ""


def call(address: int) -> str:
    return core.addr_decode(address)[0] or f"{address:012X}"


class Overheard:
    """data, answer and control events of hd_rx -> events about whole objects. Bounded whatever comes in."""

    def __init__(self, save=None):
        self.objects, self.missing = objects_module()
        self.save = save                         # (name, bytes) -> file name, or None
        self.known: OrderedDict = OrderedDict()  # transfer key -> record, the least recently heard first
        self.seen: OrderedDict = OrderedDict()   # (source, object id, CRC-32) -> how often

    def _progress(self, r):
        return {**r["who"], "have": r["have"] if r["frames"] is None else len(r["frames"]), "total": r["total"]}

    def _open(self, r):
        return r["frames"] is not None

    def _broken_off(self, r, why):
        r["told"] = True
        return [{"event": "HD_INTERRUPTED", **self._progress(r), "why": why, "delivery": r["delivery"]}] if self._open(r) else []

    def _record(self, e, now, ev):
        key = (e["src"], e["dst"], e["session"], e["crc"], e["size"], e["mcs"])
        r = self.known.get(key)
        if r is None:
            who = {"src": call(e["src"]), "dst": call(e["dst"]), "hd_session": e["session"], "object_crc": f"{e['crc']:08x}", "size": e["size"], "rate": e["mcs"]}
            r = {"who": who, "total": frame_count(e["size"], e["mcs"]), "frames": {}, "have": 0, "told": False, "delivery": "not known", "heard": now, "repeats": 0}
            if e["size"] > MAX_OBJECT:
                r["frames"] = None
                ev.append({"event": "HD_OBJECT", "state": "too_large", **who, "why": f"more than {MAX_OBJECT} bytes: nothing is kept"})
            self.known[key] = r
            partial = [k for k, x in self.known.items() if self._open(x)]
            for k in partial[:-MAX_PARTIAL]:
                x = self.known.pop(k)
                ev += [] if x["told"] else self._broken_off(x, "too many unfinished transfers at once")
            while len(self.known) > MAX_KNOWN:
                x = self.known.popitem(last=False)[1]
                ev += [] if x["told"] else self._broken_off(x, "too many transfers")
        self.known.move_to_end(key)
        r["heard"] = now
        return r

    def data(self, e, now):
        ev: list = []
        r = self._record(e, now, ev)
        fresh = 0
        if self._open(r):
            for i, p in e["frames"].items():
                i += e["block"] * WINDOW
                fresh += i not in r["frames"]
                r["frames"].setdefault(i, p)
            r["told"] = False
        else:
            r["repeats"] += 1
        ev.append({"event": "HD_BURST", **self._progress(r), "block": e["block"], "frames_sent": e["sent"], "frames_ok": len(e["frames"]), "frames_new": fresh})
        if self._open(r) and len(r["frames"]) == r["total"]:
            ev.append({"event": "HD_OBJECT", **self._finish(e, r), "delivery": r["delivery"]})
        return ev

    def _finish(self, e, r):
        data = b"".join(r["frames"][i] for i in range(r["total"]))
        out = {"state": "damaged", **r["who"]}
        if len(data) != e["size"] or zlib.crc32(data) != e["crc"]:
            r["frames"] = {}                     # one frame passed its CRC-16 by chance: which one is not known, so all are collected again
            return {**out, "why": "all frames, but the object's CRC-32 does not hold"}
        r["frames"], r["have"] = None, r["total"]
        if len(data) < 10 or data[0] != 0xD1:
            return {**out, "why": "not an HD DATA object of version 1"}
        _, kind, oid, created = struct.unpack(">BBII", data[:10])
        out.update(object_id=oid, created=created or None)
        if self.objects is None:
            return {**out, "state": "unchecked", "kind": kind, "why": self.missing}
        try:
            o = self.objects.unpack(data)
            body = o.value()
        except ValueError as x:                  # ObjectError
            return {**out, "why": f"the object's own rules: {x}"}
        out["kind"] = o.kind_name
        key = (e["src"], oid, e["crc"])
        self.seen[key] = self.seen.pop(key, 0) + 1
        if len(self.seen) > MAX_SEEN:
            self.seen.popitem(last=False)
        if self.seen[key] > 1:
            return {**out, "state": "duplicate", "copies": self.seen[key]}
        content = body.pop("content", None)
        if self.save:
            if o.kind == self.objects.FILE:
                body["saved"] = [self.save(f"{e['crc']:08x}-{body['name']}", content)]
            elif o.kind == self.objects.VOICE:
                body["saved"] = self._voice(e, o.body)
        return {**out, "state": "complete", "body": body}

    def _voice(self, e, body):
        """The recording as received, and as WAV if this computer has the codec (never part of this repository)."""
        import io
        import wave
        out = [self.save(f"{e['crc']:08x}-voice.hdvoice", body)]
        v = self.objects.voice
        try:
            pcm = v.decode(v.Recording.unpack(body))
        except (v.CodecUnavailable, v.VoiceError):
            return out
        f = io.BytesIO()
        with wave.open(f, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(v.RATE)
            w.writeframes(pcm.astype("<i2").tobytes())
        return [*out, self.save(f"{e['crc']:08x}-voice.wav", f.getvalue())]

    def _of(self, e, src, dst):
        """The newest transfer heard here from src to dst that an answer or a question is about. Without a CRC-32 the session has to do."""
        return next((r for k, r in reversed(self.known.items()) if k[:3] == (src, dst, e["session"]) and e.get("crc", k[3]) == k[3]), None)

    def answer(self, e, now):
        who = {"src": call(e["src"]), "dst": call(e["dst"]), "hd_session": e["session"], "block": e["block"]}
        r = self._of(e, e["dst"], e["src"])
        if e["flags"] == COMPLETE:
            what = {"says": "complete", "object_crc": f"{e['crc']:08x}"}
        elif e["flags"] == NOT_SEEN:
            what = {"says": "not seen", "memory_s": e["memory_s"]}
        elif e["flags"]:
            what = {"says": "refused", "reason": REASONS.get(e["reason"], str(e["reason"]))}
        else:
            what = {"says": "frames received", "frames": len(e["got"])}
        ev = [{"event": "HD_ANSWER", **who, **what, "transfer_heard": r is not None}]
        if r is not None and e["flags"] == COMPLETE and r["delivery"] == "not known":
            r["delivery"] = "the addressee said COMPLETE"
            ev.append({"event": "HD_DELIVERY_EVIDENCE", **self._progress(r), "said_by": who["src"],
                       "note": "overheard; there is no proof of who sent it" + ("" if r["have"] else ", and the object is not complete here")})
        return ev

    def control(self, e, now):
        r = self._of(e, e["src"], e["dst"])
        op = CONTROLS.get(e["op"], str(e["op"]))
        ev = [{"event": "HD_CONTROL", "src": call(e["src"]), "dst": call(e["dst"]), "hd_session": e["session"], "op": op, "object_crc": f"{e['crc']:08x}",
               "transfer_heard": r is not None}]
        if r is not None and op == "cancel" and not r["told"]:
            ev += self._broken_off(r, "cancelled by the sender")
        return ev

    def tick(self, now):
        ev = []
        for k, r in list(self.known.items()):
            quiet = now - r["heard"]
            if quiet <= IDLE_S:
                break                            # the least recently heard are first
            if not r["told"]:
                ev += self._broken_off(r, f"nothing more for {IDLE_S:.0f} s")
            if quiet > KEEP_S:
                del self.known[k]
        return ev

    def close(self):
        return [x for r in self.known.values() if not r["told"] for x in self._broken_off(r, "reception ended")]


class HdMonitor:
    """IQ in, events out through on_event(dict). Nothing here can reach the Telegram bridge."""

    def __init__(self, rate: float, offset_hz: float, *, label: str, on_event, invert: bool = False, save_dir: str = ""):
        self.label, self.on_event, self.invert = label, on_event, invert
        self.dir, self.saved = pathlib.Path(save_dir) if save_dir else None, 0
        self.rx = HdReceiver(rate, offset_hz, data=True, invert=invert)
        self.over = Overheard(self._save if self.dir else None)
        self.t0 = 0.0                            # seconds of samples before this receiver was built
        self.count: dict = {}
        self.voice = None
        if self.over.missing:
            self._tell([{"event": "HD_ERROR", "error": self.over.missing, "receiving": True}])

    @property
    def now(self):
        return self.t0 + (self.rx.y0 + self.rx.y.size) / 48000

    def _save(self, name, data):
        if self.saved >= MAX_SAVED:
            return f"(not saved: {MAX_SAVED} files in this run)"
        from m17link.payloads import write_new
        self.saved += 1
        try:
            return write_new(self.dir, name, data).name
        except OSError as e:
            return f"(not saved: {e.strerror or type(e).__name__})"

    def _tell(self, events):
        for e in events:
            self.count[e["event"]] = self.count.get(e["event"], 0) + 1
            if e.get("state"):
                self.count[e["state"]] = self.count.get(e["state"], 0) + 1
            self.on_event({"mode": "HD", "experimental": True, "label": self.label, **e})

    def _take(self, events):
        for e in events:
            k = e["event"]
            if k == "voice":
                v = self.voice
                v["frames"] += 1
                v["lost"] += e["frames"] is None
                v["corrected_bits"] += e["corrected"] or 0
            elif k == "start":
                self.voice = {"src": call(e["src"]), "dst": call(e["dst"]), "codec": "imbe_4400", "late": e["late"]}
                self._tell([{"event": "HD_CALL_START", **self.voice}])
                self.voice.update(frames=0, lost=0, corrected_bits=0)
            elif k == "end":
                v, self.voice = self.voice, None
                self._tell([{"event": "HD_CALL_END", **v, "seconds": round(v["frames"] * .04, 2), "why": e["why"], "frames_sent": e.get("sent")}])
            elif k == "refused":
                self._tell([{"event": "HD_REFUSED", "why": e["why"]}])
            else:
                now = self.t0 + e["t"]
                self._tell(self.over.tick(now) + getattr(self.over, k)(e, now))

    def feed(self, z):
        self._take(self.rx.feed(z))
        self._tell(self.over.tick(self.now))

    def discontinuity(self):
        self._take(self.rx.reset())

    def retune(self, rate, offset_hz):
        new = HdReceiver(rate, offset_hz, data=True, invert=self.invert)
        self._take(self.rx.reset())
        self.t0, self.rx = self.now, new

    def close(self):
        self._take(self.rx.close())
        self._tell(self.over.close())

    def status(self):
        return {"experimental": True, "counts": dict(self.count), "unfinished": sum(1 for r in self.over.known.values() if r["frames"] is not None)}


def decode_recording(path, offset_hz: float | None = None, *, chunk=50_000, save_dir: str = "", on_event=None) -> dict:
    """HD events of a SigMF or raw recording; the label is the recording's (REPLAY or SYNTHETIC)."""
    from . import replay
    from .sources import FileSource
    src = FileSource(str(path))
    src.open()
    ev: list = []
    try:
        if offset_hz is None:
            offset_hz = float(replay._meta_of(path).get("global", {}).get("m17link:offset_hz", 0.0) or 0.0)
        m = HdMonitor(src.rate, offset_hz, label=src.label, on_event=on_event or ev.append, save_dir=save_dir)
        for b in replay.replay(path, source=src, chunk=chunk):
            if b.gap:
                m.discontinuity()
            m.feed(b.z)
        m.close()
    finally:
        src.close()
    return {"label": src.label, "rate_hz": src.rate, "offset_hz": offset_hz, "events": ev, **m.status()}
