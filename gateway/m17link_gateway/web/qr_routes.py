# SPDX-License-Identifier: MIT
"""Quick reply profiles: /api/v1/qr/... Reading is for viewers; changing profiles and restoring need the admin role.
Nothing writes to a radio except POST /api/v1/qr/profiles/{id}/restore with confirm = true."""
from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..qr_profiles import ProfileError


class ProfileIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    replies: list[str] | None = None
    doc: dict | None = None
    limits: str = Field("standard", pattern="^(standard|extended)$")


class RestoreIn(BaseModel):
    confirm: bool
    expect_sha256: str = Field(..., min_length=64, max_length=64)
    radio_sha256: str | None = Field(None, max_length=64)


def add_qr_routes(app, gw, viewer, admin, ApiError) -> None:
    qr = gw.qr

    def run(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except KeyError:
            raise ApiError(404, "not_found", "no such profile") from None
        except ProfileError as e:
            raise ApiError(409 if "changed" in str(e) or "already" in str(e) else 422, "qr_refused", str(e)) from None

    @app.get("/api/v1/qr/profiles", tags=["quick replies"])
    def profiles(u: dict = Depends(viewer)):
        return {"items": qr.list()}

    @app.post("/api/v1/qr/profiles", tags=["quick replies"])
    def save(body: ProfileIn, u: dict = Depends(admin)):
        doc = body.doc if body.doc is not None else (body.replies or [])
        p, changed = run(qr.save, body.name, doc, body.limits, actor=f"api:{u['name']}")
        return {"profile": p, "changed": changed}

    @app.post("/api/v1/qr/import", tags=["quick replies"])
    def imp(text: str = Body(..., embed=True, max_length=20000), name: str | None = Body(None, embed=True),
            u: dict = Depends(admin)):
        p, changed = run(qr.import_text, text, name, f"api:{u['name']}")
        return {"profile": p, "changed": changed}

    @app.get("/api/v1/qr/profiles/{pid}/export", tags=["quick replies"])
    def export(pid: str, u: dict = Depends(viewer)):
        return Response(run(qr.export, pid), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="quick-replies-{pid[:8]}.json"'})

    @app.delete("/api/v1/qr/profiles/{pid}", tags=["quick replies"])
    def delete(pid: str, u: dict = Depends(admin)):
        run(qr.delete, pid, f"api:{u['name']}")
        return {"deleted": pid}

    @app.get("/api/v1/qr/radio", tags=["quick replies"])
    def radio(u: dict = Depends(viewer)):
        """Read the radio's quick replies (QR_GET). Read only."""
        return run(qr.read_radio)

    @app.post("/api/v1/qr/radio/save", tags=["quick replies"])
    def backup(name: str = Body(..., embed=True, max_length=64), u: dict = Depends(admin)):
        r = run(qr.read_radio)
        if not r["doc"]:
            raise ApiError(409, "qr_refused", "the radio has no quick replies to save")
        lim = "extended" if (r["limits"] or {}).get("max_bytes", 24) > 24 else "standard"
        p, changed = run(qr.save, name, r["doc"], lim, gw.core.cfg.gateway.callsign, f"api:{u['name']}")
        return {"profile": p, "changed": changed}

    @app.get("/api/v1/qr/profiles/{pid}/compare", tags=["quick replies"])
    def compare(pid: str, u: dict = Depends(viewer)):
        """The preview a restore needs: the profile, the radio's list and the difference. Writes nothing."""
        return run(qr.compare, pid)

    @app.post("/api/v1/qr/profiles/{pid}/restore", tags=["quick replies"])
    def restore(pid: str, body: RestoreIn, u: dict = Depends(admin)):
        if not body.confirm:
            raise ApiError(422, "confirm_required", "a restore needs confirm = true")
        return run(qr.restore, pid, expect_sha=body.expect_sha256, radio_sha=body.radio_sha256,
                   actor=f"api:{u['name']}")
