# SPDX-License-Identifier: MIT
"""REST API (``/api/v1``) and WebSocket (``/api/v1/ws``) for the web application. The OpenAPI document is served at
``/api/v1/openapi.json``; gateway/docs/api/API.md describes the conventions and the event catalogue.

Roles: GET endpoints need ``viewer``; anything that changes state needs ``admin`` (and the CSRF header for browser
sessions). ``security.auth_required = false`` (allowed only on loopback) treats every caller as admin, for a local
simulator demo.

Errors are JSON ``{"error": code, "detail": text}`` with a meaningful status (400/401/403/404/409/413/422/429/502/503,
500 ``internal`` without any exception text). A 422 from request validation adds ``fields``.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import time
import zipfile
from typing import Literal
from urllib.parse import quote

from ..capabilities import CONTRACTS, features as feature_report
from ..config import norm_callsign
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, WebSocket
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.websockets import WebSocketDisconnect

from ..core.gateway import Gateway
from ..core.messages import MessageError
from .. import fieldtelemetry
from ..events import TYPES
from ..location import LocationError
from ..radio.base import RadioError, RxFrame
from ..security import RateLimit, Sessions, TokenStore, redact
from . import locpriv
from .ext import FeatureContext, mount_features, run_hooks

COOKIE = "m17gw_session"


class SendText(BaseModel):
    station: str = Field("", max_length=12)          # empty: the configured field handheld (config [field] station)
    text: str = Field(..., max_length=2000)
    request_id: str | None = Field(None, max_length=64)
    priority: Literal["normal", "urgent"] = "normal"


class Dm32SimAction(BaseModel):
    action: str
    value: float | int | str | bool | None = None


class StationPatch(BaseModel):
    display_name: str | None = Field(None, max_length=60)
    allow_tx: bool | None = None
    allow_telegram: bool | None = None
    allow_location: bool | None = None
    notes: str | None = Field(None, max_length=200)


class RadioConfigBody(BaseModel):
    values: dict


class LoginBody(BaseModel):
    token: str = Field(..., max_length=200)


class LocationSwitchBody(BaseModel):
    """One switch at a time; switching on storing, sharing or export also takes ``confirm``."""
    switch: Literal["local_display", "store_history", "external_sharing", "export_coordinates"]
    value: bool = Field(strict=True)
    confirm: bool = False


class SettingsBody(BaseModel):
    location_sharing: bool | None = None
    quick_messages: list[str] | None = None
    telegram_status_notifications: bool | None = None
    confirm: bool = False                    # turning location sharing on needs it (C13 rule 1), as the newer route does


class AutonomyStart(BaseModel):
    hours: float = Field(..., gt=0, le=24)
    terms_digest: str = Field(..., max_length=64)
    confirm: str = Field(..., max_length=12)


class ReliablePeer(BaseModel):
    acks: str = "unknown"            # yes | no | unknown


class HdText(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    to: str | None = Field(None, max_length=12)
    mcs: int | None = Field(None, ge=1, le=3)


class HdPosition(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    alt_m: float | None = Field(None, ge=-500, le=20000)
    fix_time: int | None = Field(None, gt=0)
    source: Literal["gps", "fixed", "dmr", "other", "host"] = "fixed"
    to: str | None = Field(None, max_length=12)
    mcs: int | None = Field(None, ge=1, le=3)


class HdTelemetry(BaseModel):
    battery_pct: int | None = Field(None, ge=0, le=100)
    battery_mv: int | None = Field(None, ge=0, le=65000)
    uptime_s: int | None = Field(None, ge=0)
    to: str | None = Field(None, max_length=12)
    mcs: int | None = Field(None, ge=1, le=3)


class DataOnlySim(BaseModel):
    peer: str = "4X1ABC"
    size: int = 400
    direction: str = "out"
    confirmed: bool = True
    outcome: str = "delivered"
    frame_loss: float = 0.02


class SimAction(BaseModel):
    action: str
    station: str | None = None
    text: str | None = None
    value: float | None = None
    user_id: int | None = None


def create_app(gw: Gateway, *, static_dir: str | None = None, start: bool = True,
               routers_package: str = "m17link_vgw.api.routers") -> FastAPI:
    cfg = gw.cfg
    tokens = TokenStore(cfg.security.token_file or os.path.join(cfg.gateway.data_dir, "tokens.json"))
    sessions = Sessions(cfg.security.session_ttl_s)
    login_rl = RateLimit(cfg.security.login_attempts_per_min)
    api_rl = RateLimit(cfg.security.api_rate_per_min)

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app):
        if start:
            await gw.start()
        try:
            await run_hooks(app.state.features, app.state.feature_ctx, "startup")
            yield
        finally:
            await run_hooks(app.state.features, app.state.feature_ctx, "shutdown")
            if start:
                await gw.stop()

    app = FastAPI(title="M17Link Gateway API", version=gw.version, lifespan=lifespan,
                  openapi_url="/api/v1/openapi.json", docs_url="/api/v1/docs", redoc_url=None)
    app.state.gw = gw
    app.state.tokens = tokens
    app.state.sessions = sessions

    # the image hosts of the policy: this gateway, and the online tile providers the configuration names (none by default)
    csp = ("default-src 'self'; img-src " + " ".join(["'self'", "data:", "blob:", *cfg.maps.csp_origins()]) + "; "
           "media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self' ws: wss:; "
           "frame-ancestors 'none'; base-uri 'none'")

    # ---- middleware ---------------------------------------------------------------------------------------------
    @app.middleware("http")
    async def guard(request: Request, call_next):
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > cfg.server.max_body_bytes:
            return JSONResponse({"error": "too_large", "detail": "request body too large"}, 413)
        if request.url.path.startswith("/api/") and not api_rl.allow(_client(request)):
            return JSONResponse({"error": "rate_limited", "detail": "too many requests"}, 429)
        resp = await call_next(request)
        if request.url.path.startswith("/api/"):
            resp = await locpriv.shown_response(gw, resp)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = csp
        resp.headers["Permissions-Policy"] = "microphone=(self), geolocation=()"
        return resp

    @app.exception_handler(MessageError)
    async def _me(_r, e: MessageError):
        return JSONResponse({"error": e.code, "detail": e.detail}, e.status)

    # every error answer has the same shape: {"error": <machine code>, "detail": <text>} (plus "fields" for 422)
    @app.exception_handler(StarletteHTTPException)       # also FastAPI's HTTPException (a subclass)
    async def _he(_r, e: StarletteHTTPException):
        d = e.detail if isinstance(e.detail, dict) else {"error": _code(e.status_code), "detail": str(e.detail)}
        return JSONResponse(d, e.status_code, headers=getattr(e, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _ve(_r, e: RequestValidationError):
        fields = [{"field": ".".join(str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path")),
                   "problem": str(err.get("msg", ""))[:200]} for err in e.errors()[:20]]
        detail = "; ".join(f"{f['field'] or 'request'}: {f['problem']}" for f in fields)[:500]
        return JSONResponse({"error": "invalid", "detail": detail, "fields": fields}, 422)

    @app.exception_handler(RadioError)
    async def _re(_r, e: RadioError):
        return JSONResponse({"error": "radio", "detail": redact(str(e))[:500]}, 502)

    @app.exception_handler(Exception)
    async def _xe(_r, e: Exception):
        # never a traceback or an exception text to the client (it may hold paths or secrets); the log has it
        gw.log("error", "api", f"unhandled {type(e).__name__}: {e}")
        return JSONResponse({"error": "internal", "detail": "internal error (see Diagnostics)"}, 500)

    # ---- auth -----------------------------------------------------------------------------------------------------
    def user(request: Request) -> dict:
        if not cfg.security.auth_required:
            return {"name": "local", "role": "admin", "csrf": None, "via": "open"}
        h = request.headers.get("authorization", "")
        if h.lower().startswith("bearer "):
            u = tokens.check(h[7:].strip())
            if u:
                return u | {"via": "bearer", "csrf": None}
        s = sessions.get(request.cookies.get(COOKIE))
        if s:
            return s | {"via": "cookie"}
        raise HTTPException(401, {"error": "unauthorized", "detail": "login required"})

    def viewer(u: dict = Depends(user)) -> dict:
        return u

    def admin(request: Request, u: dict = Depends(user)) -> dict:
        if u["role"] != "admin":
            raise HTTPException(403, {"error": "forbidden", "detail": "administrator role required"})
        if u.get("via") == "cookie" and request.headers.get("x-csrf-token") != u.get("csrf"):
            raise HTTPException(403, {"error": "csrf", "detail": "missing or wrong X-CSRF-Token"})
        return u

    def actor(request: Request, u: dict = Depends(user)) -> dict:
        """Any signed-in user taking an action that only stops something (inhibit, end a session): no role
        needed, but a cookie session still needs its CSRF token."""
        if u.get("via") == "cookie" and request.headers.get("x-csrf-token") != u.get("csrf"):
            raise HTTPException(403, {"error": "csrf", "detail": "missing or wrong X-CSRF-Token"})
        return u

    @app.post("/api/v1/auth/login")
    async def login(body: LoginBody, request: Request, response: Response):
        if not login_rl.allow(_client(request)):
            raise HTTPException(429, {"error": "rate_limited", "detail": "too many login attempts"})
        u = tokens.check(body.token.strip())
        if not u:
            gw.log("warning", "auth", f"failed login from {_client(request)}")
            raise HTTPException(401, {"error": "unauthorized", "detail": "invalid token"})
        sid, s = sessions.create(u)
        response.set_cookie(COOKIE, sid, httponly=True, samesite="strict", secure=request.url.scheme == "https",
                            max_age=cfg.security.session_ttl_s, path="/")
        gw.log("info", "auth", f"login {u['name']} ({u['role']})")
        return {"name": s["name"], "role": s["role"], "csrf": s["csrf"]}

    @app.post("/api/v1/auth/logout")
    async def logout(request: Request, response: Response):
        sessions.drop(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/v1/auth/me")
    async def me(u: dict = Depends(viewer)):
        return {"name": u["name"], "role": u["role"], "csrf": u.get("csrf"), "auth_required":
                cfg.security.auth_required}

    # ---- health / status ------------------------------------------------------------------------------------------
    @app.get("/api/v1/health")
    async def health():
        """Unauthenticated liveness for systemd / monitoring: no data beyond up/down."""
        return {"ok": gw.running, "version": gw.version, "uptime_s": round(time.time() - gw.started)}

    @app.get("/api/v1/readiness")
    async def readiness(_=Depends(viewer)):
        """Web server, radio link, data arriving (IQ / KISS), the last station heard and TX, each on its own. /health stays process liveness."""
        return gw.readiness()

    @app.get("/api/v1/status")
    async def status(_=Depends(viewer)):
        return gw.status()

    @app.get("/api/v1/dashboard")
    async def dashboard(_=Depends(viewer)):
        last_in = gw.messages.list(direction="in", limit=1)
        positions = gw.location.all_current()
        last_pos = max((p for p in positions if p["position"]), key=lambda p: p["position"]["rx_time"], default=None)
        events = gw.db.all("SELECT at, level, kind, message FROM events ORDER BY id DESC LIMIT 15")
        return {"status": gw.status(), "metrics": gw.last_metrics or gw.sysmon.sample(),
                "last_message": last_in[0] if last_in else None, "last_position": last_pos,
                "positions": positions, "scheduler": gw.scheduler.to_dict(), "recent": events,
                "network": {"internet": gw.network.internet_ok, "latency_ms": gw.network.latency_ms,
                            "simulated": gw.network.world is not None},
                "recovery": gw.recovery, "unknown": gw.unknown_delivery()}

    # ---- radio -----------------------------------------------------------------------------------------------------
    @app.get("/api/v1/radio/dm32")
    async def radio_dm32(_=Depends(viewer)):
        """DM32 management view (capability driven; nothing is assumed from configuration)."""
        from ..radio.dm32 import Dm32SerialBackend
        from ..radio.dm32 import mgmt
        if not isinstance(gw.backend, Dm32SerialBackend):
            return {"backend": gw.backend.kind, "selected": False, "simulated": gw.backend.capabilities().simulated,
                    "configured_port": cfg.radio.dm32.port, "configured_baudrate": cfg.radio.dm32.baudrate,
                    "validation": mgmt.validate_config(cfg.radio.dm32.port, cfg.radio.dm32.baudrate, cfg.radio.dm32.lock_dir),
                    "note": "the DM32 is not the selected radio backend (radio.backend)"}
        from ..radio.dm32.simulated import Dm32SimBackend
        return {"selected": True, "sim_controls": isinstance(gw.backend, Dm32SimBackend)} | await asyncio.to_thread(mgmt.snapshot, gw.backend)

    @app.get("/api/v1/radio/dm32/validate")
    async def radio_dm32_validate(_=Depends(viewer)):
        from ..radio.dm32 import mgmt
        d = cfg.radio.dm32
        return mgmt.validate_config(d.port, d.baudrate, d.lock_dir)

    @app.get("/api/v1/radio")
    async def radio(_=Depends(viewer)):
        d = gw.backend.describe()
        d["gate"], d["stop"] = gw.gate.to_dict(), gw.backend.stop_status()
        d["tx_check"] = gw.scheduler.check().to_dict()
        d["scheduler"] = gw.scheduler.to_dict()
        d["configured_backend"] = cfg.radio.backend
        d["frequency_hz"] = cfg.radio.frequency_hz
        d["can"] = cfg.radio.can
        d["device_ready"] = list(gw.backend.device_tx_ready())
        d["available_backends"] = [{"kind": k, "physical": k != "simulator"} for k in
                                   ("simulator", "pluto", "split_sdr", "dm32", "rsp1b")]
        return d

    @app.post("/api/v1/radio/arm")
    async def arm(u=Depends(admin)):
        d = gw.arm_tx(u["name"])
        if not d.allowed:
            raise HTTPException(409, {"error": d.reason, "detail": d.detail})
        return gw.gate.to_dict()

    @app.post("/api/v1/radio/disarm")
    async def disarm(u=Depends(admin)):
        gw.disarm_tx(u["name"])
        return gw.gate.to_dict() | {"radio_stop": await gw.stop_report()}

    @app.post("/api/v1/radio/inhibit")
    async def inhibit(on: bool = Query(...), u=Depends(actor)):
        # stopping is always allowed to any signed-in user; resuming is administrators only (G16)
        if not on and u["role"] != "admin":
            raise HTTPException(403, {"error": "forbidden", "detail": "only an administrator can clear the inhibit"})
        gw.set_inhibit(on, u["name"])
        return gw.gate.to_dict() | {"radio_stop": await gw.stop_report() if on else None}

    # ---- G16 autonomous session ------------------------------------------------------------------------------------
    @app.get("/api/v1/autonomy")
    async def autonomy(_=Depends(viewer)):
        return gw.autonomy.status() | {"terms": gw.autonomy.terms(), "history": gw.autonomy.history(10)}

    @app.post("/api/v1/autonomy/start")
    async def autonomy_start(body: AutonomyStart, u=Depends(admin)):
        from ..core.autonomy import AutonomyError
        try:
            return gw.autonomy.start(hours=body.hours, by=u["name"], terms_digest=body.terms_digest,
                                     confirm=body.confirm, source="web")
        except AutonomyError as e:
            raise HTTPException(e.status, {"error": e.code, "detail": e.message}) from None

    @app.post("/api/v1/autonomy/stop")
    async def autonomy_stop(u=Depends(actor)):
        r = gw.autonomy.stop("stopped", by=u["name"])
        return gw.autonomy.status() | {"stopped": r is not None}

    @app.post("/api/v1/radio/reconnect")
    async def reconnect(u=Depends(admin)):
        gw.log("info", "radio", f"reconnect requested by {u['name']}")
        await gw.reconnect_radio()
        return gw.backend.health()

    @app.post("/api/v1/radio/config")
    async def radio_config(body: RadioConfigBody, u=Depends(admin)):
        if gw.lease.active:
            raise HTTPException(409, {"error": "radio_leased", "detail": "the radio cable is released; resume it first"})
        try:
            v = await gw.backend.configure(**body.values)
        except (RadioError, TypeError, ValueError) as e:
            raise HTTPException(422, {"error": "unsupported", "detail": str(e)}) from None
        gw.log("info", "radio", f"configured by {u['name']}: {body.values}")
        return v

    @app.post("/api/v1/radio/queue/{ref}/cancel")
    async def radio_cancel(ref: str, _=Depends(admin)):
        return {"cancelled": gw.scheduler.cancel(ref)}

    # ---- stations --------------------------------------------------------------------------------------------------
    @app.get("/api/v1/stations")
    async def stations(_=Depends(viewer)):
        cur = {p["station_id"]: p for p in gw.location.all_current()}
        out = []
        for s in gw.stations.list():
            p = cur.get(s["id"], {})
            s["position"] = p.get("position")
            s["position_status"] = p.get("status", "missing")
            out.append(s)
        return out

    @app.get("/api/v1/stations/{sid}")
    async def station(sid: str, _=Depends(viewer)):
        s = gw.stations.get(sid)
        if not s:
            raise HTTPException(404, {"error": "not_found", "detail": "no such station"})
        s["position"] = gw.location.current(sid)
        s["messages"] = gw.messages.list(station=sid, limit=20)
        s["voice"] = gw.voice.list(station=sid, limit=10)
        s["activity"] = gw.db.all("SELECT 'message' kind, created_at at, direction, state FROM messages "
                                  "WHERE station_id=? UNION ALL SELECT 'voice', created_at, direction, state FROM voice "
                                  "WHERE station_id=? ORDER BY at DESC LIMIT 50", (s["id"], s["id"]))
        return s

    @app.patch("/api/v1/stations/{sid}")
    async def station_patch(sid: str, body: StationPatch, _=Depends(admin)):
        try:
            return gw.stations.update(sid, {k: v for k, v in body.model_dump().items() if v is not None})
        except KeyError:
            raise HTTPException(404, {"error": "not_found", "detail": "no such station"}) from None

    # ---- messages --------------------------------------------------------------------------------------------------
    @app.get("/api/v1/messages")
    async def messages(station: str | None = None, q: str | None = Query(None, max_length=100),
                       direction: str | None = None, state: str | None = None, origin: str | None = None,
                       before: float | None = None, limit: int = Query(100, ge=1, le=500), _=Depends(viewer)):
        return gw.messages.list(station=station, q=q, direction=direction, state=state, origin=origin, before=before,
                                limit=limit)

    @app.get("/api/v1/messages/export")
    async def messages_export(format: Literal["csv", "json", "txt"] = "csv", station: str | None = None, q: str | None = Query(None, max_length=100),
                              direction: str | None = None, state: str | None = None, origin: str | None = None, since: float | None = None,
                              before: float | None = None, _=Depends(viewer)):
        """The history with the same filters as the list, oldest first, at most 50,000 messages."""
        rows = await asyncio.to_thread(lambda: gw.messages.list(station=station, q=q, direction=direction, state=state, origin=origin, before=before,
                                                                since=since, limit=50_000, most=50_000))
        rows.reverse()
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))  # noqa: E731
        out = [{"time_utc": iso(m["created_at"]), "direction": m["direction"], "station": m["station_id"],
                "destination": m["evidence"].get("dst") if m["direction"] == "in" else m["station_id"], "text": m["text"], "state": m["state"],
                "origin": m["origin"], "author": m.get("author") or "", "receiver": m["evidence"].get("path") or "", "simulated": bool(m["simulated"])} for m in rows]
        if format == "json":
            body, mime = json.dumps({"schema": "m17link.messages.v1", "gateway": cfg.gateway.callsign, "messages": out}, ensure_ascii=False, indent=1), "application/json"
        elif format == "txt":
            body, mime = "".join(f"[{m['time_utc']}] {m['station']} {'->' if m['direction'] == 'out' else '<-'} {m['text']}  ({m['state']})\n" for m in out), "text/plain"
        else:
            import csv
            f = io.StringIO()
            w = csv.writer(f)
            w.writerow(["time_utc", "direction", "station", "destination", "text", "state", "origin", "author", "receiver", "simulated"])
            # a text from the air must not become a formula in a spreadsheet
            w.writerows([[f"'{v}" if isinstance(v, str) and v[:1] in "=+-@\t\r" and k != "destination" else v for k, v in m.items()] for m in out])
            body, mime = "\ufeff" + f.getvalue(), "text/csv"
        return Response(body.encode(), media_type=f"{mime}; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="m17-messages-{int(time.time())}.{format}"'})

    @app.get("/api/v1/conversations")
    async def conversations(_=Depends(viewer)):
        return gw.messages.conversations()

    @app.get("/api/v1/messages/{mid}")
    async def message(mid: str, _=Depends(viewer)):
        m = gw.messages.get(mid)
        if not m:
            raise HTTPException(404, {"error": "not_found", "detail": "no such message"})
        m["history"] = gw.messages.history(mid)
        return m

    @app.get("/api/v1/field")
    async def field_info(_=Depends(viewer)):
        """The single field handheld (default destination) and what the Gateway knows about it. Nothing is assumed: ``heard`` is
        false until a frame from exactly that callsign has been received."""
        st = cfg.field.station
        row = gw.stations.get(st) if st else None
        return {"station": st or None, "configured": bool(st), "forward_others": cfg.field.forward_others,
                "heard": bool(row and row.get("last_seen")), "last_seen": (row or {}).get("last_seen"),
                "display_name": (row or {}).get("display_name"),
                "other_stations_heard": [s["callsign"] for s in gw.stations.list() if st and s["callsign"] != st][:20]}

    @app.post("/api/v1/messages", status_code=201)
    async def send(body: SendText, u=Depends(admin)):
        station = body.station or cfg.field.station
        if not station:
            raise HTTPException(422, {"error": "no_station", "detail": "no station given and no field handheld configured"})
        return gw.messages.create(station, body.text, origin="web", author=u["name"],
                                  idempotency_key=f"web:{body.request_id}" if body.request_id else None,
                                  priority=body.priority)

    @app.post("/api/v1/messages/{mid}/retry")
    async def retry(mid: str, u=Depends(admin)):
        return gw.messages.retry(mid, u["name"])

    @app.post("/api/v1/messages/{mid}/cancel")
    async def cancel(mid: str, u=Depends(admin)):
        return gw.messages.cancel(mid, u["name"])

    @app.post("/api/v1/messages/{mid}/confirm-sent")
    async def confirm(mid: str, u=Depends(admin)):
        return gw.messages.confirm_sent(mid, u["name"])

    @app.post("/api/v1/messages/release")
    async def release(mid: str | None = None, u=Depends(admin)):
        n = gw.messages.release(mid, u["name"]) + gw.voice.release(mid)
        gw.log("info", "messages", f"{n} held item(s) released by {u['name']}")
        return {"released": n}

    @app.get("/api/v1/quick-messages")
    async def quick(_=Depends(viewer)):
        return cfg.messaging.quick_messages

    # ---- voice -----------------------------------------------------------------------------------------------------
    @app.get("/api/v1/voice")
    async def voice_list(station: str | None = None, direction: str | None = None, _=Depends(viewer)):
        return {"items": gw.voice.list(station, direction), "info": gw.voice.info()}

    @app.post("/api/v1/voice", status_code=201)
    async def voice_send(station: str = Form(""), codec: Literal["", "codec2", "imbe_4400"] = Form(""), audio: UploadFile = File(...), u=Depends(admin)):
        data = await audio.read(cfg.voice.max_upload_bytes + 1)
        # ffmpeg and Codec 2 run in a worker thread, so the event loop (radio, WebSocket) is not held up
        station = station or cfg.field.station
        if not station:
            raise HTTPException(422, {"error": "no_station", "detail": "no station given and no field handheld configured"})
        return await asyncio.to_thread(gw.voice.create, station, data, origin="web", author=u["name"], codec=codec)

    @app.get("/api/v1/voice/{vid}/audio")
    async def voice_audio(vid: str, format: str = Query("", pattern="^(|wav)$"), _=Depends(viewer)):
        if format == "wav":
            return Response(await asyncio.to_thread(gw.voice.wav, vid), media_type="audio/wav",
                            headers={"Content-Disposition": f'attachment; filename="voice-{_safe(vid)}.wav"'})
        data, ctype = gw.voice.audio(vid)
        return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=3600"})

    @app.post("/api/v1/voice/{vid}/cancel")
    async def voice_cancel(vid: str, u=Depends(admin)):
        return gw.voice.cancel(vid, u["name"])

    @app.post("/api/v1/voice/{vid}/retry")
    async def voice_retry(vid: str, u=Depends(admin)):
        return gw.voice.retry(vid, u["name"])

    # ---- DATA ONLY (simulation stage: no transport to a radio exists) -----------------------------------------------
    @app.get("/api/v1/dataonly")
    async def dataonly_list(_=Depends(viewer)):
        return {"info": gw.dataonly.info(), "items": gw.dataonly.list()}

    @app.post("/api/v1/dataonly/simulate", status_code=201)
    async def dataonly_simulate(body: DataOnlySim, u=Depends(admin)):
        return gw.dataonly.simulate(body.peer, body.size, direction=body.direction, confirmed=body.confirmed,
                                    outcome=body.outcome, frame_loss=body.frame_loss)

    @app.post("/api/v1/dataonly/{ref}/cancel")
    async def dataonly_cancel(ref: str, u=Depends(admin)):
        return gw.dataonly.cancel(ref)

    # ---- HD DATA (prototype, [hddata] enabled = false by default; docs/hd-data/README.md) --------------------------------
    @app.get("/api/v1/hddata")
    async def hddata_list(_=Depends(viewer)):
        return await asyncio.to_thread(gw.hddata.snapshot)

    @app.post("/api/v1/hddata/text", status_code=201)
    async def hddata_text(body: HdText, u=Depends(admin)):
        return await asyncio.to_thread(gw.hddata.send, "text", body.mcs, body.to, text=body.text)

    @app.post("/api/v1/hddata/position", status_code=201)
    async def hddata_position(body: HdPosition, u=Depends(admin)):
        return await asyncio.to_thread(gw.hddata.send, "position", body.mcs, body.to, **body.model_dump(exclude={"mcs", "to"}))

    @app.post("/api/v1/hddata/telemetry", status_code=201)
    async def hddata_telemetry(body: HdTelemetry, u=Depends(admin)):
        return await asyncio.to_thread(gw.hddata.send, "telemetry", body.mcs, body.to, **body.model_dump(exclude={"mcs", "to"}))

    @app.post("/api/v1/hddata/file", status_code=201)
    async def hddata_file(file: UploadFile = File(...), mcs: int | None = Form(None, ge=1, le=3), to: str | None = Form(None, max_length=12),
                          u=Depends(admin)):
        data = await file.read(cfg.hddata.max_file_bytes + 1)
        return await asyncio.to_thread(gw.hddata.send, "file", mcs, to, name=file.filename or "file.bin", content=data)

    @app.post("/api/v1/hddata/voice", status_code=201)
    async def hddata_voice(audio: UploadFile = File(...), codec: str = Form("imbe_4400"), mcs: int | None = Form(None, ge=1, le=3),
                           to: str | None = Form(None, max_length=12), u=Depends(admin)):
        data = await audio.read(cfg.voice.max_upload_bytes + 1)
        if len(data) > cfg.voice.max_upload_bytes:
            raise MessageError("too_large", f"{cfg.voice.max_upload_bytes} bytes at most", 413)
        return await asyncio.to_thread(gw.hddata.send, "voice", mcs, to, content=data, codec=codec)

    @app.post("/api/v1/hddata/link/{name}")
    async def hddata_link(name: str, u=Depends(admin)):
        return await asyncio.to_thread(gw.hddata.set_link, name)

    @app.post("/api/v1/hddata/sim/{kind}", status_code=201)
    async def hddata_simulate(kind: Literal["text", "position", "telemetry", "file", "voice_imbe", "voice_opus"], u=Depends(admin)):
        """SIMULATION: the simulated partner sends one example object to this gateway. 409 with a real radio."""
        return await asyncio.to_thread(gw.hddata.simulate, kind)

    @app.get("/api/v1/hddata/received/{oid}/content")
    async def hddata_content(oid: int, _=Depends(viewer)):
        data, ctype, name = await asyncio.to_thread(gw.hddata.content, oid)
        return Response(data, media_type=ctype, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}", "Cache-Control": "private"})

    @app.delete("/api/v1/hddata/received/{oid}")
    async def hddata_delete(oid: int, u=Depends(admin)):
        return await asyncio.to_thread(gw.hddata.delete, oid)

    @app.post("/api/v1/hddata/{tid}/{action}")
    async def hddata_action(tid: int, action: Literal["cancel", "resume", "release", "send-again"], mcs: int | None = Query(None, ge=1, le=3), u=Depends(admin)):
        return await asyncio.to_thread(gw.hddata.action, tid, action, mcs)

    # ---- reliable messaging (simulation only; contract docs/protocol/RELIABLE_MESSAGING.md) --------------------------
    @app.get("/api/v1/reliable")
    async def reliable_info(_=Depends(viewer)):
        return gw.reliable.info()

    @app.post("/api/v1/reliable/peers/{station}")
    async def reliable_peer(station: str, body: ReliablePeer, u=Depends(admin)):
        try:
            return gw.reliable.caps.set(norm_callsign(station), body.acks, "operator")
        except ValueError as e:
            raise HTTPException(422, str(e)) from None

    # ---- location --------------------------------------------------------------------------------------------------
    @app.get("/api/v1/positions")
    async def positions(_=Depends(viewer)):
        return {"stations": gw.location.all_current(), "gateway": _gwpos(gw),
                "thresholds": {"stale_after_s": cfg.location.stale_after_s, "lost_after_s": cfg.location.lost_after_s},
                "bounds": gw.location.bounds(), "counters": gw.location.counters}

    @app.get("/api/v1/tracks/{sid}")
    async def track(sid: str, since: float | None = None, until: float | None = None,
                    limit: int = Query(5000, ge=1, le=50000), _=Depends(viewer)):
        return gw.location.track(sid, since, until, limit)

    @app.get("/api/v1/tracks/{sid}/export")
    async def track_export(sid: str, fmt: str = Query("gpx", pattern="^(gpx|geojson|csv)$"), since: float | None = None,
                           until: float | None = None, include_positions: bool = False, _=Depends(viewer)):
        # choosing GPX or GeoJSON is the asking: they hold nothing but coordinates (C13 rule 7)
        allowed = locpriv.export_allowed(gw, sid, include_positions or fmt != "csv")
        if fmt != "csv" and not allowed:
            raise locpriv.refuse()
        try:
            body, ctype = gw.location.export(sid, fmt, since, until)
        except LocationError as e:
            raise HTTPException(422, {"error": "bad_format", "detail": str(e)}) from None
        ext = {"gpx": "gpx", "geojson": "geojson", "csv": "csv"}[fmt]
        headers = {"Content-Disposition": f'attachment; filename="track-{_safe(sid)}.{ext}"'}
        if not allowed:
            body, n = locpriv.csv_without_coordinates(body)
            headers["X-Location-Withheld"] = str(n)
        return Response(body, media_type=ctype, headers=headers)

    # ---- RC2.2 telemetry (EXPERIMENTAL, read only; m17link.telemetry over the positions table) -----------------
    @app.get("/api/v1/stations/{sid}/telemetry")
    async def telemetry_card(sid: str, _=Depends(viewer)):
        return fieldtelemetry.card(gw, sid)

    @app.get("/api/v1/stations/{sid}/telemetry/history")
    async def telemetry_history(sid: str, limit: int = Query(5000, ge=1, le=50000), _=Depends(viewer)):
        return fieldtelemetry.history(gw, sid, limit)

    @app.get("/api/v1/stations/{sid}/telemetry/linkq")
    async def telemetry_linkq(sid: str, _=Depends(viewer)):
        return fieldtelemetry.link_quality(gw, sid)

    @app.get("/api/v1/stations/{sid}/telemetry/predicted")
    async def telemetry_predicted(sid: str, _=Depends(viewer)):
        """SIMULATION ONLY: an estimated (dead-reckoned) position, never a measurement and never stored."""
        from ..radio.simulator import SimulatorBackend
        if not isinstance(gw.backend, SimulatorBackend):
            raise HTTPException(404, {"error": "not_simulated", "detail": "predictions are a simulation-only aid"})
        return fieldtelemetry.predicted(gw, sid)

    @app.get("/api/v1/stations/{sid}/telemetry/export")
    async def telemetry_export(sid: str, fmt: str = Query("csv", pattern="^(csv|geojson|gpx)$"), include_positions: bool = False,
                               _=Depends(viewer)):
        # choosing GPX or GeoJSON is the asking: they hold nothing but coordinates (C13 rule 7)
        allowed = locpriv.export_allowed(gw, sid, include_positions or fmt != "csv")
        if fmt != "csv" and not allowed:
            raise locpriv.refuse()
        body, ctype, ext = fieldtelemetry.export(gw, sid, fmt)
        headers = {"Content-Disposition": f'attachment; filename="telemetry-{_safe(sid)}.{ext}"'}
        if not allowed:
            body, n = locpriv.csv_without_coordinates(body)
            headers["X-Location-Withheld"] = str(n)
        return Response(body, media_type=ctype, headers=headers)

    @app.post("/api/v1/telemetry/demo")
    async def telemetry_demo(moving_tail: bool = False, u=Depends(admin)):
        """SIMULATION ONLY: the deterministic synthetic route of one field handheld, received by the simulator.
        ``moving_tail``: instead of the route, one fresh moving report (for the simulation-only prediction overlay)."""
        from ..radio.simulator import SimulatorBackend
        b = gw.backend
        if not isinstance(b, SimulatorBackend):
            raise HTTPException(404, {"error": "not_simulated", "detail": "the radio is not the simulator"})
        frames = [fieldtelemetry.demo_moving_tail(gw)] if moving_tail else fieldtelemetry.demo_frames(gw)
        for f in frames:
            await b.inject(f)
        gw.bus.publish("sim", {"action": "telemetry_demo", "station": fieldtelemetry.DEMO_STATION,
                               "value": len(frames)})
        return {"ok": True, "simulated": True, "label": "SYNTHETIC / SIMULATION", "station": fieldtelemetry.DEMO_STATION,
                "frames": len(frames)}

    # ---- RC2.3 C3 receive side (v1 / D1 / DT1; m17link_vgw.rc23) -------------------------------------------------
    @app.get("/api/v1/telemetry/field")
    async def telemetry_field(_=Depends(viewer)):
        """The single field handheld's overview card (``[field] station``); ``configured`` false without one."""
        sid = (cfg.field.station or "").upper()
        if not sid:
            return {"configured": False, "station_id": None}
        return {"configured": True, **fieldtelemetry.card(gw, sid)}

    @app.get("/api/v1/telemetry/rc23")
    async def telemetry_rc23(_=Depends(viewer)):
        return gw.rc23.stats()

    @app.get("/api/v1/telemetry/alerts")
    async def telemetry_alerts(_=Depends(viewer)):
        return gw.rc23.alert_list()

    @app.get("/api/v1/stations/{sid}/telemetry/reports")
    async def telemetry_reports(sid: str, kind: str | None = Query(None, pattern="^(v1|d1|dt1)$"),
                                limit: int = Query(200, ge=1, le=5000), _=Depends(viewer)):
        return {"schema": "m17link.telemetry.rc23.reports.v1", "station_id": sid.upper(),
                "reports": gw.rc23.reports(sid, kind, limit)}

    @app.get("/api/v1/gateway/position")
    async def gateway_position(_=Depends(viewer)):
        """RC2.3 C4: the Gateway's own position with its provenance; ``source: none`` when there is none."""
        return {"schema": "m17link.gateway.position.v1", **gw.gwpos.current().to_dict()}

    @app.get("/api/v1/telemetry/gws1/preview")
    async def telemetry_gws1_preview(_=Depends(viewer)):
        """RC2.3 C4: the return telemetry the Gateway WOULD send (GWS1, D1, DT1). A preview: this
        endpoint never transmits (production path: ``returntel.py``, counters in /api/v1/diagnostics)."""
        from ..gwstatus import build_return
        r = build_return(gw, gw.gwstatus, 0)
        st = r.pop("status", None)
        return {"schema": "m17link.telemetry.gws1.preview.v1", **r,
                "status": st.__dict__ | {"caps": list(st.caps)} if st else None,
                "packets": [p | {"raw": p["raw"].hex()} for p in r["packets"]],
                "note": "EXPERIMENTAL, not transmitted; not encrypted, not authenticated"}

    @app.post("/api/v1/telemetry/gws1/sim")
    async def telemetry_gws1_sim(body: dict, u=Depends(admin)):
        """SIMULATION ONLY: explicit mock status inputs (``mock``) and simulated GNSS fixes (``gnss``)."""
        if gw.backend.physical or gw.gwpos.gnss is None:
            raise HTTPException(404, {"error": "not_simulated", "detail": "the radio is not the simulator"})
        if "mock" in body:
            gw.gwstatus.mock = dict(body["mock"] or {})
        g = body.get("gnss")
        if g is not None:
            try:
                gw.gwpos.gnss.feed(g.get("lat"), g.get("lon"), bool(g.get("fix")), g.get("at"))
            except ValueError as e:
                raise HTTPException(400, {"error": "invalid", "detail": str(e)}) from None
        return {"mock": gw.gwstatus.mock, "position": gw.gwpos.current().to_dict()}

    @app.post("/api/v1/telemetry/rc23/inject")
    async def telemetry_rc23_inject(body: dict, u=Depends(admin)):
        """SIMULATION ONLY: raw RC2.3 VD packets (hex) received by the simulator as ``rc23`` frames, e.g. the C2
        firmware's golden packets. ``frames``: [{src, dst, hex, rx_time?}]."""
        from ..radio.simulator import SimulatorBackend
        b = gw.backend
        if not isinstance(b, SimulatorBackend):
            raise HTTPException(404, {"error": "not_simulated", "detail": "the radio is not the simulator"})
        frames = body.get("frames") or []
        if not isinstance(frames, list) or len(frames) > 500:
            raise HTTPException(422, {"error": "bad_frames", "detail": "frames: a list of at most 500"})
        n = 0
        for x in frames:
            try:
                raw = bytes.fromhex(str(x["hex"]))
                f = RxFrame("rc23", str(x["src"]), str(x.get("dst") or ""), payload=raw,
                            rx_time=float(x.get("rx_time") or time.time()), simulated=True, raw_id=f"sim-rc23:{n}")
            except (KeyError, ValueError, TypeError) as e:
                raise HTTPException(422, {"error": "bad_frame", "detail": str(e)}) from None
            await b.inject(f)
            n += 1
        return {"ok": True, "simulated": True, "label": "SIMULATION", "frames": n}

    # ---- maps (offline MBTiles; reuses the Station Map's reader) ------------------------------------------------
    maps = _maps(cfg)

    @app.get("/api/v1/maps")
    async def map_list(_=Depends(viewer)):
        return {"sources": maps.list() if maps else [], "default": maps.default_id() if maps else None,
                "online_sources": cfg.maps.offered()}

    @app.get("/tiles/{source}/{z}/{x}/{y}")
    async def tile(source: str, z: int, x: int, y: str, _=Depends(viewer)):
        if not maps:
            raise HTTPException(404, {"error": "no_maps", "detail": "no offline maps"})
        yy = int(y.split(".")[0])
        data, fmt = maps.tile(source, z, x, yy)
        if data is None:
            return Response(status_code=204)
        # MapRegistry.tile returns the MIME type already ("image/png"); a bare format name is mapped too
        ctype = fmt if fmt and "/" in fmt else {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}.get(
            fmt or "png", "application/octet-stream")
        return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=86400"})

    # ---- telegram --------------------------------------------------------------------------------------------------
    @app.get("/api/v1/telegram")
    async def telegram(_=Depends(viewer)):
        t = gw.telegram
        tc = cfg.telegram
        return {"health": t.health() if t else {"state": "disabled"},
                "config": {"enabled": tc.enabled, "mode": tc.mode, "token_configured": bool(tc.token_file),
                           "allowed_users": tc.allowed_users, "admin_users": tc.admin_users,
                           "routes": [r.model_dump() for r in tc.routes], "rate_limit_per_min": tc.rate_limit_per_min,
                           "status_notifications": tc.status_notifications},
                "live_location": gw.live.health() if gw.live else None,
                "live_entries": gw.live.entries() if gw.live else [],
                "outbox": t.outbox(limit=50) if t else []}

    @app.post("/api/v1/telegram/outbox/{oid}/retry")
    async def tg_retry(oid: str, _=Depends(admin)):
        done = gw.telegram.requeue(oid) if gw.telegram else False
        if not done and gw.telegram and gw.telegram.expired(oid):
            raise HTTPException(409, {"error": "expired", "detail": "it has expired and would not be sent"})
        return {"requeued": done}

    @app.post("/api/v1/telegram/outbox/{oid}/dismiss")
    async def tg_dismiss(oid: str, _=Depends(admin)):
        return {"dismissed": gw.telegram.dismiss(oid) if gw.telegram else False}

    # ---- network / system / diagnostics ------------------------------------------------------------------------------
    @app.get("/api/v1/network")
    async def network(_=Depends(viewer)):
        d = await asyncio.to_thread(gw.network.snapshot)
        d["history"] = gw.network.history(time.time() - 6 * 3600)
        return d

    @app.get("/api/v1/system")
    async def system(_=Depends(viewer)):
        return {"contracts": dict(CONTRACTS), "now": gw.last_metrics or gw.sysmon.sample(),
                "history": gw.db.all("SELECT * FROM metrics WHERE at>=? ORDER BY at", (time.time() - 6 * 3600,))}

    @app.get("/api/v1/diagnostics")
    async def diagnostics(level: str | None = None, kind: str | None = None, limit: int = Query(200, le=2000),
                          _=Depends(viewer)):
        sql, args = "SELECT * FROM events WHERE 1=1", []
        if level:
            sql += " AND level=?"
            args.append(level)
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        events = [redact(_json_fields(dict(e), "data")) for e in gw.db.all(sql, tuple(args))]
        return {"events": events, "radio": gw.backend.health(),
                "scheduler": gw.scheduler.to_dict(), "return_telemetry": gw.return_telemetry.info(),
                "receivers": await receivers(), "audio": await audio_info(), "hddata": gw.hddata.diagnostics(), "metrics": gw.last_metrics,
                "messages": gw.messages.counters, "voice": gw.voice.counters,
                "location": gw.location.counters, "telegram": gw.telegram.health() if gw.telegram else None,
                "bus": {"published": gw.bus.published, "subscribers": gw.bus.subscribers},
                "database": {"schema": gw.db.version(), "size_mb": round(gw.db.size_mb(), 2),
                             "recovered_from": gw.db.recovered_from}, "recovery": gw.recovery}

    @app.get("/api/v1/diagnostics/export")
    async def diag_export(location: Literal["remove", "keep"] = "remove", _=Depends(viewer)):
        """A ZIP for support: configuration (no secrets), counters, recent events, metrics. Redacted twice. ``location=remove`` also takes out
        coordinates."""
        from ..security import redact_location
        if not gw.location_policy.export_coordinates:          # the switch wins over what was asked
            location = "remove"
        clean = (lambda x: redact_location(redact(x))) if location == "remove" else redact
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            def put(name, obj):
                z.writestr(name, json.dumps(clean(obj), indent=1, ensure_ascii=False, default=str))
            put("config.json", cfg.public_dict())
            put("status.json", gw.status())
            put("radio.json", gw.backend.describe())
            put("scheduler.json", gw.scheduler.to_dict())
            put("events.json", [_json_fields(e, "data") for e in
                                gw.db.all("SELECT * FROM events ORDER BY id DESC LIMIT 2000")])
            put("metrics.json", gw.db.all("SELECT * FROM metrics ORDER BY at DESC LIMIT 2000"))
            put("connectivity.json", gw.db.all("SELECT * FROM connectivity ORDER BY at DESC LIMIT 500"))
            put("counters.json", {"messages": gw.messages.counters, "voice": gw.voice.counters,
                                  "location": gw.location.counters,
                                  "telegram": gw.telegram.health() if gw.telegram else None})
            put("recovery.json", gw.recovery)
            put("protocols.json", await protocols())
            put("receivers.json", await receivers())
            put("audio.json", await audio_info())
            put("hddata.json", gw.hddata.diagnostics())
            put("queues.json", {"queue": gw.messages.queue_stats(), "voice_queue": gw.voice.queue_depth(), "return_telemetry": gw.return_telemetry.info()})
            z.writestr("README.txt", "M17Link Gateway diagnostic export. Message texts and Telegram ids are not included. "
                                     "Secrets are redacted. " + ("Coordinates are removed.\n" if location == "remove" else
                                     "Coordinates may be included: exporting them is on and was asked for.\n"))
        return Response(buf.getvalue(), media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="m17gw-diagnostics-{int(time.time())}.zip"'})

    # ---- settings ------------------------------------------------------------------------------------------------
    @app.get("/api/v1/settings")
    async def settings(_=Depends(viewer)):
        return {"config": cfg.public_dict(), "runtime": {"location_sharing": cfg.location.sharing_enabled}}

    @app.get("/api/v1/settings/location")
    async def location_settings(_=Depends(viewer)):
        return gw.location_state()

    @app.post("/api/v1/settings/location")
    async def location_switch(body: LocationSwitchBody, u=Depends(admin)):
        if body.value and body.switch != "local_display" and not body.confirm:
            raise HTTPException(409, {"error": "confirmation_required", "detail": "switching this on needs a confirmation"})
        try:
            gw.set_location_switch(body.switch, body.value, u["name"])
        except OSError as e:
            raise HTTPException(500, {"error": "not_saved", "detail": f"the choice could not be written: {e.strerror}"}) from None
        return gw.location_state()

    @app.post("/api/v1/settings/location/notice")
    async def location_notice_seen(u=Depends(admin)):
        gw.dismiss_location_notice()
        return gw.location_state()

    @app.post("/api/v1/settings")
    async def settings_set(body: SettingsBody, u=Depends(admin)):
        if body.location_sharing and not body.confirm:
            return JSONResponse({"error": "confirmation_required", "detail": "send confirm: true to turn location sharing on"}, 409)
        if body.location_sharing is not None:          # the older way to say it; a restart returns to the file's value
            gw.set_location_switch("external_sharing", body.location_sharing, u["name"])
        if body.quick_messages is not None:
            cfg.messaging.quick_messages = [q[:120] for q in body.quick_messages[:20] if q.strip()]
        if body.telegram_status_notifications is not None:
            cfg.telegram.status_notifications = body.telegram_status_notifications
        return {"config": cfg.public_dict()}

    @app.get("/api/v1/settings/backup")
    async def settings_backup(response: Response, include_positions: bool = False, _=Depends(admin)):
        """Non-secret configuration as TOML-equivalent JSON, plus station names and permissions."""
        coords = include_positions and gw.location_policy.export_coordinates
        conf = cfg.public_dict()
        if coords:
            response.headers[locpriv.EXPORT_HEADER] = "1"      # a file the person asked for, not a view
        else:
            conf["gateway"]["latitude"] = conf["gateway"]["longitude"] = None
        return {"format": "m17link-vgw-backup/1", "created": time.time(), "config": conf, "contains_coordinates": coords,
                "location": gw.location_policy.to_dict(),
                "stations": [{k: s[k] for k in ("id", "display_name", "allow_tx", "allow_telegram", "allow_location",
                                                "notes")} for s in gw.stations.list()]}

    @app.post("/api/v1/settings/restore")
    async def settings_restore(request: Request, u=Depends(admin)):
        """Restores station names and permissions and the run-time settings. The configuration file itself is not
        rewritten from the browser (an operator edits /etc/m17link-gateway/vehicle-gateway.toml)."""
        try:
            d = await request.json()
        except ValueError:
            raise HTTPException(422, {"error": "bad_json", "detail": "not JSON"}) from None
        if not isinstance(d, dict) or d.get("format") != "m17link-vgw-backup/1":
            raise HTTPException(422, {"error": "bad_format", "detail": "not an M17Link gateway backup"})
        n = 0
        for s in d.get("stations", [])[:1000]:
            try:
                gw.stations.ensure(s["id"])
                gw.stations.update(s["id"], {k: s[k] for k in ("display_name", "allow_tx", "allow_telegram",
                                                               "allow_location", "notes") if k in s})
                n += 1
            except (KeyError, ValueError, TypeError):
                continue
        gw.log("info", "settings", f"restore by {u['name']}: {n} station(s)")
        was = d.get("location") if isinstance(d.get("location"), dict) else {}
        # nothing is switched on by a restore: what was on there is only named
        return {"stations": n, "contains_coordinates": bool(d.get("contains_coordinates", True)),
                "location_was_on": [k for k in ("store_history", "external_sharing", "export_coordinates") if was.get(k) is True]}

    # ---- simulator controls ---------------------------------------------------------------------------------------
    @app.get("/api/v1/sim")
    async def sim_state(_=Depends(viewer)):
        w = getattr(gw.backend, "world", None)
        if w is None:
            raise HTTPException(404, {"error": "not_simulated", "detail": "the radio is not the simulator"})
        return w.snapshot() | {"auto_traffic": gw.backend.auto_traffic, "tx_log": gw.backend.tx_log[-30:],
                               "telegram_sent": getattr(gw.telegram.api, "sent", [])[-30:] if gw.telegram else []}

    @app.post("/api/v1/sim")
    async def sim_action(body: SimAction, u=Depends(admin)):
        from ..radio.simulator import SimulatorBackend
        b = gw.backend
        if not isinstance(b, SimulatorBackend):
            raise HTTPException(404, {"error": "not_simulated", "detail": "the radio is not the simulator"})
        return await _sim(gw, b, body)

    @app.post("/api/v1/radio/dm32/sim")
    async def dm32_sim(body: Dm32SimAction, u=Depends(admin)):
        """SIMULATION controls of the simulated DM32 (cable, role key, firmware answers). 404 for any other backend: a real DM32
        can never be driven from here."""
        from ..radio.dm32.simulated import Dm32SimBackend
        b = gw.backend
        if not isinstance(b, Dm32SimBackend):
            raise HTTPException(404, {"error": "not_simulated", "detail": "the radio is not the simulated DM32"})
        try:
            if body.action == "host_restart":
                await b.restart_host_link()
                return {"ok": True, "action": "host_restart", "simulated": True}
            return b.sim_action(body.action, body.value)
        except ValueError as e:
            raise HTTPException(422, {"error": "bad_value", "detail": str(e)}) from None

    # ---- WebSocket ---------------------------------------------------------------------------------------------------
    def _ws_user(sock: WebSocket) -> dict | None:
        """The user of a WebSocket. A browser must come from this site: a page elsewhere could otherwise use the cookie."""
        origin = sock.headers.get("origin")
        if origin and origin.partition("://")[2] != sock.headers.get("host", ""):
            return None
        if not cfg.security.auth_required:
            return {"name": "local", "role": "admin"}
        h = sock.headers.get("authorization", "")
        return sessions.get(sock.cookies.get(COOKIE)) or (tokens.check(h[7:].strip()) if h.lower().startswith("bearer ") else None)

    @app.get("/api/v1/audio")
    async def audio_info(u=Depends(viewer)):
        """Live listening and live push-to-talk: what is possible here and why not."""
        return {"live": gw.live_audio.to_dict(), "ptt": gw.ptt.info()}

    @app.websocket("/api/v1/audio/live")
    async def audio_live(sock: WebSocket):
        """Calls while they are received: JSON start / problem / end, and binary units: call id, lost flag, 320 samples s16le at 8 kHz."""
        if not _ws_user(sock):
            await sock.close(code=4401)
            return
        await sock.accept()
        li = gw.live_audio.join()

        async def gone():
            while (await sock.receive())["type"] != "websocket.disconnect":
                pass
        end = asyncio.create_task(gone())
        try:
            while True:
                get = asyncio.create_task(li.q.get())
                await asyncio.wait({get, end}, return_when=asyncio.FIRST_COMPLETED, timeout=20)
                if end.done():
                    get.cancel()
                    break
                if not get.done():
                    get.cancel()
                    await sock.send_json({"type": "ping"})
                    continue
                x = get.result()
                await (sock.send_bytes(x) if isinstance(x, bytes) else sock.send_text(x))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            end.cancel()
            gw.live_audio.leave(li)

    @app.websocket("/api/v1/audio/ptt")
    async def audio_ptt(sock: WebSocket):
        """Live push-to-talk (core/ptt.py): {"type": "start", "dst", "codec"}, binary units of 320 samples s16le at 8 kHz, {"type": "stop"}."""
        from ..core.ptt import PttRefused
        from ..radio.base import RadioError
        u = _ws_user(sock)
        if not u or u["role"] != "admin":
            await sock.close(code=4401 if not u else 4403)
            return
        await sock.accept()

        async def receive():
            m = await sock.receive()
            if m["type"] == "websocket.disconnect":
                raise ConnectionError
            return m["bytes"] if m.get("bytes") is not None else None
        try:
            while True:
                m = await sock.receive()
                if m["type"] == "websocket.disconnect":
                    return
                try:
                    d = json.loads(m.get("text") or "{}")
                except ValueError:
                    d = {}
                if d.get("type") != "start":
                    continue                                             # audio behind a stop or a refusal is dropped
                try:
                    r = await gw.ptt.run(str(d.get("dst", ""))[:12], str(d.get("codec", "codec2_3200"))[:20], u["name"], receive,
                                         lambda **k: sock.send_json(k))
                except PttRefused as e:
                    r = {"type": "refused", "reason": e.code, "detail": e.detail}
                except RadioError as e:
                    r = {"type": "refused", "reason": "radio_error", "detail": str(e)[:200]}
                await sock.send_json(r)
        except (WebSocketDisconnect, RuntimeError):
            pass

    @app.post("/api/v1/radio/rsp1b/{action}")
    async def rsp1b_action(action: Literal["release", "reclaim"], u=Depends(admin)):
        """Lend the RSP1B to another program, and take it back. A DM32 is not touched."""
        if not (gw.monitor or cfg.rx_only):
            raise HTTPException(409, {"error": "no_rsp1b", "detail": "this configuration uses no RSP1B"})
        return await (gw.release_sdr if action == "release" else gw.reclaim_sdr)(u["name"])

    @app.get("/api/v1/protocols")
    async def protocols(u=Depends(viewer)):
        """What can be received and sent here, for each of the five protocols, and why not."""
        from ..core.protocols import table
        return {"items": table(gw), "hd_live_codec": gw.voice.info()["imbe"]}

    @app.get("/api/v1/radio/receivers")
    async def receivers(u=Depends(viewer)):
        """Every receiver on its own, and what was heard by both."""
        p = {"path": gw.backend.kind, "state": gw.backend.state, "receive_only": cfg.rx_only, "released": gw.sdr_released, "counters": dict(gw.backend.counters),
             "data_path": gw.backend.data_path()}
        return {"primary": p, "monitor": gw.monitor.health() if gw.monitor else None, "diversity": gw.diversity.to_dict() if gw.diversity else None}

    @app.websocket("/api/v1/ws")
    async def ws(sock: WebSocket):
        if not _ws_user(sock):
            await sock.close(code=4401)
            return
        await sock.accept()
        since = int(sock.query_params.get("since", "0") or 0)
        sub = gw.bus.subscribe(maxsize=1000)
        try:
            await sock.send_json({"type": "hello", "seq": gw.bus.last_seq, "ts": time.time(),
                                  "data": {"version": gw.version, "types": TYPES, "status": locpriv.shown(gw, gw.status())}})
            if since:
                for ev in gw.bus.since(since):
                    await sock.send_json(locpriv.shown(gw, ev.to_dict()))
            while True:
                try:
                    ev = await sub.get(timeout=20.0)
                except asyncio.TimeoutError:
                    await sock.send_json({"type": "ping", "ts": time.time(), "seq": gw.bus.last_seq})
                    continue
                d = locpriv.shown(gw, ev.to_dict())
                if sub.dropped:
                    d["dropped"] = sub.dropped
                    sub.dropped = 0
                await sock.send_text(json.dumps(d, default=str, ensure_ascii=False))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sub.close()

    # ---- feature routers (api/ext.py): after the core routes, before the web application ------------------------
    ctx = FeatureContext(gw, cfg, user=user, viewer=viewer, admin=admin, actor=actor, ws_user=_ws_user)
    app.state.feature_ctx = ctx

    @app.get("/api/v1/features")
    async def feature_list(_=Depends(viewer)):
        """Which optional modules this gateway has, and what the connected radio reports."""
        return feature_report(gw, app.state.features)
    app.state.features = mount_features(app, ctx, routers_package)

    # ---- web application ----------------------------------------------------------------------------------------
    sd = static_dir or cfg.server.static_dir or _default_static()
    if sd and os.path.isdir(sd):
        index = os.path.join(sd, "index.html")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith(("api/", "tiles/")):
                raise HTTPException(404, {"error": "not_found", "detail": "no such endpoint"})
            f = os.path.realpath(os.path.join(sd, path))
            if path and f.startswith(os.path.realpath(sd) + os.sep) and os.path.isfile(f):
                headers = {"Cache-Control": "public, max-age=31536000, immutable"} if "/assets/" in f else \
                    {"Cache-Control": "no-cache"}
                return FileResponse(f, headers=headers)
            if os.path.isfile(index):
                return FileResponse(index, headers={"Cache-Control": "no-cache"})
            raise HTTPException(404, {"error": "not_found", "detail": "web application not built"})
    else:
        @app.get("/", include_in_schema=False)
        async def no_ui():
            return JSONResponse({"error": "", "detail": "The web application is not built. Run "
                                 "gateway/scripts/build_frontend.sh (the API is at /api/v1/docs)."}, 200)

    return app


# ---- helpers ------------------------------------------------------------------------------------------------------
def _json_fields(row: dict, *keys: str) -> dict:
    """Decode JSON text columns so that redact() sees their keys (a secret-named key inside a JSON string would
    otherwise pass through as plain text)."""
    for k in keys:
        try:
            row[k] = json.loads(row[k]) if isinstance(row.get(k), str) else row.get(k)
        except ValueError:
            pass
    return row


def _client(r) -> str:
    return r.client.host if r.client else "?"


def _code(status: int) -> str:
    return {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
            409: "conflict", 413: "too_large", 422: "invalid", 429: "rate_limited"}.get(status, "error")


def _safe(s: str) -> str:
    return "".join(c for c in s if c.isalnum() or c in "-_")[:20]


def _gwpos(gw) -> dict | None:
    p = gw.location.gateway_position
    return {"lat": p[0], "lon": p[1], "source": "configured"} if p else None


def _default_static() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    for c in (os.path.join(here, "..", "web"), os.path.join(here, "..", "..", "..", "frontend", "dist")):
        if os.path.isfile(os.path.join(c, "index.html")):
            return os.path.abspath(c)
    return ""


def _maps(cfg):
    try:
        from pathlib import Path

        from m17link_station_map.mbtiles import MapRegistry
    except ImportError:
        return None
    dirs = [Path(cfg.gateway.data_dir) / "maps"]
    os.makedirs(dirs[0], exist_ok=True)
    bundled = None
    try:
        import m17link_station_map
        b = Path(os.path.dirname(m17link_station_map.__file__)) / "data"
        bundled = b if b.is_dir() else None
    except ImportError:
        pass
    if bundled is not None:
        dirs.append(bundled)            # the registry scans only ``dirs``; the bundled directory must be one of them
    try:
        reg = MapRegistry(dirs, cache_mb=16, bundled_dir=bundled)
        reg.rescan()
        return reg
    except Exception:  # noqa: BLE001
        return None


def _sim_hd_live(cs: str, now: float, seconds: float):
    """SIMULATION: an HD LIVE call made here from a synthetic tone. Needs the IMBE codec: nothing else is sent in its place."""
    import numpy as np

    from ..radio.base import RxFrame
    try:
        from m17link_hd import voice
        n = int(seconds * 8000) // 320 * 320
        t = np.arange(n) / 8000
        pcm = (6000 * np.sin(2 * np.pi * 180 * t) * (.6 + .4 * np.sin(2 * np.pi * 3 * t))).astype(np.int16)
        frames = b"".join(voice.encode(pcm, "imbe_4400", synthetic=True).frames)
    except (ImportError, RuntimeError) as e:                       # CodecUnavailable is a RuntimeError
        raise HTTPException(503, {"error": "codec_unavailable", "detail": str(e)}) from None
    frames = frames[:len(frames) // 22 * 22]
    k = len(frames) // 22
    return RxFrame("voice", cs, "@ALL", voice_frames=frames, voice_mode=4400, voice_codec="imbe_4400", rx_time=now, simulated=True, raw_id=f"simhd:{time.time_ns()}",
                   voice_rx={"frames_span": k, "frames_ok": k, "frames_untrusted": 0, "frames_missing": 0, "frames_lead_missing": 0, "duplicates": 0, "out_of_order": 0,
                             "eos_seen": True, "tail_unknown": False, "end_reason": "eos", "source": "simulator", "lost_at": []})


async def _sim(gw, b, body: SimAction) -> dict:
    w = b.world
    now = time.time()
    cs = (body.station or next(iter(w.stations))).upper()
    if cs not in w.stations and body.action not in ("link", "internet", "traffic", "telegram_fail",
                                                    "telegram_user_text", "time_scale", "channel", "tx_fail"):
        raise HTTPException(404, {"error": "not_found", "detail": "no such simulated station"})
    a = body.action
    if a == "text":
        await b.inject(w.text_frame(cs, now, body.text))
    elif a == "voice":
        await b.inject(w.voice_frame(cs, now, body.value or 3.0))
    elif a == "hd_live":
        await b.inject(await asyncio.to_thread(_sim_hd_live, cs, now, min(20.0, body.value or 3.0)))
    elif a == "position":
        await b.inject(w.position_frame(cs, now))
    elif a == "duplicate":
        for f in w.duplicate(w.text_frame(cs, now, body.text)):
            await b.inject(f)
    elif a == "invalid":
        await b.inject(w.invalid_frame(cs, now))
    elif a == "out_of_order":
        for f in w.out_of_order(cs, now):
            await b.inject(f)
    elif a == "delayed":
        w.delayed(w.text_frame(cs, now - (body.value or 30), body.text or "הודעה מושהית / delayed"), body.value or 5,
                  now)
    elif a in ("gps", "gps_loss"):
        # "gps": value 1 = the station has a fix, 0 = it lost it. "gps_loss": value 1 = lose the fix, 0 = regain it.
        # Without a value, either action toggles.
        if body.value is None:
            w.stations[cs].gps_ok = not w.stations[cs].gps_ok
        else:
            has_fix = bool(body.value)
            w.stations[cs].gps_ok = has_fix if a == "gps" else not has_fix
        await b.inject(w.position_frame(cs, now))
    elif a == "link":
        b.set_link(bool(body.value))
    elif a == "internet":
        w.internet = bool(body.value)
        await gw.network.check()
    elif a == "channel":
        # SIMULATION: the receiver's channel report ("" normal, unknown, stale, inconsistent, busy, raise): G1
        f = (body.text or "").strip()
        if f not in ("", "unknown", "stale", "inconsistent", "busy", "raise"):
            raise HTTPException(422, {"error": "bad_value", "detail": f"unknown channel fault {f!r}"})
        b.channel_fault = f
        gw.messages.kick()
    elif a == "drop_acks":
        w.drop_acks = max(0, int(body.value or 0))               # SIMULATION: lose the next N acknowledgements
    elif a == "tx_fail":
        b.fail_next_tx = max(0, int(body.value or 1))           # SIMULATION: the next N transmissions fail
    elif a == "traffic":
        b.auto_traffic = bool(body.value)
    elif a == "time_scale":
        w.cfg.time_scale = max(0.1, min(100.0, float(body.value or 1)))
    elif a == "telegram_fail":
        if gw.telegram and hasattr(gw.telegram.api, "fail_next"):
            gw.telegram.api.fail_next(int(body.value or 1), kind=body.text or "network")
    elif a == "telegram_user_text":
        api = gw.telegram.api if gw.telegram else None
        if not api or not hasattr(api, "user_says"):
            raise HTTPException(409, {"error": "no_mock", "detail": "Telegram is not the mock"})
        uid = body.user_id or (gw.cfg.telegram.allowed_users or gw.cfg.telegram.admin_users or [0])[0]
        chat = gw.cfg.telegram.routes[0].chat_id if gw.cfg.telegram.routes else uid
        api.user_says(uid, body.text or "שלום מהטלגרם", chat_id=chat)
    else:
        raise HTTPException(422, {"error": "bad_action", "detail": f"unknown action {a}"})
    gw.bus.publish("sim", {"action": a, "station": cs, "text": body.text, "value": body.value})
    return {"ok": True, "world": w.snapshot()}
