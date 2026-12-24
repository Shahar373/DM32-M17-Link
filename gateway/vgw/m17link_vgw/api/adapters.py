# SPDX-License-Identifier: MIT
"""Wiring for feature modules that export a router factory instead of ``build(ctx)`` (see ext.py): the firmware updater
(S1). An adapter runs only when its module is part of the build."""
from __future__ import annotations

from types import SimpleNamespace


def update(mod):
    """The updater does the flashing in its own process; this router only passes requests to it."""
    return SimpleNamespace(NAME="update", build=lambda ctx: mod.build_router(ctx.viewer, ctx.admin, ctx.gw.log))


ADAPTERS = {"update": update}
