# SPDX-License-Identifier: MIT
"""HTTP surface of `CpsService` under /api/v1/cps (C15: viewers read; every change needs `admin`, which in the
gateway also checks CSRF). FastAPI is imported only here; the gateway and Studio mount the same router."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import he
from .adapters import AdapterError
from .codeplug_wire import ReadError
from .edit import OpError
from .lease import LeaseError
from .model import DocumentError
from .revision import Conflict
from .service import CpsService

_STATUS = {"not_found": 404, "too_large": 413, "conflict": 409, "lease_busy": 409, "lease_refused": 409, "read_running": 409}


class Versioned(BaseModel):
    version: int


class OpBody(Versioned):
    op: str = Field(max_length=40)
    args: dict[str, Any] = {}


class SaveBody(Versioned):
    note: str = Field("", max_length=200)


class ImportBody(Versioned):
    format: str
    text: str
    apply: bool = False
    accept_errors: bool = False


class RestoreBody(Versioned):
    source: str = Field(max_length=200)


class CopyBody(Versioned):
    source: str
    names: list[str] | None = None
    include_contacts: bool = False
    apply: bool = False


class WriteBody(Versioned):
    device_id: str
    device_digest: str
    token: str


class LoadBody(Versioned):
    snapshot: str = Field(max_length=80)
    apply: bool = False


class NoteBody(BaseModel):
    note: str = Field("", max_length=200)


def build_router(service: CpsService, *, viewer, admin, audit=None) -> APIRouter:
    """`viewer` and `admin` are FastAPI dependencies returning {"name": ...}; `audit(user, action, detail)`."""
    router = APIRouter(prefix="/api/v1/cps")

    def note(u, action, detail=""):
        if audit:
            audit(u.get("name", "?"), f"config.{action}", detail)

    def call(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except (OpError, DocumentError, AdapterError, LeaseError, ReadError, Conflict) as e:
            code = e.code
            body = {"error": code, "detail": str(e)[:500], "message_he": he.message(code),
                    "params": getattr(e, "params", {})}
            return JSONResponse(body, _STATUS.get(code, 422))

    # plain `def` routes: file work and locks run in the worker pool, never on the event loop
    @router.get("/catalog")
    def catalog(_=Depends(viewer)):
        return service.catalog()

    @router.get("/targets")
    def targets(_=Depends(viewer)):
        return call(service.targets)

    @router.get("/targets/{t}/draft")
    def draft(t: str, _=Depends(viewer)):
        return call(service.draft, t)

    @router.get("/targets/{t}/history")
    def history(t: str, _=Depends(viewer)):
        return call(service.history, t)

    @router.get("/targets/{t}/diff")
    def difference(t: str, against: str = "head", _=Depends(viewer)):
        return call(service.diff, t, against)

    @router.get("/targets/{t}/export")
    def export(t: str, format: str = "json", _=Depends(viewer)):
        r = call(service.export_text, t, format)
        if isinstance(r, Response):
            return r
        text, name = r
        media = "text/csv; charset=utf-8" if format == "csv" else "application/json"
        return Response(text, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @router.get("/targets/{t}/backups")
    def backups(t: str, _=Depends(viewer)):
        return call(service.backups, t)

    @router.post("/targets/{t}/backups")
    def backup(t: str, body: NoteBody, u=Depends(admin)):
        note(u, "backup", t)
        return call(service.backup, t, body.note)

    @router.post("/targets/{t}/ops")
    def op(t: str, body: OpBody, u=Depends(admin)):
        note(u, "edit", f"{t} {body.op}")
        return call(service.apply, t, body.version, body.op, body.args)

    @router.post("/targets/{t}/undo")
    def undo(t: str, body: Versioned, _=Depends(admin)):
        return call(service.undo, t, body.version)

    @router.post("/targets/{t}/redo")
    def redo(t: str, body: Versioned, _=Depends(admin)):
        return call(service.redo, t, body.version)

    @router.post("/targets/{t}/save")
    def save(t: str, body: SaveBody, u=Depends(admin)):
        note(u, "save", t)
        return call(service.save, t, body.version, body.note)

    @router.post("/targets/{t}/discard")
    def discard(t: str, body: Versioned, u=Depends(admin)):
        note(u, "discard", t)
        return call(service.discard, t, body.version)

    @router.post("/targets/{t}/import")
    def import_(t: str, body: ImportBody, u=Depends(admin)):
        note(u, "import", f"{t} apply={body.apply}")
        return call(service.import_text, t, body.version, body.format, body.text, apply=body.apply,
                    accept_errors=body.accept_errors)

    @router.post("/targets/{t}/restore")
    def restore(t: str, body: RestoreBody, u=Depends(admin)):
        note(u, "restore", t)
        return call(service.restore, t, body.version, body.source)

    @router.post("/targets/{t}/copy")
    def copy(t: str, body: CopyBody, u=Depends(admin)):
        note(u, "copy", f"{body.source} -> {t} apply={body.apply}")
        return call(service.copy_from, t, body.version, body.source, names=body.names,
                    include_contacts=body.include_contacts, apply=body.apply)

    @router.post("/targets/{t}/read")
    def read(t: str, body: Versioned, u=Depends(admin)):
        note(u, "read", t)
        return call(service.read_radio, t, body.version)

    @router.post("/targets/{t}/write-preview")
    def preview(t: str, u=Depends(admin)):
        return call(service.write_preview, t, u.get("name", "?"))

    @router.post("/targets/{t}/write")
    def write(t: str, body: WriteBody, u=Depends(admin)):
        r = call(service.write, t, body.version, device_id=body.device_id, device_digest=body.device_digest,
                 token=body.token, operator=u.get("name", "?"))
        note(u, "write", f"{t} {r.get('outcome') if isinstance(r, dict) else 'error'}")
        return r

    # ---- the stored configuration, read only: there is no route that writes it -------------------------------------
    @router.get("/targets/{t}/codeplug")
    def codeplug(t: str, _=Depends(viewer)):
        return call(service.codeplug_status, t)

    @router.post("/targets/{t}/codeplug/read")
    def codeplug_read(t: str, u=Depends(admin)):
        note(u, "codeplug_read", t)
        return call(service.codeplug_read, t)

    @router.post("/targets/{t}/codeplug/cancel")
    def codeplug_cancel(t: str, _=Depends(admin)):
        return call(service.codeplug_cancel, t)

    @router.get("/targets/{t}/codeplug/compare")
    def codeplug_compare(t: str, old: str, new: str, _=Depends(viewer)):
        return call(service.codeplug_compare, t, old, new)

    @router.get("/targets/{t}/codeplug/snapshots/{snapshot}")
    def codeplug_snapshot(t: str, snapshot: str, _=Depends(viewer)):
        return call(service.codeplug_snapshot, t, snapshot)

    @router.get("/targets/{t}/codeplug/snapshots/{snapshot}/export")
    def codeplug_export(t: str, snapshot: str, _=Depends(admin)):
        r = call(service.codeplug_export, t, snapshot)
        if isinstance(r, Response):
            return r
        text, name = r
        note(_, "codeplug_export", t)
        return Response(text, media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @router.post("/targets/{t}/codeplug/load")
    def codeplug_load(t: str, body: LoadBody, u=Depends(admin)):
        note(u, "codeplug_load", f"{t} apply={body.apply}")
        return call(service.codeplug_load, t, body.version, body.snapshot, apply=body.apply)

    return router
