# SPDX-License-Identifier: MIT
"""The radio's serial port lease (``fp31.lease`` v1; core/radio_lease.py). Errors are ``{"error": code, "detail": text}``:
``no_serial_radio``, ``lease_busy``, ``port_busy``, ``stale_lease``, ``lease_used``, ``stop_unconfirmed``,
``tx_active``, ``cancelled``, ``resume_failed``, ``close_failed``."""
from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ...core.radio_lease import CLAIM_DEFAULT_S, CLAIM_MAX_S, LeaseError


class ReleaseBody(BaseModel):
    owner: Literal["updater", "cps", "studio", "diagnostics", "manual"]
    purpose: str = Field("", max_length=100)
    claim_within_s: float = Field(CLAIM_DEFAULT_S, ge=1, le=CLAIM_MAX_S)
    resume_if_unclaimed: bool = False


class GenerationBody(BaseModel):
    generation: int = Field(..., ge=0)


def build(ctx) -> APIRouter:
    r = APIRouter(prefix="/api/v1/radio/lease")
    lease = ctx.gw.lease

    def fail(e: LeaseError):
        return HTTPException(e.status, {"error": e.code, "detail": e.detail})

    @r.get("")
    async def state(_=Depends(ctx.viewer)):
        return lease.snapshot()

    @r.post("/release")
    async def release(body: ReleaseBody, request: Request, u=Depends(ctx.admin)):
        ctx.audit(u, "radio lease release", body.model_dump())
        gone = False
        task = asyncio.create_task(lease.release(body.owner, body.purpose, by=u["name"], claim_within_s=body.claim_within_s,
                                                 resume_if_unclaimed=body.resume_if_unclaimed, abandoned=lambda: gone))
        # the hand-over is a task of its own: a client that goes away never leaves it half done, only abandoned
        while not task.done():
            await asyncio.wait({task}, timeout=0.2)
            gone = gone or (not task.done() and await request.is_disconnected())
        try:
            return task.result()
        except LeaseError as e:
            raise fail(e) from None

    @r.post("/resume")
    async def resume(body: GenerationBody, u=Depends(ctx.admin)):
        ctx.audit(u, "radio lease resume", body.model_dump())
        try:
            return await asyncio.shield(lease.resume(body.generation, by=u["name"]))
        except LeaseError as e:
            raise fail(e) from None

    @r.post("/cancel")
    async def cancel(body: GenerationBody, u=Depends(ctx.admin)):
        ctx.audit(u, "radio lease cancel", body.model_dump())
        try:
            return await asyncio.shield(lease.cancel(body.generation, by=u["name"]))
        except LeaseError as e:
            raise fail(e) from None

    return r
