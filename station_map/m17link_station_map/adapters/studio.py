# SPDX-License-Identifier: MIT
"""Adapter interface for embedding the Station Map in the native Windows M17Link Studio (PySide6).

This module has no Qt dependency. Studio (Session 1) would:

1. Start the map in a background thread with :class:`EmbeddedStationMap` (loopback only, its own data folder).
2. Show ``embedded.url`` in a ``QWebEngineView`` tab (``?embed=1`` hides the top bar's application name).
3. Push location events with :meth:`EmbeddedStationMap.push` from its messenger ``station`` signal (which today
   carries ``Contact.lat/lon`` and, since Phase 16D, ``Contact.loc_heard``): use :func:`from_contact`, which returns
   ``None`` unless a location report was received, and dates the event by that report, never by the latest signal.

Nothing here changes Studio's code: this is the contract Session 1 can adopt later.
"""
from __future__ import annotations

import threading
import time

from ..model import SCHEMA_VERSION
from ..timeutil import iso, now

SOURCE = "studio"


def contact_event(callsign: str, lat: float | None, lon: float | None, *, received_time: float | None = None,
                  channel: str | None = None, receiver_id: str | None = "studio-tnc") -> dict:
    """An event from Studio's contact update. Studio's contact has no fix time and no validity flag: a position is
    present only if the radio decoded a VD location, which the sender transmits only with sharing on."""
    has = lat is not None and lon is not None
    return {"schema_version": SCHEMA_VERSION, "source": SOURCE, "callsign": callsign, "latitude": lat,
            "longitude": lon, "fix_valid": True if has else None, "fix_time_utc": None,
            "received_time_utc": iso(received_time if received_time is not None else now()),
            "receiver_id": receiver_id, "channel": channel, "protocol": "m17-vd-location-v1", "simulation": False,
            "consent_state": "shared" if has else "unknown"}


def from_contact(contact, *, channel: str | None = None, receiver_id: str | None = "studio-tnc") -> dict | None:
    """Phase 16D: the event for an SDK ``m17link.messenger.Contact``. Its ``loc_heard`` is the time the VD location
    report arrived; without one (a battery or status report only) there is no position event, and a later battery
    report never makes an old position look fresh."""
    t = getattr(contact, "loc_heard", None)
    if t is None or contact.lat is None or contact.lon is None:
        return None
    return contact_event(contact.callsign, contact.lat, contact.lon, received_time=t, channel=channel,
                         receiver_id=receiver_id)


class EmbeddedStationMap:
    def __init__(self, data_dir: str, port: int = 8418, allowed_sources: tuple[str, ...] = (SOURCE,)):
        from .. import config as cfgmod
        self.cfg = cfgmod.load(overrides={"data_dir": data_dir, "port": port, "host": "127.0.0.1"})
        self.cfg.allowed_sources = sorted(set(self.cfg.allowed_sources) | set(allowed_sources))
        self.url = f"http://127.0.0.1:{port}/?embed=1"
        self._server = None
        self._thread: threading.Thread | None = None
        self.app = None

    def start(self, timeout: float = 10.0) -> str:
        import uvicorn

        from ..server import create_app
        self.app = create_app(self.cfg)
        self._server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.cfg.port,
                                                     log_level="warning", lifespan="on"))
        self._thread = threading.Thread(target=self._server.run, name="station-map", daemon=True)
        self._thread.start()
        t0 = time.time()
        while not self._server.started and time.time() - t0 < timeout:
            time.sleep(0.05)
        if not self._server.started:
            raise RuntimeError("the station map did not start")
        return self.url

    def push(self, events: list[dict]):
        assert self.app is not None, "start() first"
        return self.app.state.engine.ingest_many(events, "studio")

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=10)
