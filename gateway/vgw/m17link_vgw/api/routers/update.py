# SPDX-License-Identifier: MIT
"""/api/v1/update: Web-triggered USB update of radio B (FP3.1, S1).

The gateway finds this module and mounts it through :func:`build` (S4's extension point). The dependencies are the application's own, so login, roles and the CSRF header are exactly those of every other route.
There is no upload: a package reaches the Pi through the updater's inbox folder, outside the web server. Writing needs
two separate acts of an administrator, approving the version and starting it, each naming the radio and the last 8
digits of the SHA-256."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ...update import NotInstalled, client as default_client

HEX64 = r"^[0-9a-f]{64}$"
ID = r"^[0-9A-Za-z._:-]{1,64}$"


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Authorize(_Body):
    device_id: str = Field(pattern=ID)
    sha256: str = Field(pattern=HEX64)
    confirm: str = Field(max_length=16)


class Start(_Body):
    kind: str = Field(pattern=r"^(update|recover|check|identify|config_backup)$")
    device_id: str = Field(pattern=ID)
    sha256: str | None = Field(default=None, pattern=r"^([0-9a-f]{64}|saved)$")    # "saved": the unknown program kept
    confirm: str | None = Field(default=None, max_length=16)


class Restarted(_Body):
    ok: bool = True


class GiveBack(_Body):
    device_id: str = Field(pattern=ID)


NAME = "update"                                  # what the web feature asks for (GET /api/v1/features)


def build(ctx) -> APIRouter:
    """The gateway mounts this by itself (docs/fp31/s4/EXTENSION_POINTS.md)."""
    return build_router(ctx.viewer, ctx.admin, lambda u, text: ctx.audit(u, text))


def build_router(viewer, admin, log=None, client=default_client) -> APIRouter:
    router = APIRouter(prefix="/api/v1/update", tags=["update"])

    def audit(u, text):
        if log:
            log(u, text)

    def send(action, **fields):
        try:
            out = client().request(action, **fields)
        except NotInstalled as e:
            raise HTTPException(503, {"error": "updater_not_installed", "detail": str(e)}) from None
        except Exception as e:      # UpdateError of the updater package, which may not be importable here
            if not hasattr(e, "as_dict"):
                raise
            raise HTTPException(503, {"error": e.code, **e.as_dict()}) from None
        if out.get("ok") is False:
            # the application's error shape: ``detail`` is what a person reads; the technical text stays beside it
            err = out["error"]
            raise HTTPException(409, {"error": err["code"], **err, "detail": out.get("error_he") or err["detail"],
                                      "technical": err["detail"]})
        return out

    @router.get("/status")
    def status(_=Depends(viewer)):
        try:
            s = client().status()
        except NotInstalled:
            return {"installed": False, "online": False}
        return {"installed": True, **s}

    # plain functions: FastAPI runs them in its thread pool, so waiting for the service does not stall the gateway
    @router.post("/authorize")
    def authorize(body: Authorize, u=Depends(admin)):
        out = send("authorize", **body.model_dump())
        audit(u, f"update: approved {body.sha256[:8]} for {body.device_id}")
        return out

    @router.post("/jobs")
    def start(body: Start, u=Depends(admin)):
        audit(u, f"update: asked for {body.kind} of {body.device_id} {(body.sha256 or '')[:8]}".rstrip())
        return send("start", **body.model_dump())

    @router.post("/jobs/{job_id}/cancel")
    def cancel(job_id: str, u=Depends(admin)):
        audit(u, f"update: asked to cancel {job_id[:40]}")
        return send("cancel", job_id=job_id[:64])

    @router.post("/give-back")
    def give_back(body: GiveBack, u=Depends(admin)):
        audit(u, f"update: asked to return the cable of radio {body.device_id} to the gateway")
        return send("give_back", **body.model_dump())

    @router.post("/jobs/{job_id}/radio-off")
    def radio_off(job_id: str, body: Restarted, u=Depends(admin)):
        audit(u, f"update: radio {'confirmed off' if body.ok else 'not off'} for {job_id[:40]}")
        return send("radio_off", job_id=job_id[:64], ok=body.ok)

    @router.post("/jobs/{job_id}/restarted")
    def restarted(job_id: str, body: Restarted, u=Depends(admin)):
        return send("restarted", job_id=job_id[:64], ok=body.ok)

    return router
