# SPDX-License-Identifier: MIT
"""The Studio's local service: the CPS router, a few Studio endpoints and the built screens, on 127.0.0.1 only.

Every /api request needs the per-run token (another web page or local user cannot guess it), and the Host header
must be the loopback address (a DNS-rebinding page sends its own name). No CORS headers are sent."""
from __future__ import annotations

import getpass
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from m17link import devlock
from m17link.domain.service import CpsService
from m17link.domain.webapi import build_router

from .. import __version__
from .extensions import update_status

MAX_BODY = 5 * 1024 * 1024
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")


class GatewayBody(BaseModel):
    url: str = Field(max_length=300)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def clean_gateway_url(url: str) -> str | None:
    """http(s)://host[:port][/path] without credentials, query or fragment; "" clears the setting."""
    url = url.strip().rstrip("/")
    if not url:
        return ""
    try:
        p = urllib.parse.urlsplit(url)
        p.port  # raises on a bad port
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.query or p.fragment:
        return None
    return url


def probe_gateway(url: str, timeout: float = 4.0) -> dict:
    """Only the gateway's unauthenticated health endpoint; no token is sent, no redirect is followed."""
    try:
        with urllib.request.build_opener(_NoRedirect).open(url + "/api/v1/health", timeout=timeout) as r:
            d = json.loads(r.read(4096))
        return {"reachable": bool(d.get("ok")), "version": str(d.get("version", ""))[:40]}
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        return {"reachable": False}


def serial_ports() -> list[dict]:
    """Listed, never opened (C4: opening can move control lines, and the data line keys the radio)."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [{"device": p.device, "description": p.description or ""} for p in list_ports.comports()]


def create_app(data_dir: str, *, token: str | None = None, web_dir: str | None = None, simulated: bool = False,
               hosts: set[str] | None = None, on_quit=None) -> FastAPI:
    token = token or secrets.token_urlsafe(32)
    service = CpsService(os.path.join(data_dir, "cps"), simulated=simulated)
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.state.token, app.state.service = token, service
    app.state.last_seen = None
    settings = os.path.join(data_dir, "settings.json")
    allowed = hosts or {"127.0.0.1", "localhost"}

    def load_settings() -> dict:
        try:
            with open(settings, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if host not in allowed:
            return JSONResponse({"error": "forbidden"}, 403)
        if request.url.path.startswith("/api/"):
            given = request.headers.get("x-m17-token", "")
            if not secrets.compare_digest(given.encode(), token.encode()):
                return JSONResponse({"error": "unauthorized"}, 401)
            cl = request.headers.get("content-length")
            if request.method == "POST" and (cl is None or not cl.isdigit() or int(cl) > MAX_BODY):
                return JSONResponse({"error": "too_large"}, 413)
        resp = await call_next(request)
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    def operator():
        try:
            return {"name": getpass.getuser()}
        except (OSError, KeyError):
            return {"name": "studio"}

    app.include_router(build_router(service, viewer=operator, admin=operator))

    @app.get("/api/v1/studio/system")
    def system():
        return {"version": __version__, "simulated": simulated, "data_dir": data_dir, "ports": serial_ports(),
                "leases": [{"key": h["key"], "owner": h["owner"]}
                           for h in devlock.held_locks([devlock.default_run_dir()])],
                "update": update_status()}

    @app.get("/api/v1/studio/gateway")
    def gateway():
        return {"url": load_settings().get("gateway_url", "")}

    @app.post("/api/v1/studio/gateway")
    def set_gateway(body: GatewayBody):
        url = clean_gateway_url(body.url)
        if url is None:
            return JSONResponse({"error": "gateway_url"}, 422)
        os.makedirs(data_dir, exist_ok=True)
        with open(settings, "w", encoding="utf-8") as f:
            json.dump({**load_settings(), "gateway_url": url}, f)
        return {"url": url}

    @app.post("/api/v1/studio/gateway/test")
    def test_gateway():
        url = load_settings().get("gateway_url")
        return probe_gateway(url) if url else {"reachable": False}

    @app.post("/api/v1/studio/alive")
    def alive():
        app.state.last_seen = time.monotonic()
        return {"ok": True}

    @app.post("/api/v1/studio/quit")
    def quit_():
        if on_quit:
            on_quit()
        return {"ok": True}

    if web_dir:
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
    return app
