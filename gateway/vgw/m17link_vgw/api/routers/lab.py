# SPDX-License-Identifier: MIT
"""``/api/v1/lab``: the RF laboratory. The gateway's extension loader mounts it through
``build`` (docs/fp31/s4/EXTENSION_POINTS.md); ``create_router`` is the part without the gateway.

Reading needs ``viewer``; anything that changes state needs ``admin`` (which carries the CSRF check) and calls
``audit``. Nothing here can lead to RF."""
from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Callable, Literal, Optional

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ...lab.recorder import Recorder
from ...lab.service import LabService
from ...lab.store import LabError, LabStore


class NewExperiment(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    note: str = Field("", max_length=1000)
    mode_policy: Literal["fixed", "adaptive", "unknown"] = "unknown"
    with_pi: Optional[bool] = None
    checkpoint_km: Optional[float] = Field(None, ge=0, le=100)
    leg: Optional[Literal["outbound", "return"]] = None
    frequency_hz: Optional[float] = Field(None, gt=0)
    power_setting: Optional[str] = Field(None, max_length=40)
    antennas: Optional[str] = Field(None, max_length=200)
    environment: Optional[str] = Field(None, max_length=200)
    installation: Optional[str] = Field(None, max_length=200)
    mode: Optional[str] = Field(None, max_length=40)
    speed_profile: Optional[Literal["stationary", "walking", "urban", "highway", "unknown"]] = None
    clock_offset_s: Optional[float] = Field(None, ge=-3600, le=3600)
    radios: Optional[dict[Literal["A", "B"], dict[Literal["callsign", "firmware", "device_id"], str]]] = None


class Marker(BaseModel):
    note: str = Field(..., min_length=1, max_length=200)
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)


class Records(BaseModel):
    records: list[dict]


class Sheet(BaseModel):
    csv: str = Field(..., min_length=1, max_length=500_000)


class Retention(BaseModel):
    older_than_days: float = Field(..., ge=1, le=3650)
    apply: bool = False


class Demo(BaseModel):
    seed: int = Field(1, ge=0, le=10_000)
    policy: Literal["fixed", "m17_3200", "m17_1600", "adaptive"] = "fixed"


