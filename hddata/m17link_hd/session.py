# SPDX-License-Identifier: MIT
"""HD DATA for a user interface. Session: what both kinds share. SimSession: this station and one simulated partner, in a thread, SIMULATION.
The other kind, receive only over a radio's raw frames, is rxsession.RxSession.

    s = SimSession("N0CALL", partner="N0CALL-2", link="weak", speed=1)
    s.send_text("hello"); s.snapshot(); s.close()

speed: how many simulated seconds pass per second; None = as fast as this computer can."""
from __future__ import annotations

import threading
import time

from m17link import bearer

from . import objects, sim, voice
from .store import Store


class Session:
    """me, station, store, _lock, _events and _listeners come from the subclass."""
    backend, receive_only = "", False

    @staticmethod
    def _named(i):
        return i | ({"peer": bearer.decode_callsign(i["peer"])} if isinstance(i.get("peer"), int) else {})

    def on_event(self, call):
        """call(kind, info) from the session's thread or the caller's."""
        self._listeners.append(call)

    def _flush(self):
        with self._lock:
            ev, self._events = self._events, []
        for k, i in ev:
            for call in self._listeners:
                call(k, i)

    def _do(self, call):
        with self._lock:
            if self._stop:
                raise RuntimeError("the HD DATA session is closed")
            r = call()
        self._flush()
        with self._wake:
            self._wake.notify_all()
        return r

    def delete_received(self, i): return self._do(lambda: self.store.inbox_delete(i))

    def transfers(self):
        with self._lock:
            return [self._named(t) for t in self.station.transfers()]

    def received(self):
        with self._lock:
            rows = self.station.inbox()
        out = []
        for r in rows:
            o = objects.unpack(r["data"])
            v = o.value()
            v.pop("content", None)
            out.append({"id": r["id"], "object_id": o.object_id, "from": bearer.decode_callsign(r["src"]), "kind": o.kind_name, "bytes": len(r["data"]),
                        "created": o.created, "received": r["received"], "copies": r["copies"], "value": v})
        return out

    def received_object(self, i) -> objects.Object:
        with self._lock:
            return next((objects.unpack(r["data"]) for r in self.station.inbox() if r["id"] == i), None)

    def snapshot(self) -> dict:
        with self._lock:
            rx = self.station.rx
            return {"backend": self.backend, "label": self.label, "me": self.me, "receive_only": self.receive_only, "receipts": rx.answer,
                    "transfers": self.transfers(), "receiving": [self._named(p) for p in self.station.receiving()], "received": self.received(),
                    "stats": self.station.stats | {k: rx.stats[k] for k in ("refused", "bad_objects", "repeated_objects")}}


class SimSession(Session):
    backend, label = "simulation", "SIMULATION"

    def __init__(self, me: str, partner: str = "N0CALL-2", link: str = "strong", speed: float | None = 1.0, path=":memory:", permit=None, note_tx=None,
                 on_event=None, answer=True, partner_replies=True, seed=1):
        self.me, self.partner = me.upper(), partner.upper()
        self.link, self.speed, self.replies = link, speed, partner_replies
        self._listeners = [on_event] if on_event else []
        self._lock, self._wake = threading.RLock(), threading.Condition()
        self._events, self._stop = [], False
        self.world = sim.World(link, seed)
        a, b = bearer.encode_callsign(self.me), bearer.encode_callsign(self.partner)
        self.store = Store(path, time.time)
        self.station = self.world.station(a, self.store, permit=permit, answer=answer, on_event=lambda k, i: self._events.append((k, self._named(i))))
        self.note_tx, self._noted = note_tx, 0.0
        self.remote = self.world.station(b, Store(":memory:", time.time), on_event=self._remote_event)
        self._t0, self._v0 = time.monotonic(), self.world.now
        self._thread = threading.Thread(target=self._run, name="hddata-sim", daemon=True)
        self._thread.start()

    def _remote_event(self, kind, info):
        """The partner answers each text, so that receiving can be seen too."""
        if kind == "received" and self.replies and info["kind"] == "text":
            o = next(objects.unpack(r["data"]) for r in self.remote.inbox() if r["id"] == info["id"])
            t = o.value()["text"]
            self.remote.send(info["peer"], objects.text(f"[simulated reply] {t[:200]}", int(time.time())))

    # ---- the thread -----------------------------------------------------------------------------------------------------
    def _run(self):
        while not self._stop:
            with self._lock:
                if self.speed is None:
                    nxt = self.world.q[0][0] if self.world.q else None
                    if nxt is not None:
                        nxt = self.world.run(nxt + .5)
                    wait = 0 if nxt is not None else 1.0
                else:
                    v = self._v0 + (time.monotonic() - self._t0) * self.speed
                    nxt = self.world.run(v)
                    wait = 1.0 if nxt is None else min(1.0, max(0.0, (nxt - v) / self.speed))
                self._note()
            self._flush()
            if wait and not self._stop:
                with self._wake:
                    self._wake.wait(wait)

    def _note(self):
        air = self.station.stats["tx_air_s"]
        if self.note_tx and air > self._noted:
            self.note_tx(air - self._noted)
            self._noted = air

    # ---- the operator's actions -----------------------------------------------------------------------------------------
    def send(self, obj: objects.Object, to: str | None = None, mcs: int | None = None) -> int:
        peer = bearer.encode_callsign((to or self.partner).upper())
        return self._do(lambda: self.station.send(peer, obj, mcs))

    def send_text(self, text, **k):
        return self.send(objects.text(text, int(time.time())), **k)

    def send_file(self, name, content, **k):
        return self.send(objects.file(name, content, int(time.time())), **k)

    def send_voice(self, pcm, codec="imbe_4400", synthetic=False, **k):
        return self.send(objects.voice_message(voice.encode(pcm, codec, synthetic), int(time.time())), **k)

    def cancel(self, i): self._do(lambda: self.station.cancel(i))
    def resume(self, i): self._do(lambda: self.station.resume(i))
    def release(self, i): self._do(lambda: self.station.release(i))
    def send_again(self, i, mcs=None): return self._do(lambda: self.station.send_again(i, mcs))

    def partner_sends(self, obj: objects.Object) -> int:
        """The simulated partner sends us something."""
        return self._do(lambda: self.remote.send(self.station.me, obj))

    def set_link(self, name: str | None):
        """strong, medium, weak or fading; None = nothing gets through; "refusing" = a strong path to a partner that takes nothing."""
        def f():
            self.remote.rx.accept = (lambda key, data: False) if name == "refusing" else self.remote._accept
            self.world.default = sim.Trace(-99.0) if name is None else sim.Trace(*sim.LINKS["strong" if name == "refusing" else name], seed=1)
            self.link = name or "off"
        self._do(f)

    def snapshot(self) -> dict:
        with self._lock:
            return super().snapshot() | {"partner": self.partner, "link": self.link, "speed": self.speed, "links": [*sim.LINKS]}

    def close(self):
        self._stop = True
        with self._wake:
            self._wake.notify_all()
        self._thread.join(5)
        with self._lock:
            self.station.stop()
            self.world.remove(self.station)
            self.store.close()
            self.remote.store.close()
