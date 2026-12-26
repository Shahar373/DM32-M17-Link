# SPDX-License-Identifier: MIT
"""The home station dashboard: REST API /api/v1, WebSocket /api/v1/ws, static files (docs/home-station/SECURITY.md).

* Every API call but /api/v1/livez needs a token (Authorization: Bearer m17hs_...). The WebSocket authenticates with
  its first message, so tokens never appear in URLs or access logs. Tokens expire and can be revoked.
* Host allow-list: a request whose Host header is not in [dashboard] allowed_hosts is refused (DNS rebinding). An
  Origin header, when present (browsers send it on WebSocket and POST), must also name an allowed host.
* CSRF: there are no cookies; credentials travel only in an explicit header the browser never adds by itself, so a
  cross-site form cannot act. The Origin check above is a second barrier.
* Request bodies are capped (the gateway's BodyLimit, reused) before anything parses them; per-token and
  per-address rate limits; failed logins are limited per address.
* No endpoint sends, authorizes, cancels or arms anything on a radio. Admin actions are local housekeeping only.
* The files are static and contain no data; there is no CDN: everything the browser loads comes from this server.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import time

from fastapi import Depends, FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool
from starlette.exceptions import HTTPException as StarletteHTTPException

from m17link.location_policy import EXPORT, REFUSED, withhold
from m17link_gateway import events as EV
from m17link_gateway.web.server import BodyLimit as _GatewayBodyLimit  # reused
from m17link_gateway.web.server import Limiter  # reused

from .. import PRODUCT, __version__, backup, redact
from .. import auth as A
from ..adapters.base import FWD_STATES

STATIC = os.path.join(os.path.dirname(__file__), "static")


class BodyLimit(_GatewayBodyLimit):
    UPLOADS = {("POST", "/api/v1/stations/import"): 2 * 1024 * 1024}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def host_of(value: str) -> str:
    v = value.strip().lower()
    if "://" in v:
        v = v.split("://", 1)[1]
    v = v.split("/", 1)[0]
    if v.startswith("["):
        return v[1:v.find("]")] if "]" in v else v
    if v.count(":") == 1:
        v = v.split(":", 1)[0]
    return v


class StationPatch(BaseModel):
    alias: str | None = Field(None, max_length=64)
    notes: str | None = Field(None, max_length=1000)
    favorite: bool | None = None


class TokenIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    role: str = Field("viewer", pattern="^(admin|viewer)$")
    ttl_hours: float | None = Field(None, gt=0)


class ExportIn(BaseModel):
    confirm: bool = False
    format: str = Field("json", pattern="^(json|csv)$")
    q: str = Field("", max_length=100)
    src: str = Field("", max_length=12)
    label: str = Field("", max_length=12)
    fwd: str = Field("", max_length=200)
    limit: int = Field(10000, ge=1, le=100000)


class SwitchIn(BaseModel):
    switch: str = Field(..., pattern="^(local_display|store_history|external_sharing|export_coordinates)$")
    on: StrictBool
    confirm: StrictBool = False


class ConfirmIn(BaseModel):
    confirm: bool = False


def _json(data) -> JSONResponse:
    """Phase 16.2H: the read endpoints return plain JSON values (str, int, float, bool, None, list, dict) straight
    from SQLite. FastAPI would walk every value again with jsonable_encoder (about 5 ms for a 50-message page on a
    desktop CPU, the larger part of the request); JSONResponse serialises the same data to the same JSON."""
    return JSONResponse(data)


def create_app(hs) -> FastAPI:
    cfg = hs.cfg
    allowed = {h.lower() for h in cfg.dashboard.allowed_hosts}
    limiter = Limiter(cfg.dashboard.rate_limit_per_min)
    fail_limiter = Limiter(20)
    app = FastAPI(title=f"{PRODUCT} API", version=__version__, docs_url=None, redoc_url=None,
                  openapi_url="/api/v1/openapi.json")
    app.state.hs = hs
    app.add_middleware(BodyLimit)
    ws_count = {"n": 0}

    @app.exception_handler(ApiError)
    async def _api_error(_r, e: ApiError):
        return _err(e.status, e.code, e.message)

    @app.exception_handler(RequestValidationError)
    async def _val(_r, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", ()) if x != "body")
        return _err(422, "invalid_request", f"{where}: {first.get('msg', 'invalid')}" if where else "invalid request")

    @app.exception_handler(StarletteHTTPException)
    async def _http(_r, e: StarletteHTTPException):
        return _err(e.status_code, "not_found" if e.status_code == 404 else "http_error", str(e.detail))

    @app.exception_handler(Exception)
    async def _any(_r, e: Exception):
        hs.db.event("error", "web", "exception", redact.text(f"{type(e).__name__}: {e}")[:500])
        return _err(500, "internal", "internal error (logged)")

    @app.middleware("http")
    async def _guard(request: Request, call_next):
        h = host_of(request.headers.get("host", ""))
        if h not in allowed:
            return _err(421, "bad_host", "this host name is not allowed for the dashboard")
        o = request.headers.get("origin")
        if o and o != "null" and host_of(o) not in allowed:
            return _err(403, "bad_origin", "cross-origin requests are refused")
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                                   "script-src 'self'; connect-src 'self'; object-src 'none'; "
                                                   "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def user(request: Request) -> dict:
        ip = request.client.host if request.client else "?"
        h = request.headers.get("authorization", "")
        tok = h[7:].strip() if h.lower().startswith("bearer ") else None
        try:
            u = hs.tokens.check(tok)
        except A.AuthError as e:
            if not fail_limiter.allow(ip):
                raise ApiError(429, "rate_limited", "too many failed attempts: wait a minute") from None
            raise ApiError(401, "unauthorized", str(e)) from None
        if not limiter.allow(u["prefix"]):
            raise ApiError(429, "rate_limited", f"more than {cfg.dashboard.rate_limit_per_min} requests a minute")
        return u

    def need(role: str):
        def dep(u: dict = Depends(user)) -> dict:
            if not A.allowed(u["role"], role):
                raise ApiError(403, "forbidden", f"needs the {role} role")
            return u
        return dep

    viewer, admin = need("viewer"), need("admin")

    # ---- status -------------------------------------------------------------------------------------------------
    @app.get("/api/v1/livez")
    def livez():
        """Unauthenticated liveness for local checks (systemd, Tailscale health): alive or not, nothing more."""
        ingest = hs.sup.components.get("ingest")
        ok = bool(ingest and ingest.snapshot()["state"] != "dead")
        return JSONResponse({"alive": ok}, status_code=200 if ok else 503)

    @app.get("/api/v1/auth/whoami")
    def whoami(u: dict = Depends(viewer)):
        return {**u, "seconds_left": round(A.seconds_left(u))}

    @app.get("/api/v1/overview")
    def overview(u: dict = Depends(viewer)):
        return _json(hs.overview())

    @app.get("/api/v1/health")
    def health(u: dict = Depends(viewer)):
        return hs.health()

    # ---- messages -----------------------------------------------------------------------------------------------
    @app.get("/api/v1/messages")
    def messages(q: str = Query("", max_length=100), src: str = Query("", max_length=12),
                 fwd: str = Query("", max_length=200), label: str = Query("", max_length=12),
                 fmt: str = Query("", max_length=20), dup: str = Query("show", pattern="^(show|hide|only)$"),
                 before: str = Query("", max_length=80), since: str = Query("", max_length=40),
                 limit: int = Query(50, ge=1, le=500), u: dict = Depends(viewer)):
        return _json(hs.list_messages(q=q, src=src, fwd=fwd, label=label, fmt=fmt, dup=dup, before=before,
                                      since=since, limit=limit))

    @app.get("/api/v1/messages/{mid}")
    def message(mid: str, u: dict = Depends(viewer)):
        m = hs.db.one("SELECT * FROM messages WHERE id = ?", (mid,))
        if not m:
            raise ApiError(404, "not_found", "no such message")
        return hs.public_message(m)

    @app.get("/api/v1/conversations")
    def conversations(u: dict = Depends(viewer)):
        return _json({"items": hs.conversations()})

    @app.post("/api/v1/messages/export")
    def export(body: ExportIn, u: dict = Depends(admin)):
        if not body.confirm:
            raise ApiError(428, "confirmation_required", "exporting copies message text off the station: send "
                                                         "confirm = true to proceed")
        out, before = [], ""
        while len(out) < body.limit:
            page = hs.list_messages(q=body.q, src=body.src, label=body.label, fwd=body.fwd, before=before,
                                    limit=min(500, body.limit - len(out)))
            out += page["items"]
            if not page["next"]:
                break
            before = page["next"]
        hs.db.audit(f"api:{u['name']}", "messages.export", body.format, {"count": len(out)})
        cols = ["received_at", "src", "dst", "text", "format", "label", "validation", "receiver", "fwd_state",
                "fwd_detail", "duplicate_of", "level_dbfs", "frequency_hz", "id"]
        if body.format == "csv":
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for m in out:
                w.writerow(m)
            data, mt = "﻿" + buf.getvalue(), "text/csv; charset=utf-8"
        else:
            data = json.dumps({"format": "m17link-home-messages/1", "exported": hs_now(), "count": len(out),
                               "items": [{k: m.get(k) for k in cols} for m in out]}, ensure_ascii=False, indent=1)
            mt = "application/json; charset=utf-8"
        name = f"m17link-messages-{time.strftime('%Y%m%d-%H%M%S')}.{body.format}"
        return Response(data, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    # ---- stations -----------------------------------------------------------------------------------------------
    @app.get("/api/v1/stations")
    def stations(q: str = Query("", max_length=64), favorites: bool = False, label: str = Query("", max_length=12),
                 u: dict = Depends(viewer)):
        ig, shown = hs.cfg.integrations, hs.location_policy.local_display
        return _json({"items": hs.stations(q=q, favorites=favorites, label=label, include_location=True if shown else "withheld"),
                      "location": {"enabled": shown, **({} if shown else {"position_withheld": True}), "contract": "m17link.location.v1",
                                   "map_url": ig.station_map_url if ig.station_map else None,
                                   "fresh_s": ig.location_fresh_s}})

    @app.get("/api/v1/stations/{callsign}/locations")
    def station_locations(callsign: str, limit: int = Query(100, ge=1, le=1000), u: dict = Depends(viewer)):
        items = hs.location_history(callsign, limit)
        return {"items": items} if hs.location_policy.local_display else {"items": withhold(items), "position_withheld": True}

    @app.get("/api/v1/location-policy")
    def location_policy(u: dict = Depends(viewer)):
        return hs.location_state()

    @app.post("/api/v1/location-policy")
    def set_location_policy(body: SwitchIn, u: dict = Depends(admin)):
        """One switch at a time. Switching on storing, sharing or export needs confirm: true; a person agreed to exactly that."""
        if body.on and body.switch != "local_display" and not body.confirm:
            raise ApiError(409, "confirm_required", "switching this on needs the operator's confirmation (confirm: true)")
        try:
            return hs.set_location_switch(body.switch, body.on, f"api:{u['name']}")
        except OSError as e:
            raise ApiError(507, "not_changed", f"the switch could not be kept, so nothing changed: {e.strerror}") from None

    @app.patch("/api/v1/stations/{callsign}")
    def patch_station(callsign: str, body: StationPatch, u: dict = Depends(admin)):
        try:
            return hs.update_station(callsign, body.model_dump(exclude_none=True), f"api:{u['name']}")
        except ValueError as e:
            raise ApiError(422, "invalid_request", str(e)) from None

    @app.get("/api/v1/stations-export")
    def stations_export(include_locations: bool = False, u: dict = Depends(viewer)):
        # positions leave the station only on an explicit request (the dashboard asks the operator to confirm)
        if include_locations and not hs.location_policy.export_coordinates:
            raise ApiError(409, REFUSED[EXPORT], "coordinates in files are switched off (Settings, location)")
        items = hs.stations()
        withheld = sum(bool(s.pop("location")) for s in items) if not include_locations else 0
        hs.db.audit(f"api:{u['name']}", "stations.export.locations" if include_locations else "stations.export", "")
        return JSONResponse({"format": "m17link-home-stations/1", "exported": hs_now(),
                             "positions_withheld": withheld, "stations": items},
                            headers={"Content-Disposition": 'attachment; filename="m17link-stations.json"'})

    @app.post("/api/v1/stations/import")
    async def stations_import(request: Request, u: dict = Depends(admin)):
        try:
            doc = json.loads(await request.body())
        except ValueError:
            raise ApiError(422, "invalid_request", "not JSON") from None
        try:
            return hs.import_stations(doc, f"api:{u['name']}")
        except ValueError as e:
            raise ApiError(422, "invalid_request", str(e)) from None

    # ---- receiver, Telegram, system -----------------------------------------------------------------------------
    @app.get("/api/v1/receiver")
    def receiver(u: dict = Depends(viewer)):
        return hs.receiver_page()

    @app.get("/api/v1/telegram")
    def telegram(u: dict = Depends(viewer)):
        return hs.telegram_status()

    @app.get("/api/v1/system")
    def system(u: dict = Depends(viewer)):
        return hs.system_page()

    @app.get("/api/v1/events")
    def events(level: str = Query("", max_length=40), component: str = Query("", max_length=40),
               before: int | None = None, limit: int = Query(100, ge=1, le=1000), u: dict = Depends(viewer)):
        return _json(hs.events(level=level, component=component, before=before, limit=limit))

    @app.get("/api/v1/diagnostics")
    def diagnostics(u: dict = Depends(admin)):
        hs.db.audit(f"api:{u['name']}", "diagnostics.view", "")
        return hs.diagnostics()

    @app.get("/api/v1/discovery")
    def discovery(u: dict = Depends(viewer)):
        return hs._hardware or {"items": [], "note": "the first hardware scan has not finished yet"}

    @app.get("/api/v1/about")
    def about(u: dict = Depends(viewer)):
        return {"product": PRODUCT, "versions": hs.versions(), "fwd_states": FWD_STATES,
                "reused": ["m17link_sdr (decoder, session log, Telegram bridge)", "m17link_gateway (EventBus, Monitor, "
                           "BodyLimit, Limiter, sd_notify, REST API)", "m17link SDK and libm17link (native core)"],
                "licence": "MIT", "rx_only_default": True}

    @app.get("/api/v1/settings")
    def settings(u: dict = Depends(viewer)):
        out = {"config": hs.cfg.public_dict(), "schema": hs.db.version(), "config_file": bool(hs.cfg.path)}
        if A.allowed(u["role"], "admin"):
            out["tokens"] = hs.tokens.list()
        return out

    # ---- admin --------------------------------------------------------------------------------------------------
    @app.post("/api/v1/admin/tokens", status_code=201)
    def make_token(body: TokenIn, u: dict = Depends(admin)):
        try:
            tok, info = hs.tokens.create(body.name, body.role, created_by=f"api:{u['name']}", ttl_hours=body.ttl_hours)
        except A.AuthError as e:
            raise ApiError(422, "invalid_request", str(e)) from None
        return {"token": tok, **info, "note": "shown once: it is not stored"}

    @app.delete("/api/v1/admin/tokens/{prefix}")
    def revoke_token(prefix: str, u: dict = Depends(admin)):
        n = hs.tokens.revoke(prefix, f"api:{u['name']}")
        if not n:
            raise ApiError(404, "not_found", "no active token with that prefix")
        return {"revoked": n}

    @app.get("/api/v1/backups")
    def backups(u: dict = Depends(viewer)):
        return {"items": backup.list_backups(hs.cfg.backup_dir()), "keep": hs.cfg.backup.keep,
                "interval_hours": hs.cfg.backup.interval_hours, "last_at": hs.db.get_setting("backup.last_at")}

    @app.post("/api/v1/backups", status_code=201)
    def make_backup(u: dict = Depends(admin)):
        try:
            return hs.make_backup(f"api:{u['name']}")
        except Exception as e:  # noqa: BLE001
            raise ApiError(507 if "disk" in str(e) else 500, "backup_failed", redact.text(str(e))) from None

    @app.post("/api/v1/backups/{name}/verify")
    def verify_backup(name: str, u: dict = Depends(admin)):
        if not backup.NAME_RX.match(name):
            raise ApiError(422, "invalid_request", "not a backup file name")
        p = os.path.join(hs.cfg.backup_dir(), name)
        if not os.path.isfile(p):
            raise ApiError(404, "not_found", "no such backup")
        try:
            m = backup.verify(p)
            hs.db.audit(f"api:{u['name']}", "backup.verify", name, {"ok": True})
            return {"ok": True, "manifest": m}
        except backup.BackupError as e:
            hs.db.audit(f"api:{u['name']}", "backup.verify", name, {"ok": False, "error": str(e)})
            return {"ok": False, "error": str(e)}

    @app.post("/api/v1/admin/components/{name}/restart")
    def restart_component(name: str, body: ConfirmIn, u: dict = Depends(admin)):
        c = hs.sup.components.get(name)
        if c is None:
            raise ApiError(404, "not_found", "no such component")
        if not body.confirm:
            raise ApiError(428, "confirmation_required", "send confirm = true")
        c.restart()
        hs.db.audit(f"api:{u['name']}", "component.restart", name)
        hs.db.event("info", "supervisor", "restart", f"component {name} restarted by {u['name']}")
        return c.snapshot()

    @app.post("/api/v1/admin/reload-config")
    def reload_config(u: dict = Depends(admin)):
        try:
            return hs.reload_config(f"api:{u['name']}")
        except Exception as e:  # noqa: BLE001 - an invalid file keeps the running configuration
            raise ApiError(422, "invalid_config", f"not reloaded, the running configuration is kept: "
                                                  f"{redact.text(str(e))}") from None

    # ---- simulation controls (only with the simulated receiver) -------------------------------------------------
    if hs.sim is not None:
        actions = {"disconnect": lambda s: s.disconnect(), "reconnect": lambda s: s.reconnect(),
                   "telegram-outage": lambda s: s.telegram_outage(True),
                   "telegram-restore": lambda s: s.telegram_outage(False),
                   "telegram-timeout": lambda s: s.telegram_timeouts(1), "burst": lambda s: s.burst(200),
                   "restart": lambda s: s.restart(clean=True), "crash": lambda s: s.restart(clean=False)}

        @app.post("/api/v1/sim/{action}")
        def sim(action: str, u: dict = Depends(admin)):
            fn = actions.get(action)
            if fn is None:
                raise ApiError(404, "not_found", f"actions: {', '.join(actions)}")
            threading_run(fn, hs.sim)
            hs.db.event("warning", "simulation", action, f"SIMULATED scenario: {action}")
            return {"ok": True, "action": action, "simulated": True, "sim": hs.sim.snapshot()}

    # ---- WebSocket ----------------------------------------------------------------------------------------------
    @app.websocket("/api/v1/ws")
    async def ws(sock: WebSocket):
        h = host_of(sock.headers.get("host", ""))
        o = sock.headers.get("origin")
        if h not in allowed or (o and host_of(o) not in allowed):
            await sock.close(code=4403)
            return
        if ws_count["n"] >= cfg.dashboard.max_ws_clients:
            await sock.close(code=4429)
            return
        ws_count["n"] += 1
        q = None
        try:
            await sock.accept()
            try:
                first = await asyncio.wait_for(sock.receive_json(), 5)
                u = hs.tokens.check(first.get("token") if first.get("type") == "auth" else None)
            except (asyncio.TimeoutError, A.AuthError, ValueError, KeyError, AttributeError, WebSocketDisconnect):
                await _close(sock, 4401, "unauthorized")
                return
            q = hs.bus.subscribe_queue(asyncio.get_running_loop(), maxsize=cfg.dashboard.ws_queue)
            await sock.send_json({"type": "hello", "user": {"name": u["name"], "role": u["role"]},
                                  "seq": hs.bus.last_seq, "simulated": hs.cfg.simulated})
            since = first.get("since")
            if isinstance(since, int):
                evs, complete = hs.bus.since(since)
                if not complete:
                    await sock.send_json({"type": "resync", "reason": "events were dropped: reload the state"})
                for e in evs:
                    await sock.send_json({"type": "event", **e})
            recv = asyncio.ensure_future(sock.receive_text())
            get = asyncio.ensure_future(q.get())
            expires = A.seconds_left(u)
            t_end = time.monotonic() + expires
            next_check = time.monotonic() + 5
            last_sent = time.monotonic()
            while True:
                if time.monotonic() > t_end:
                    await _close(sock, 4401, "token expired")
                    break
                if time.monotonic() > next_check:      # a revoked token ends its open sockets too (within ~5 s)
                    next_check = time.monotonic() + 5
                    try:
                        hs.tokens.check(first.get("token"))
                    except A.AuthError:
                        await _close(sock, 4401, "token revoked")
                        break
                done, _ = await asyncio.wait({get, recv}, timeout=5, return_when=asyncio.FIRST_COMPLETED)
                if get in done:
                    ev = get.result()
                    if ev is EV.RESYNC:
                        await sock.send_json({"type": "resync", "reason": "this client fell behind",
                                              "seq": hs.bus.last_seq})
                    else:
                        await sock.send_json({"type": "event", **ev})
                    get = asyncio.ensure_future(q.get())
                if recv in done:
                    msg = recv.result()
                    if msg in ("ping", '{"type":"ping"}'):
                        await sock.send_json({"type": "pong", "seq": hs.bus.last_seq})
                    recv = asyncio.ensure_future(sock.receive_text())
                if get in done or recv in done:
                    last_sent = time.monotonic()
                elif time.monotonic() - last_sent >= 25:    # idle: a keep-alive every 25 s
                    last_sent = time.monotonic()
                    await sock.send_json({"type": "ping", "seq": hs.bus.last_seq})
        except (WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
            pass
        finally:
            ws_count["n"] -= 1
            if q is not None:
                hs.bus.unsubscribe_queue(q)
            for f in (locals().get("get"), locals().get("recv")):
                if f is None:
                    continue
                if not f.done():
                    f.cancel()
                elif not f.cancelled():
                    f.exception()

    # ---- dashboard ----------------------------------------------------------------------------------------------
    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(os.path.join(STATIC, "index.html"))

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


async def _close(sock: WebSocket, code: int, reason: str) -> None:
    try:
        await sock.close(code=code, reason=reason)
    except RuntimeError:
        pass


def threading_run(fn, arg) -> None:
    import threading
    threading.Thread(target=fn, args=(arg,), daemon=True, name="sim-action").start()


def hs_now() -> str:
    from ..db import utcnow
    return utcnow()
