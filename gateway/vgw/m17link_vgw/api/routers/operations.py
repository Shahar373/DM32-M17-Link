# SPDX-License-Identifier: MIT
"""``GET /api/v1/operations``: the operator's view (core/operations.py). Read only."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ...core import operations


def build(ctx) -> APIRouter:
    r = APIRouter(prefix="/api/v1/operations")

    @r.get("")
    async def state(_=Depends(ctx.viewer)):
        return operations.snapshot(ctx.gw)

    return r
