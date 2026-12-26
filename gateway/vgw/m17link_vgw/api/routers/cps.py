# SPDX-License-Identifier: MIT
"""Web CPS routes (/api/v1/cps). The logic is `m17link.domain`; this only binds it to the gateway.

Session 4's gateway finds this module and calls `build(ctx)` (docs/fp31/s4/EXTENSION_POINTS.md). The gateway's radio
is never touched: the adapters have no read or write protocol, and a simulated radio is a file."""
from __future__ import annotations

import os

from m17link.domain.service import CpsService
from m17link.domain.webapi import build_router

NAME = "cps"


def create(data_dir: str, *, viewer, admin, audit=None, simulated: bool = False):
    service = CpsService(os.path.join(data_dir, "cps"), simulated=simulated)
    return build_router(service, viewer=viewer, admin=admin, audit=audit)


def build(ctx):
    return create(ctx.cfg.gateway.data_dir, viewer=ctx.viewer, admin=ctx.admin,
                  audit=lambda name, action, detail: ctx.audit({"name": name}, action, {"detail": detail}))
