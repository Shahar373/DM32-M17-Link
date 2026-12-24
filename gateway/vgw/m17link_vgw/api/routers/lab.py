# SPDX-License-Identifier: MIT
"""``/api/v1/lab``: the RF laboratory. S4 mounts it (docs/fp31/s6/requests/001-mount-lab.md).

Reading needs ``viewer``; anything that changes state needs ``admin`` (which carries the CSRF check) and calls
``audit``. Nothing here can lead to RF."""
from __future__ import annotations

from typing import Callable, Literal, Optional

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ...lab.recorder import Recorder
from ...lab.service import LabService
from ...lab.store import LabError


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


class Marker(BaseModel):
    note: str = Field(..., min_length=1, max_length=200)
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)


class Records(BaseModel):
    records: list[dict]


class Demo(BaseModel):
    seed: int = Field(1, ge=0, le=10_000)
    policy: Literal["fixed", "adaptive"] = "fixed"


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
        return call(service.summary, exp, since, until)

    @r.get("/experiments/{exp}/series")
    def series(exp: str, metric: str, link: Literal["a_to_b", "b_to_a", "unknown"] = "a_to_b",
               direction: Literal["inbound", "outbound"] = "inbound", since: Optional[float] = None,
               until: Optional[float] = None, buckets: int = Query(300, ge=10, le=1000), _=Depends(viewer)):
        return call(service.series, exp, metric, link=link, direction=direction, since=since, until=until,
                    buckets=buckets)

    @r.get("/experiments/{exp}/events")
    def events(exp: str, since: Optional[float] = None, until: Optional[float] = None,
               limit: int = Query(500, ge=1, le=5000), _=Depends(viewer)):
        return call(service.events, exp, since=since, until=until, limit=limit)

    @r.get("/experiments/{exp}/map")
    def map_(exp: str, metric: str = "frame_loss", link: Literal["a_to_b", "b_to_a"] = "a_to_b",
             since: Optional[float] = None, until: Optional[float] = None, _=Depends(viewer)):
        return call(service.map, exp, metric=metric, link=link, since=since, until=until)

    @r.get("/experiments/{exp}/ranges")
    def ranges(exp: str, _=Depends(viewer)):
        return call(service.ranges, exp)

    @r.get("/experiments/{exp}/replay")
    def replay(exp: str, after: Optional[float] = None, limit: int = Query(200, ge=1, le=2000), _=Depends(viewer)):
        return call(service.replay, exp, after=after, limit=limit)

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
        safe = "".join(c for c in exp if c.isalnum() or c in "-_.")
        return Response(body, media_type=ctype,
                        headers={"Content-Disposition": f'attachment; filename="lab-{safe}.{fmt}"'})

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
