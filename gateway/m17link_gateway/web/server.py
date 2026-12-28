# SPDX-License-Identifier: MIT
"""REST API /api/v1, WebSocket /api/v1/ws and the dashboard (docs/phase10/API.md).

Every API call needs a token (Authorization: Bearer m17gw_...). The WebSocket authenticates with its first message,
so the token never appears in a URL or an access log. The dashboard's files are static and hold no data. Roles:
viewer reads; operator sends, cancels, retries and authorizes; admin also manages settings, profiles and backups.
Errors are {"error": {"code", "message"}} with a fitting HTTP status. Lists page with ?limit= and ?before=; the message
list also gives next_cursor, to pass back as ?cursor= (stable when timestamps repeat, Phase 16 IR-4).
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from collections import deque

from fastapi import Depends, FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from .. import auth as A
from .. import events as EV
from ..core import CHANNELS, STATES, GatewayError

STATIC = os.path.join(os.path.dirname(__file__), "static")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def host_of(value: str) -> str:
    """The host part of a Host or Origin header, lower case, without port or brackets (same as the Home Station)."""
    v = value.strip().lower()
    if "://" in v:
        v = v.split("://", 1)[1]
    v = v.split("/", 1)[0]
    if v.startswith("["):
        return v[1:v.find("]")] if "]" in v else v
    if v.count(":") == 1:
        v = v.split(":", 1)[0]
    return v


def encode_cursor(created_at: str, mid: str) -> str:
    return base64.urlsafe_b64encode(f"{created_at}|{mid}".encode()).decode().rstrip("=")


def decode_cursor(cur: str) -> tuple[str, str]:
    try:
        at, mid = base64.urlsafe_b64decode(cur + "=" * (-len(cur) % 4)).decode().split("|", 1)
    except (ValueError, UnicodeDecodeError):
        raise ApiError(422, "invalid_request", "cursor: not a cursor this API gave") from None
    if not at or not mid:
        raise ApiError(422, "invalid_request", "cursor: not a cursor this API gave")
    return at, mid


def _err(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


class NewMessage(BaseModel):
    to: str = Field(..., min_length=1, max_length=64, description="callsign (radio) or numeric user id (telegram)")
    text: str = Field(..., min_length=1, max_length=4000)
    channel: str = Field("radio", pattern="^(radio|telegram)$")
    receipt: bool | None = None
    priority: int = Field(0, ge=0, le=9)
    ttl_s: int | None = Field(None, ge=10, le=30 * 86400)


class ContactIn(BaseModel):
    name: str = Field("", max_length=64)
    note: str = Field("", max_length=500)
    saved: bool = True
    telegram_user: int | None = None


class Limiter:
    def __init__(self, per_min: int):
        self.per_min = per_min
        self.hits: dict[str, deque] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self.hits.setdefault(key, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_min:
            return False
        q.append(now)
        if len(self.hits) > 4096:
            self.hits.clear()
        return True


class BodyLimit:
    """Pure ASGI: refuse request bodies over the limit before anything reads them. FastAPI reads a JSON body before
    the authentication dependency runs, so without this an unauthenticated client could make the gateway buffer an
    arbitrarily large body. The two upload routes stream and enforce their own, larger limits."""

    UPLOADS = {("POST", "/api/v1/voice"): 8 * 1024 * 1024 + 1024, ("POST", "/api/v1/transfers"): 256 * 1024 + 1024}

    def __init__(self, app, limit: int = 64 * 1024):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = self.UPLOADS.get((scope["method"], scope["path"]), self.limit)
        for k, v in scope.get("headers", []):
            if k == b"content-length":
                try:
                    if int(v) > limit:
                        return await self._too_large(send, limit)
                except ValueError:
                    return await self._too_large(send, limit)
        seen = 0
        over = False

        async def capped():
            nonlocal seen, over
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    over = True
                    raise _TooLarge()
            return msg

        async def guarded_send(msg):
            if not over:               # once over the limit, whatever the app answers is replaced by the 413
                await send(msg)
        try:
            await self.app(scope, capped, guarded_send)
        except _TooLarge:
            pass
        if over:
            await self._too_large(send, limit)

    @staticmethod
    async def _too_large(send, limit: int) -> None:
        body = json.dumps({"error": {"code": "too_large", "message": f"request body over {limit} bytes"}}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


class _TooLarge(Exception):
    pass


def create_app(gw) -> FastAPI:
    core = gw.core
    cfg = gw.cfg
    tokens = A.TokenCache(core.db)
    limiter = Limiter(cfg.api.rate_limit_per_min)
    # no Swagger UI: it loads its scripts from a CDN (no CDN here, and the CSP would block it); the schema stays
    app = FastAPI(title="M17Link Gateway API", version=__version__, docs_url=None, redoc_url=None,
                  openapi_url="/api/v1/openapi.json",
                  description="Headless M17Link Gateway. Simulated data is marked `simulated: true`.")
    app.state.gw = gw
    app.add_middleware(BodyLimit)

    # ---- errors -------------------------------------------------------------------------------------------------
    @app.exception_handler(ApiError)
    async def _api_error(_req, e: ApiError):
        return _err(e.status, e.code, e.message)

    @app.exception_handler(GatewayError)
    async def _gw_error(_req, e: GatewayError):
        return _err(e.status, e.code, str(e))

    @app.exception_handler(RequestValidationError)
    async def _val_error(_req, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", ()) if x != "body")
        return _err(422, "invalid_request", f"{where}: {first.get('msg', 'invalid')}" if where else "invalid request")

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_req, e: StarletteHTTPException):
        return _err(e.status_code, "not_found" if e.status_code == 404 else "http_error", str(e.detail))

    allowed_hosts = {h.lower() for h in cfg.api.allowed_hosts}

    def host_problem(headers) -> tuple[int, str, str] | None:
        """Phase 16 IR-3: refuse a Host outside [api] allowed_hosts (DNS rebinding) and a foreign browser Origin."""
        if host_of(headers.get("host", "")) not in allowed_hosts:
            return 421, "bad_host", "this Host is not in [api] allowed_hosts"
        origin = headers.get("origin")
        if origin and origin != "null" and host_of(origin) not in allowed_hosts:
            return 403, "bad_origin", "this Origin is not in [api] allowed_hosts"
        if origin == "null":
            return 403, "bad_origin", "an opaque Origin is not allowed"
        return None

    @app.middleware("http")
    async def _headers(request: Request, call_next):
        bad = host_problem(request.headers)
        if bad:
            resp = _err(*bad)
            resp.headers["Cache-Control"] = "no-store"
            return resp
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                                   "script-src 'self'; connect-src 'self'; media-src 'self' blob:; "
                                                   "object-src 'none'; base-uri 'none'; form-action 'self'; "
                                                   "frame-ancestors 'none'")
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---- auth ---------------------------------------------------------------------------------------------------
    def user(request: Request) -> dict:
        h = request.headers.get("authorization", "")
        tok = h[7:].strip() if h.lower().startswith("bearer ") else None
        try:
            u = tokens.check(tok, time.monotonic())
        except A.AuthError as e:
            raise ApiError(401, "unauthorized", str(e)) from None
        if not limiter.allow(u["name"]):
            raise ApiError(429, "rate_limited", f"more than {cfg.api.rate_limit_per_min} requests a minute")
        return u

    def need(role: str):
        def dep(u: dict = Depends(user)) -> dict:
            if not A.allowed(u["role"], role):
                raise ApiError(403, "forbidden", f"needs the {role} role")
            return u
        return dep

    viewer, operator, admin = need("viewer"), need("operator"), need("admin")

    def page(items: list[dict], limit: int, key: str = "created_at") -> dict:
        return {"items": items, "next": items[-1][key] if len(items) == limit and items else None}

    # ---- status -------------------------------------------------------------------------------------------------
    @app.get("/api/v1/status", tags=["status"])
    def status(u: dict = Depends(viewer)):
        return {"gateway": {"name": cfg.gateway.name, "version": __version__, "callsign": cfg.gateway.callsign,
                            "simulated": core.simulated, "user": u},
                "health": core.health(), "radio": core.radio_view(), "queue": core.queue_depth(),
                "today": core.stats_today(), "telegram": gw.telegram.health() if gw.telegram else {"enabled": False},
                "seq": core.bus.last_seq,
                # K12: active tokens that expire only because of the upgrade grace (replace them)
                "legacy_tokens": [{"prefix": t["prefix"], "expires_at": t["expires_at"]}
                                  for t in A.legacy_tokens(core.db)] if u.get("role") == "admin" else None}

    @app.get("/api/v1/livez", tags=["status"])
    def livez():
        """Unauthenticated liveness for local health checks: no details beyond alive or not."""
        ok = bool(core.health()["pump_alive"])
        return JSONResponse({"alive": ok}, status_code=200 if ok else 503)

    @app.get("/api/v1/health", tags=["status"])
    def health(u: dict = Depends(viewer)):
        h = core.health()
        h["host"] = gw.monitor.sample()
        h["telemetry"] = core.db.query("SELECT at, cpu_pct, mem_pct, mem_rss_kb, disk_pct, temp_c, queue_depth FROM "
                                       "telemetry ORDER BY id DESC LIMIT 120")
        return h

    @app.get("/api/v1/radio", tags=["radio"])
    def radio(u: dict = Depends(viewer)):
        v = core.radio_view()
        v["radio_health"] = gw.linkq.radio_health()
        v["events"] = core.db.query("SELECT at, kind, data FROM radio_events ORDER BY id DESC LIMIT 50")
        v["connections"] = core.db.query("SELECT at, state, detail FROM connection_events WHERE channel = 'radio' "
                                         "ORDER BY id DESC LIMIT 50")
        return v

    @app.post("/api/v1/radio/request-arm", tags=["radio"])
    def request_arm(u: dict = Depends(operator)):
        """Asks the radio to show its Host TX question. It never arms the radio."""
        with core.lock:
            already = core.request_arm(f"api:{u['name']}")
        return {"already_armed": already, "note": "the radio's operator must answer on the radio"}

    @app.get("/api/v1/devices", tags=["radio"])
    def devices(u: dict = Depends(viewer)):
        return {"items": core.db.query("SELECT * FROM devices ORDER BY last_seen DESC"),
                "stations": core.contacts(), "note": "last heard is not online: M17 has no presence"}

    @app.get("/api/v1/contacts", tags=["contacts"])
    def contacts(u: dict = Depends(viewer)):
        rows = core.contacts()
        maps = core.db.query("SELECT callsign, channel, ref FROM callsign_mappings")
        for r in rows:
            r["mappings"] = [m for m in maps if m["callsign"] == r["callsign"]]
        return {"items": rows}

    @app.put("/api/v1/contacts/{callsign}", tags=["contacts"])
    def put_contact(callsign: str, body: ContactIn, u: dict = Depends(operator)):
        from m17link.bearer import encode_callsign
        cs = callsign.strip().upper()
        try:
            encode_callsign(cs)
        except Exception:  # noqa: BLE001
            raise ApiError(422, "bad_callsign", "not a valid M17 callsign") from None
        with core.db.tx() as c:
            c.execute("INSERT INTO contacts (callsign, name, note, saved, simulated) VALUES (?,?,?,?,0) ON CONFLICT("
                      "callsign) DO UPDATE SET name = excluded.name, note = excluded.note, saved = excluded.saved",
                      (cs, body.name, body.note, int(body.saved)))
            if body.telegram_user is not None:
                c.execute("INSERT OR IGNORE INTO callsign_mappings (callsign, channel, ref, created_at) VALUES "
                          "(?, 'telegram', ?, ?)", (cs, str(body.telegram_user), _now()))
        core.db.audit(f"api:{u['name']}", "contact.save", cs, body.model_dump())
        row = next(r for r in contacts(u)["items"] if r["callsign"] == cs)      # as the GET: the display switch holds
        return row

    @app.get("/api/v1/link/{callsign}", tags=["radio"])
    def link(callsign: str, u: dict = Depends(viewer)):
        from ..linkq import station_quality
        q = station_quality(core, callsign)
        q["radio_last"] = gw.linkq.last_lq
        return q

    # ---- messages -----------------------------------------------------------------------------------------------
    @app.get("/api/v1/messages", tags=["messages"])
    def messages(state: str | None = None, peer: str | None = None, channel: str | None = None,
                 q: str | None = Query(None, max_length=100), direction: str | None = Query(None, pattern="^(in|out)$"),
                 before: str | None = None, cursor: str | None = Query(None, max_length=200),
                 limit: int = Query(50, ge=1, le=500), u: dict = Depends(viewer)):
        if state and any(s not in STATES for s in state.split(",")):
            raise ApiError(422, "invalid_request", "unknown state")
        if channel and channel not in CHANNELS:
            raise ApiError(422, "invalid_request", "unknown channel")
        items = core.list_messages(state=state, peer=peer, channel=channel, q=q, direction=direction, before=before,
                                   limit=limit, before_key=decode_cursor(cursor) if cursor else None)
        res = page(items, limit)
        res["next_cursor"] = encode_cursor(items[-1]["created_at"], items[-1]["id"]) if res["next"] else None
        return res

    @app.get("/api/v1/conversations", tags=["messages"])
    def conversations(u: dict = Depends(viewer)):
        return {"items": core.conversations()}

    @app.get("/api/v1/messages/{mid}", tags=["messages"])
    def message(mid: str, u: dict = Depends(viewer)):
        m = core.get_message(mid)
        if m is None:
            raise ApiError(404, "not_found", "no such message")
        out = core._public(m)
        out["attempts_log"] = core.db.query("SELECT n, started_at, ended_at, result, detail FROM message_attempts "
                                            "WHERE message_id = ? ORDER BY id", (mid,))
        out["receipts"] = core.db.query("SELECT kind, evidence, at FROM delivery_receipts WHERE message_id = ?", (mid,))
        out["audit"] = core.db.query("SELECT at, actor, action, data FROM audit_events WHERE target = ? ORDER BY id",
                                     (mid,))
        return out

    @app.post("/api/v1/messages", status_code=201, tags=["messages"])
    def post_message(body: NewMessage, request: Request, response: Response, u: dict = Depends(operator)):
        key = request.headers.get("idempotency-key")
        if key is not None and not (1 <= len(key) <= 128):
            raise ApiError(422, "invalid_request", "Idempotency-Key must be 1-128 characters")
        if body.channel == "telegram":
            if not gw.telegram:
                raise ApiError(409, "telegram_disabled", "the Telegram channel is not enabled")
            if not body.to.isdigit():
                raise ApiError(422, "invalid_request", "a Telegram destination is a numeric user id")
        m, created = core.submit_message("web", u["name"], body.channel, body.to, body.text, actor=f"api:{u['name']}",
                                         idempotency_key=f"{u['name']}:{key}" if key else None, receipt=body.receipt,
                                         priority=body.priority, ttl_s=body.ttl_s)
        if not created:
            response.status_code = 200
        return core._public(m)

    def _op(fn, mid: str, u: dict):
        return core._public(fn(mid, f"api:{u['name']}"))

    @app.post("/api/v1/messages/{mid}/cancel", tags=["messages"])
    def cancel(mid: str, u: dict = Depends(operator)):
        return _op(core.cancel, mid, u)

    @app.post("/api/v1/messages/{mid}/confirm-sent", tags=["messages"])
    def confirm_sent(mid: str, u: dict = Depends(operator)):
        """IR-1: the operator checked Telegram and an UNCERTAIN message did arrive."""
        return _op(core.confirm_sent, mid, u)

    @app.post("/api/v1/messages/{mid}/retry", tags=["messages"])
    def retry(mid: str, u: dict = Depends(operator)):
        return _op(core.retry, mid, u)

    @app.post("/api/v1/messages/{mid}/authorize", tags=["messages"])
    def authorize(mid: str, u: dict = Depends(operator)):
        """The gateway's authorization of one transmission. The radio's operator must still confirm Host TX."""
        return _op(core.authorize, mid, u)

    @app.get("/api/v1/queue", tags=["messages"])
    def queue(u: dict = Depends(viewer)):
        return {"depth": core.queue_depth(), "items": core.queue()}

    # ---- transfers, voice, quick replies (P3 services; 501 when not built in) -----------------------------------
    @app.get("/api/v1/transfers", tags=["transfers"])
    def transfers(limit: int = Query(50, ge=1, le=500), u: dict = Depends(viewer)):
        return page(core.db.query("SELECT * FROM file_transfers ORDER BY created_at DESC LIMIT ?", (limit,)), limit)

    @app.get("/api/v1/voice", tags=["voice"])
    def voice(limit: int = Query(50, ge=1, le=500), u: dict = Depends(viewer)):
        rows = core.db.query("SELECT * FROM voice_messages ORDER BY created_at DESC LIMIT ?", (limit,))
        for r in rows:
            r.pop("path", None)
            r["simulated"] = bool(r["simulated"])
        return dict(page(rows, limit), available=gw.voice is not None and gw.voice.available,
                    info=gw.voice.info() if gw.voice else None)

    if gw.voice is not None:
        from .voice_routes import add_voice_routes
        add_voice_routes(app, gw, viewer, operator, ApiError)
    if gw.qr is not None:
        from .qr_routes import add_qr_routes
        add_qr_routes(app, gw, viewer, admin, ApiError)

    # ---- metrics and events -------------------------------------------------------------------------------------
    @app.get("/api/v1/metrics", tags=["status"])
    def metrics(callsign: str | None = None, limit: int = Query(200, ge=1, le=2000), u: dict = Depends(viewer)):
        sql, args = "SELECT * FROM link_metrics", []
        if callsign:
            sql += " WHERE callsign = ?"
            args.append(callsign.upper())
        rows = core.db.query(sql + " ORDER BY id DESC LIMIT ?", (*args, limit))
        for r in rows:
            r["simulated"] = bool(r["simulated"])
            r["scaled"] = None if r["scaled"] is None else bool(r["scaled"])
        return {"items": rows, "radio_last": gw.linkq.last_lq, "radio_view_source": gw.linkq.view_source,
                "counters": core.counters, "sdk": core.radio.snapshot()["sdk_stats"]}

    EVENT_TABLES = {"system": "system_events", "radio": "radio_events", "connection": "connection_events",
                    "audit": "audit_events"}

    @app.get("/api/v1/events", tags=["status"])
    def events(kind: str = Query("system", pattern="^(system|radio|connection|audit)$"),
               before: int | None = None, limit: int = Query(100, ge=1, le=1000), u: dict = Depends(viewer)):
        if kind == "audit" and not A.allowed(u["role"], "operator"):
            raise ApiError(403, "forbidden", "the audit log needs the operator role")
        t = EVENT_TABLES[kind]
        sql = f"SELECT * FROM {t}" + (" WHERE id < ?" if before else "") + " ORDER BY id DESC LIMIT ?"
        rows = core.db.query(sql, ((before, limit) if before else (limit,)))
        return {"items": rows, "next": rows[-1]["id"] if len(rows) == limit else None}

    # ---- Telegram and settings ----------------------------------------------------------------------------------
    @app.get("/api/v1/telegram", tags=["telegram"])
    def telegram(u: dict = Depends(viewer)):
        if not gw.telegram:
            return {"enabled": False}
        h = gw.telegram.health()
        h["accounts"] = core.db.query("SELECT user_id, username, display_name, role, first_seen, last_seen FROM "
                                      "telegram_accounts ORDER BY last_seen DESC")
        h["recent"] = core.list_messages(channel="telegram", limit=30)
        return h

    @app.get("/api/v1/settings", tags=["settings"])
    def settings(u: dict = Depends(viewer)):
        return {"config": cfg.public_dict(), "schema": core.db.version(), "db": core.db.size(),
                "tokens": A.list_tokens(core.db) if A.allowed(u["role"], "admin") else None}

    @app.post("/api/v1/backup", tags=["settings"])
    def backup(u: dict = Depends(admin)):
        d = gw.files_dir("backups")
        name = time.strftime("gateway-%Y%m%d-%H%M%S.sqlite3", time.gmtime())
        info = core.db.backup(os.path.join(d, name))
        core.db.audit(f"api:{u['name']}", "db.backup", name, {"bytes": info.get("bytes")})
        return {"file": name, **{k: v for k, v in info.items() if k != "path"}}

    # ---- simulation controls (only in a simulated gateway) -----------------------------------------------------
    if core.sim is not None:
        from .sim_routes import add_sim_routes
        add_sim_routes(app, gw, operator, ApiError)

    # ---- WebSocket ----------------------------------------------------------------------------------------------
    @app.websocket("/api/v1/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        if host_problem(sock.headers):
            await _close(sock, 4403, "forbidden host or origin")
            return
        try:
            first = await asyncio.wait_for(sock.receive_json(), 5)
            u = tokens.check(first.get("token") if first.get("type") == "auth" else None, time.monotonic())
        except (asyncio.TimeoutError, A.AuthError, ValueError, KeyError, AttributeError, WebSocketDisconnect):
            await _close(sock, 4401, "unauthorized")
            return
        loop = asyncio.get_running_loop()
        q = core.bus.subscribe_queue(loop)
        try:
            since = first.get("since")
            await sock.send_json({"type": "hello", "user": u, "seq": core.bus.last_seq, "simulated": core.simulated})
            if isinstance(since, int):
                evs, complete = core.bus.since(since)
                if not complete:
                    await sock.send_json({"type": "resync", "reason": "events were dropped: reload the state"})
                for e in evs:
                    await sock.send_json({"type": "event", **e})
            recv = asyncio.ensure_future(sock.receive_text())
            get = asyncio.ensure_future(q.get())
            while True:
                done, _ = await asyncio.wait({get, recv}, timeout=25, return_when=asyncio.FIRST_COMPLETED)
                if get in done:              # handled first and never cancelled once taken: no event is lost
                    ev = get.result()
                    if ev is EV.RESYNC:
                        await sock.send_json({"type": "resync", "reason": "this client fell behind: reload the state",
                                              "seq": core.bus.last_seq})
                    else:
                        await sock.send_json({"type": "event", **ev})
                    get = asyncio.ensure_future(q.get())
                if recv in done:
                    msg = recv.result()      # raises on disconnect
                    if msg == "ping" or msg == '{"type":"ping"}':
                        await sock.send_json({"type": "pong", "seq": core.bus.last_seq})
                    recv = asyncio.ensure_future(sock.receive_text())
                if not done:
                    try:                     # IR-2: a revoked or expired token ends the connection
                        tokens.check(first.get("token"), time.monotonic())
                    except A.AuthError:
                        await _close(sock, 4401, "token revoked or expired")
                        break
                    await sock.send_json({"type": "ping", "seq": core.bus.last_seq})
        except (WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
            pass
        finally:
            core.bus.unsubscribe_queue(q)
            for f in (locals().get("get"), locals().get("recv")):
                if f is None:
                    continue
                if not f.done():
                    f.cancel()
                elif not f.cancelled():
                    f.exception()        # retrieved: a closed connection is not an unhandled error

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


def _now() -> str:
    from ..db import utcnow
    return utcnow()
