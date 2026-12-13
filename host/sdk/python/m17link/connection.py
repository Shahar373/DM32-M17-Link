# SPDX-License-Identifier: MIT
"""Shared radio connections (CR-007): several applications on one KISS link.

    hub = ConnectionHub()
    a = hub.acquire("COM5", "Conversations", lambda: SerialTransport("COM5"))
    b = hub.acquire("COM5", "DATA ONLY", lambda: SerialTransport("COM5"))
    ...                                   # a and b behave like KissClient instances
    a.close(); b.close()                  # the port closes when the last user leaves

Rules, all enforced here or in KissClient:

* one physical connection per target, one reader thread (KissClient's), no competing serial readers;
* each user has its own subscription: every received event reaches every user, nobody steals another's events;
* control requests are matched to answers by sequence number, so concurrent GET_STATUS calls cannot swap answers;
* transmitting needs the connection's TX lease (KissClient.tx): only one user keys the radio at a time, so a packet
  can never land in the middle of another user's stream (the firmware would count a protocol violation and stop it);
* close() releases only the caller's share; reconnection is KissClient's; a dead connection is replaced on the next
  acquire.

The exclusive port registry (m17link.ports) stays the default in Studio until shared operation is verified on
hardware.
"""
from __future__ import annotations

import threading
from typing import Callable

from .client import KissClient, Subscription


class SharedClient:
    """One user's view of a shared KissClient. Duck-types the KissClient API that the SDK's users call."""

    def __init__(self, hub: "ConnectionHub", target: str, owner: str, client: KissClient):
        self._hub, self.target, self.owner, self._c = hub, target, owner, client
        self._sub: Subscription | None = client.subscribe(name=owner)
        self.closed = False

    # events: this user's own queue
    def get_event(self, timeout: float | None = None):
        return self._sub.get_event(timeout) if self._sub else None

    def events(self, timeout: float | None = None, max_events: int | None = None):
        n = 0
        while max_events is None or n < max_events:
            ev = self.get_event(timeout)
            if ev is None:
                return
            n += 1
            yield ev

    # everything else goes to the shared client
    def __getattr__(self, name):
        return getattr(self._c, name)

    @property
    def shared(self) -> KissClient:
        return self._c

    def start(self) -> "SharedClient":
        return self                         # the hub started the connection

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        if self._sub is not None:
            self._sub.close()
            self._sub = None
        self._c.tx.release(self.owner)
        self._hub._release(self.target, self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class ConnectionHub:
    def __init__(self, client_kw: dict | None = None):
        self._lock = threading.Lock()
        self._conns: dict[str, tuple[KissClient, list[SharedClient]]] = {}
        self.client_kw = client_kw or {"reconnect_attempts": 3, "reconnect_backoff": 0.1}

    @staticmethod
    def _key(target: str) -> str:
        t = target.strip()
        return t.upper() if t.upper().startswith("COM") else t

    def acquire(self, target: str, owner: str, transport_factory: Callable[[], object]) -> SharedClient:
        key = self._key(target)
        with self._lock:
            entry = self._conns.get(key)
            if entry is not None:
                c, users = entry
                if c._thread is None or not c._thread.is_alive():
                    # the link died: users still holding views see a dead thread and re-acquire; start afresh
                    try:
                        c.close()
                    except Exception:  # noqa: BLE001
                        pass
                    entry = None
                elif any(u.owner == owner for u in users):
                    raise ValueError(f"{owner} already uses {target}")
            if entry is None:
                c = KissClient(transport_factory(), **self.client_kw)
                c.start()
                users = []
                self._conns[key] = (c, users)
            view = SharedClient(self, key, owner, c)
            users.append(view)
            return view

    def _release(self, key: str, view: SharedClient) -> None:
        with self._lock:
            entry = self._conns.get(key)
            if entry is None or entry[0] is not view.shared:
                return
            c, users = entry
            if view in users:
                users.remove(view)
            if not users:
                del self._conns[key]
                c.close()

    def users(self, target: str) -> list[str]:
        with self._lock:
            e = self._conns.get(self._key(target))
            return [u.owner for u in e[1]] if e else []

    def close_all(self) -> None:
        with self._lock:
            items = list(self._conns.values())
            self._conns.clear()
        for c, _ in items:
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass


HUB = ConnectionHub()
