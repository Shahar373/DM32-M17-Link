# SPDX-License-Identifier: MIT
"""HD DATA objects heard by an SDR, in the HD package's own store. RECEIVE ONLY: a listener. No station exists here, so nothing can be queued,
answered or acknowledged, and the sender never learns that an object was heard."""
from __future__ import annotations

import threading
import time

from m17link import bearer
from m17link_hd import objects
from m17link_hd.session import Session
from m17link_hd.store import Store


class _Listener:
    """What ``Session`` asks of a station."""

    class rx:
        answer = False
        stats = {"refused": 0, "bad_objects": 0, "repeated_objects": 0}

    def __init__(self, store):
        self.store, self.rx = store, _Listener.rx()
        self.rx.stats = dict(_Listener.rx.stats)
        self.stats = {"bursts": 0, "tx_air_s": 0.0}
        self.rx.accept = self._accept = lambda key, data: True

    def transfers(self): return []
    def receiving(self): return []
    def inbox(self): return self.store.inbox()


def keep(session, key: tuple, data: bytes) -> int | None:
    """Store one checked object -> its inbox id, or None: known already, refused, or not an object of this version."""
    try:
        o = objects.unpack(data)
        o.value()
    except ValueError:
        session.station.rx.stats["bad_objects"] += 1
        return None
    if session.store.inbox_full() or not session.station.rx.accept(key, data):
        session.station.rx.stats["refused"] += 1
        return None
    return session.store.deliver(key, o, data)


class AirSession(Session):
    backend, receive_only = "SDR", True

    def __init__(self, me: str, path, on_event, hd, simulated):
        self.me, self._hd, self._simulated = me.upper(), hd, simulated
        self._listeners, self._lock, self._wake = [on_event], threading.RLock(), threading.Condition()
        self._events, self._stop = [], False
        self.store = Store(path, time.time)
        self.station = _Listener(self.store)

    @property
    def simulated(self) -> bool:
        return self._simulated()

    @property
    def label(self) -> str:
        return "SYNTHETIC" if self.simulated else "LIVE"

    def heard(self, key, data: bytes) -> None:
        def store():
            i = keep(self, key, data)
            if i is not None:
                self._events.append(("received", {"id": i, "peer": bearer.decode_callsign(key[0])}))
        self._do(store)

    def snapshot(self) -> dict:
        hd = self._hd()
        d = super().snapshot()
        d["radio"] = {"state": "listening" if hd else "unsupported", "info": None}
        d["stats"] |= dict(hd.counters) if hd else {}
        return d

    def close(self) -> None:
        with self._lock:
            self._stop = True
            self.store.close()