def create_router(service: LabService, *, viewer: Callable, admin: Callable, recorder: Optional[Recorder] = None,
                  audit: Callable[[dict, str, str], None] = lambda _u, _a, _d: None,
                  provider_info: Callable[[], list] = list,
                  spectrum: Optional[Callable[[], dict]] = None) -> APIRouter:
    r = APIRouter(prefix="/api/v1/lab")

    def call(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except LabError as e:
            return JSONResponse({"error": e.code, "detail": e.detail}, e.status)

    def view(fn, *a, **kw):
        """A read: encoded here, in the worker thread, so a large answer is not serialized on the gateway's event loop."""
        out = call(fn, *a, **kw)
        return JSONResponse(out) if isinstance(out, dict) else out

    @r.get("/experiments")
    def experiments(_=Depends(viewer)):
        return {"experiments": service.store.list(),
                "recording": recorder.experiment if recorder else None, "can_record": recorder is not None}

    @r.post("/experiments", status_code=201)
    def create(body: NewExperiment, u=Depends(admin)):
        meta = {k: v for k, v in body.model_dump().items() if v not in (None, "")}
        out = call(service.create, meta)
        audit(u, "lab.create", body.name)
        return out

    @r.delete("/experiments/{exp}")
    def delete(exp: str, u=Depends(admin)):
        if recorder and recorder.experiment == exp:
            return JSONResponse({"error": "recording", "detail": "stop the recording first"}, 409)
        out = call(service.store.delete, exp)
        audit(u, "lab.delete", exp)
        return out or {"deleted": exp}

    @r.post("/experiments/{exp}/record")
    def record(exp: str, on: bool = True, u=Depends(admin)):
        if recorder is None:
            return JSONResponse({"error": "no_recorder", "detail": "live recording is not available here"}, 409)
        if on:
            out = call(recorder.start, exp)
            if isinstance(out, JSONResponse):
                return out
        else:
            recorder.stop()
            call(service.store.end, exp, service.clock())
        audit(u, "lab.record" if on else "lab.stop", exp)
        return {"recording": recorder.experiment, "counters": recorder.counters}

    @r.post("/experiments/{exp}/markers", status_code=201)
    def marker(exp: str, body: Marker, u=Depends(admin)):
        pos = None if body.lat is None or body.lon is None else {"lat": body.lat, "lon": body.lon}
        out = call(service.marker, exp, body.note, position=pos)
        audit(u, "lab.marker", exp)
        return out

    @r.post("/experiments/{exp}/records")
    def ingest(exp: str, body: Records, u=Depends(admin)):
        out = call(service.ingest, exp, body.records)
        audit(u, "lab.import", exp)
        return out

    @r.post("/demo", status_code=201)
    def demo(body: Demo, u=Depends(admin)):
        out = call(service.demo, body.seed, body.policy)
        audit(u, "lab.demo", out["id"] if isinstance(out, dict) else "")
        return out

    @r.get("/experiments/{exp}/summary")
    def summary(exp: str, since: Optional[float] = None, until: Optional[float] = None, _=Depends(viewer)):
        return view(service.summary, exp, since, until)

    @r.get("/experiments/{exp}/series")
    def series(exp: str, metric: str, link: Literal["a_to_b", "b_to_a", "unknown"] = "a_to_b",
               direction: Literal["inbound", "outbound"] = "inbound", since: Optional[float] = None,
               until: Optional[float] = None, buckets: int = Query(300, ge=10, le=1000), _=Depends(viewer)):
        return view(service.series, exp, metric, link=link, direction=direction, since=since, until=until,
                    buckets=buckets)

    @r.get("/experiments/{exp}/events")
    def events(exp: str, since: Optional[float] = None, until: Optional[float] = None,
               limit: int = Query(500, ge=1, le=5000), _=Depends(viewer)):
        return view(service.events, exp, since=since, until=until, limit=limit)

    @r.get("/experiments/{exp}/map")
    def map_(exp: str, metric: str = "frame_loss", link: Literal["a_to_b", "b_to_a"] = "a_to_b",
             since: Optional[float] = None, until: Optional[float] = None,
             profile: Optional[Literal["stationary", "walking", "urban", "highway", "unknown"]] = None,
             max_uncertainty_m: Optional[float] = Query(None, ge=1, le=20_000),
             confidence: Optional[list[str]] = Query(None), _=Depends(viewer)):
        return view(service.map, exp, metric=metric, link=link, since=since, until=until, profile=profile,
                    max_uncertainty_m=max_uncertainty_m, confidence=confidence)

    @r.get("/experiments/{exp}/reconcile")
    def reconcile(exp: str, limit: int = Query(500, ge=1, le=5000), _=Depends(viewer)):
        return view(service.reconcile, exp, limit=limit)

    @r.post("/experiments/{exp}/sheet")
    def sheet(exp: str, body: Sheet, u=Depends(admin)):
        out = call(service.import_sheet, exp, body.csv)
        audit(u, "lab.sheet", exp)
        return out

    @r.get("/experiments/{exp}/report")
    def report_(exp: str, _=Depends(viewer)):
        return view(service.report, exp)

    @r.get("/experiments/{exp}/report.html")
    def report_html(exp: str, _=Depends(viewer)):
        out = call(service.report_html, exp)
        if isinstance(out, JSONResponse):
            return out
        safe = "".join(c for c in exp if c.isalnum() or c in "-_.")
        return Response(out, media_type="text/html; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="lab-{safe}.html"'})

    @r.get("/research")
    def research(_=Depends(viewer)):
        return view(service.research)

    @r.get("/storage")
    def storage(_=Depends(viewer)):
        return {**service.store.storage(), "recorder_stopped": recorder.stopped_reason if recorder else None}

    @r.post("/retention")
    def retention(body: Retention, u=Depends(admin)):
        out = call(service.store.purge, service.clock() - body.older_than_days * 86400, apply=body.apply)
        if body.apply:
            audit(u, "lab.retention", ",".join(out["experiments"])[:200])
        return out

    @r.get("/experiments/{exp}/ranges")
    def ranges(exp: str, _=Depends(viewer)):
        return view(service.ranges, exp)

    @r.get("/experiments/{exp}/replay")
    def replay(exp: str, after: Optional[float] = None, limit: int = Query(200, ge=1, le=2000), _=Depends(viewer)):
        return view(service.replay, exp, after=after, limit=limit)

    @r.get("/compare")
    def compare(exp: list[str] = Query(...), min_n: int = Query(30, ge=1), _=Depends(viewer)):
        return call(service.compare, exp, min_n=min_n)

    @r.get("/experiments/{exp}/export/preview")
    def export_preview(exp: str, include_positions: bool = False, since: Optional[float] = None,
                       until: Optional[float] = None, _=Depends(viewer)):
        return call(service.export_preview, exp, include_positions, since, until)

    @r.get("/experiments/{exp}/export")
    def export(exp: str, fmt: Literal["csv", "gpx"] = "csv", include_positions: bool = False,
               since: Optional[float] = None, until: Optional[float] = None, _=Depends(viewer)):
        out = call(service.export, exp, fmt, include_positions, since, until)
        if isinstance(out, JSONResponse):
            return out
        body, ctype = out
        n = service.export_preview(exp, include_positions, since, until)["coordinates_withheld"]
        safe = "".join(c for c in exp if c.isalnum() or c in "-_.")
        return Response(body, media_type=ctype,
                        headers={"Content-Disposition": f'attachment; filename="lab-{safe}.{fmt}"', "X-Location-Withheld": str(n)})

    @r.get("/providers")
    def providers(_=Depends(viewer)):
        return {"providers": provider_info()}

    @r.get("/spectrum")
    def spectrum_(_=Depends(viewer)):
        if spectrum is None:
            return {"available": False, "rows": []}
        return {"available": True, **spectrum()}

    @r.get("/plan")
    def plan(_=Depends(viewer)):
        return service.plan()

    return r


# ---- mounting by the gateway ------------------------------------------------------------------------------------------
NAME = "lab"
_live: dict = {}                       # id(ctx) -> (service, recorder)


def build(ctx) -> APIRouter:
    """A database of its own (``<data_dir>/lab.sqlite3``), so the gateway's storage is never migrated or filled by it."""
    gw, cfg = ctx.gw, ctx.cfg
    data = Path(cfg.gateway.data_dir)
    data.mkdir(parents=True, exist_ok=True)

    def allow_location(callsign: str) -> bool:
        st = gw.stations.get(callsign.upper()) if callsign else None
        return st is None or bool(st.get("allow_location", True))

    def own_position():
        p = gw.gwpos.current()
        return (p.lat, p.lon) if p.valid and p.source == "configured" else None

    store = LabStore(data / "lab.sqlite3", may_store_position=lambda c: gw.may_store_position(c.upper() if c else None))
    service = LabService(store, allow_location=allow_location, clock=time.time, research_dir=data / "research" / "s5",
                         may_show=lambda: gw.location_policy.local_display,
                         may_export=lambda: gw.location_policy.export_coordinates)
    recorder = Recorder(store, local="B", callsigns={"B": cfg.gateway.callsign}, gateway_position=own_position,
                        category="HARDWARE" if gw.backend.physical and not cfg.simulated else "SIMULATION", boot_id=uuid.uuid4().hex[:8])
    _live[id(ctx)] = (service, recorder)
    return create_router(service, viewer=ctx.viewer, admin=ctx.admin, recorder=recorder,
                         audit=lambda u, action, detail: ctx.audit(u, action, {"detail": detail}))


async def startup(ctx) -> None:
    pair = _live.get(id(ctx))
    if pair:
        ctx.gw.bus.listen(pair[1].on_event)


async def shutdown(ctx) -> None:
    pair = _live.pop(id(ctx), None)
    if pair:
        pair[1].close()
        pair[0].store.close()
