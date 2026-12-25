# SPDX-License-Identifier: MIT
"""Modular API routers: the extension point for the other FP3.1 components (updater, CPS, maps, lab).

A module ``m17link_vgw/api/routers/<area>.py`` is found and mounted by itself; nothing else is edited. It defines::

    def build(ctx: FeatureContext) -> APIRouter:          # required
    NAME = "update"                                        # optional, default: the module's name
    EVENT_TYPES = {"update.job": "what it says"}           # optional, each name starts with "<NAME>."
    async def startup(ctx): ...                            # optional, after the gateway has started
    async def shutdown(ctx): ...                           # optional, before the gateway stops

The rules are checked when the module is mounted, and a module that breaks one is **not mounted** (the gateway runs
without it and ``GET /api/v1/features`` says why):

* every path starts with ``/api/v1/`` and takes no path that exists already;
* every route depends on ``ctx.viewer``, ``ctx.admin`` or ``ctx.actor``; a route that changes state (POST, PUT, PATCH,
  DELETE) depends on ``ctx.admin`` (which checks the CSRF token), or ``ctx.actor`` when it can only stop something;
* a WebSocket is declared with ``ctx.websocket`` (it checks Origin and the login), never on the router directly.

A module written around its own router factory is wired by an entry in ``adapters.py``.

A route that can lead to RF still goes through the radio scheduler and the TX gate; mounting grants nothing.
A module that changes something records it with ``ctx.audit``.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from dataclasses import dataclass, field
from typing import Callable

from fastapi import APIRouter, FastAPI, WebSocket
from fastapi.routing import APIRoute, APIWebSocketRoute

from ..events import TYPES
from .adapters import ADAPTERS

log = logging.getLogger("m17link_vgw")

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class FeatureContext:
    """What a router module gets. ``gw`` is the running :class:`~m17link_vgw.core.gateway.Gateway`."""
    gw: object
    cfg: object
    user: Callable            # any signed-in caller (the base of the three below)
    viewer: Callable          # read
    admin: Callable           # change: administrator role and CSRF token
    actor: Callable           # any signed-in caller doing something that only stops: CSRF token
    ws_user: Callable         # (WebSocket) -> user or None: Origin and login
    _sockets: list = field(default_factory=list)

    def audit(self, user: dict, action: str, data: dict | None = None) -> None:
        """One entry in the event log (redacted) for a state change made through this module."""
        self.gw.log("info", "audit", f"{action} by {user.get('name', '?')}", data)

    def websocket(self, router: APIRouter, path: str, *, role: str = "admin") -> Callable:
        """``@ctx.websocket(router, "/x")``: the handler is called with ``(sock, user)`` after Origin, login and role."""
        if role not in ("viewer", "admin"):
            raise ValueError("role is viewer or admin")

        def decorate(fn):
            async def endpoint(sock: WebSocket):
                u = self.ws_user(sock)
                if not u or role == "admin" and u["role"] != "admin":
                    await sock.close(code=4401 if not u else 4403)
                    return
                await sock.accept()
                await fn(sock, u)
            router.add_api_websocket_route(path, endpoint)
            self._sockets.append(endpoint)
            return fn
        return decorate


def _calls(dependant):
    for d in dependant.dependencies:
        yield d.call
        yield from _calls(d)


def _check(router, ctx: FeatureContext, taken: set) -> set:
    mine = set()
    if not isinstance(router, APIRouter):
        raise TypeError("build() must return an APIRouter")
    for r in router.routes:
        if isinstance(r, APIWebSocketRoute):
            if r.endpoint not in ctx._sockets:
                raise ValueError(f"{r.path}: declare a WebSocket with ctx.websocket")
            keys = {(r.path, "WS")}
        elif isinstance(r, APIRoute):
            calls = set(_calls(r.dependant))
            if not calls & {ctx.user, ctx.viewer, ctx.admin, ctx.actor}:
                raise ValueError(f"{r.path}: no role is declared")
            if set(r.methods) - SAFE_METHODS and not calls & {ctx.admin, ctx.actor}:
                raise ValueError(f"{r.path}: a route that changes state needs ctx.admin (or ctx.actor)")
            keys = {(r.path, m) for m in r.methods}
        else:
            raise TypeError(f"only plain routes are mounted, not {type(r).__name__}")
        if not r.path.startswith("/api/v1/"):
            raise ValueError(f"{r.path}: paths start with /api/v1/")
        if keys & (taken | mine):
            raise ValueError(f"{r.path}: the path is taken")
        mine |= keys
    return mine


def mount_features(app: FastAPI, ctx: FeatureContext, package: str = "m17link_vgw.api.routers") -> list:
    """Mount every router module of ``package``. -> [(name, module or None, problem)] in name order. Call it after the
    core routes (they cannot be taken) and before the web application's catch-all route."""
    taken = {(r.path, m) for r in app.routes if isinstance(r, APIRoute) for m in r.methods}
    taken |= {(r.path, "WS") for r in app.routes if isinstance(r, APIWebSocketRoute)}
    out = []
    try:
        pkg = importlib.import_module(package)
    except ImportError as e:
        log.error("no feature routers: %s", e)
        return out
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        name = info.name
        try:
            mod = importlib.import_module(f"{package}.{info.name}")
            if not hasattr(mod, "build") and info.name in ADAPTERS:
                mod = ADAPTERS[info.name](mod)
            name = getattr(mod, "NAME", info.name)
            if any(n == name for n, _, _ in out):
                raise ValueError(f"a module named {name!r} is mounted already")
            router = mod.build(ctx)
            mine = _check(router, ctx, taken)
            types = dict(getattr(mod, "EVENT_TYPES", {}))
            bad = [t for t in types if not t.startswith(f"{name}.")]
            if bad:
                raise ValueError(f"event types must start with '{name}.': {', '.join(bad)}")
            app.include_router(router)
            taken |= mine
            TYPES.update(types)
            out.append((name, mod, ""))
        except Exception as e:  # noqa: BLE001 - a feature never stops the gateway
            log.exception("feature router %s was not mounted", info.name)
            out.append((name, None, f"{type(e).__name__}: {e}"[:200]))
    return out


async def run_hooks(mounted: list, ctx: FeatureContext, hook: str) -> None:
    for name, mod, _ in mounted:
        fn = getattr(mod, hook, None) if mod else None
        if fn is None:
            continue
        try:
            await fn(ctx)
        except Exception as e:  # noqa: BLE001
            ctx.gw.log("error", "feature", f"{name} {hook}: {type(e).__name__}: {e}")
