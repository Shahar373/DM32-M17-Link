# SPDX-License-Identifier: MIT
"""Web CPS routes (/api/v1/cps). The logic is `m17link.domain`; this only binds it to the gateway.

Session 4 mounts it (docs/fp31/s2/requests/002). The gateway's radio is never touched: without `simulated` the
adapters have no read or write protocol, and a simulated radio is a file."""
from __future__ import annotations

import os

from m17link.domain.service import CpsService
from m17link.domain.webapi import build_router


def create(data_dir: str, *, viewer, admin, audit=None, simulated: bool = False):
    service = CpsService(os.path.join(data_dir, "cps"), simulated=simulated)
    return build_router(service, viewer=viewer, admin=admin, audit=audit)
