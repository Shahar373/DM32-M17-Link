# SPDX-License-Identifier: MIT
"""Wiring for feature modules that export a router factory instead of ``build(ctx)`` (see ext.py): the firmware updater
(S1), the CPS (S2) and the RF laboratory with its offline-map status (S6). An adapter runs only when its module is part of the
build, and imports the feature's own packages only then."""
from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace


def update(mod):
    """The updater does the flashing in its own process; this router only passes requests to it."""
    return SimpleNamespace(NAME="update", build=lambda ctx: mod.build_router(ctx.viewer, ctx.admin, ctx.gw.log))


def lab(mod):
    """The laboratory only listens to the event bus. It keeps its own database, ``<data>/lab.sqlite3``."""
    open_: list = []

    def build(ctx):
        from ..lab import LabService, LabStore
        from ..lab.recorder import Recorder

        gw, cfg = ctx.gw, ctx.cfg

        def allow_location(callsign: str) -> bool:
            st = gw.stations.get(callsign) if callsign else None
            return not (st and not st["allow_location"])

        calls = {"B": cfg.gateway.callsign}
        if cfg.field.station:
            calls["A"] = cfg.field.station
        at = (cfg.gateway.latitude, cfg.gateway.longitude)
        simulated = getattr(gw.backend, "device_simulated", False) or gw.backend.kind == "simulator"
        store = LabStore(Path(cfg.gateway.data_dir) / "lab.sqlite3")
        service = LabService(store, allow_location=allow_location)
        recorder = Recorder(store, local="B", callsigns=calls, category="SIMULATION" if simulated else "HOST",
                            gateway_position=None if None in at else at, boot_id=uuid.uuid4().hex[:12])
        router = mod.create_router(service, viewer=ctx.viewer, admin=ctx.admin, recorder=recorder,
                                   audit=lambda u, action, detail: ctx.audit(u, action, {"detail": detail}))
        gw.bus.listen(recorder.on_event)
        open_[:] = [(recorder, store)]
        return router

    async def shutdown(ctx):
        for recorder, store in open_:
            recorder.stop()
            store.close()

    return SimpleNamespace(NAME="lab", build=build, shutdown=shutdown)


def maps(mod):
    def build(ctx):
        from . import _maps

        reg = _maps(ctx.cfg)
        return mod.create_router(reg.list if reg else list, viewer=ctx.viewer)

    return SimpleNamespace(NAME="maps", build=build)


def cps(mod):
    """Files under ``<data>/cps``. The gateway's radio is never read or written: no ``simulated`` in production."""
    def build(ctx):
        return mod.create(ctx.cfg.gateway.data_dir, viewer=ctx.viewer, admin=ctx.admin,
                          audit=lambda who, action, detail: ctx.audit({"name": who}, action, {"detail": detail}))

    return SimpleNamespace(NAME="cps", build=build)


ADAPTERS = {"update": update, "lab": lab, "maps": maps, "cps": cps}
