# SPDX-License-Identifier: MIT
"""HTTP / WebSocket server (FastAPI).

Security model (local application):

* Bound to 127.0.0.1 by default. The ``Host`` header must name this machine (DNS-rebinding guard); the WebSocket
  ``Origin`` must be this server.
* **Ingest** (``POST /api/v1/events``, ``WS /api/v1/ingest``) needs the ingest token (``Authorization: Bearer``),
  kept in ``<data>/ingest_token`` (user-only file). Events must also come from an allow-listed source.
* **Changes made by the page** (delete, export, import, settings, simulation) need the per-process UI token, which
  is embedded in the page only (an anti-CSRF token). When the server is bound to another address than loopback the
  page itself needs the access token (``/login?key=...``), for example on the future home station.
"""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, export, geo, timeutil
from .config import Config
from .engine import Engine
from .mbtiles import MapRegistry, MBTilesError, import_file
from .model import SCHEMA_VERSION, STATUSES
from .privacy import SharingState, redacted_diagnostics
from .simulation.runner import SimulationRunner
from .store import Store

WEB_DIR = Path(__file__).resolve().parent / "web"
SCHEMA_FILE = Path(__file__).resolve().parent / "schema" / "m17link.location.v1.schema.json"
MAX_INGEST_BODY = 1024 * 1024
MAX_UPLOAD = 512 * 1024 * 1024
UI_SETTINGS_KEYS = {"thresholds", "history", "reference", "coord_format", "units", "language", "theme", "online_maps"}
# https://operations.osmfoundation.org/policies/tiles/ : attribution, a Referer, browser caching, no bulk download.
OSM_SOURCE = {"id": "osm-streets", "name": "OpenStreetMap", "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
              "attribution": "\u00a9 OpenStreetMap contributors", "maxzoom": 19, "kind": "streets", "builtin": True}


def _token_file(path: Path) -> str:
    if path.is_file():
        tok = path.read_text(encoding="utf-8").strip()
        if len(tok) >= 32:
            return tok
    tok = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(tok + "\n")
    return tok


class Hub:
    """Live connections of pages; deltas are coalesced and sent every ``broadcast_interval_s``."""

    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.sent = 0
        self.dropped = 0

    async def send_all(self, msg: dict) -> None:
        if not self.clients:
            return
        data = json.dumps(msg, separators=(",", ":"))
        dead = []
        for ws in list(self.clients):
            try:
                await asyncio.wait_for(ws.send_text(data), timeout=2.0)
                self.sent += 1
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.dropped += 1
            self.clients.discard(ws)


def create_app(cfg: Config, *, demo: bool = False, demo_scenario: str = "demo") -> FastAPI:
    cfg.data_path.mkdir(parents=True, exist_ok=True)
    (cfg.data_path / "maps").mkdir(exist_ok=True)
    store = Store(cfg.db_path)
    saved = store.get_setting("ui", {}) or {}
    _apply_settings(cfg, saved)
    engine = Engine(cfg, store)
    maps = MapRegistry(cfg.all_map_dirs, cfg.tile_cache_mb, bundled_dir=cfg.all_map_dirs[-1])
    sharing = SharingState()
    runner = SimulationRunner(engine)
    hub = Hub()
    ingest_token = _token_file(cfg.data_path / "ingest_token")
    ui_token = secrets.token_urlsafe(24)
    diag_salt = secrets.token_hex(8)
    started = time.time()
    tasks: list[asyncio.Task] = []
    perf = {"broadcast_ms_max": 0.0, "broadcast_ms_last": 0.0, "deltas": 0}

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks.append(asyncio.create_task(_broadcaster()))
        tasks.append(asyncio.create_task(_maintenance()))
        if demo:
            await runner.control("start", scenario=demo_scenario)
        try:
            yield
        finally:
            await runner.shutdown()
            for t in tasks:
                t.cancel()
            for t in tasks:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await t
            maps_close()
            store.close()

    def maps_close():
        for s in maps.sources.values():
            s.close()

    app = FastAPI(title="M17Link Station Map", version=__version__, lifespan=lifespan, docs_url=None,
                  redoc_url=None, openapi_url="/api/v1/openapi.json")
    app.state.engine = engine
    app.state.store = store
    app.state.maps = maps
    app.state.runner = runner
    app.state.ingest_token = ingest_token
    app.state.ui_token = ui_token
    app.state.cfg = cfg
    app.state.hub = hub

    allowed_hosts = {"localhost", "127.0.0.1", "[::1]", "::1", "testserver"}
    if not cfg.is_loopback():
        allowed_hosts.add(cfg.host)
    allowed_hosts.update(str(h).lower() for h in cfg.extra_hosts or [])
    frame_ancestors = " ".join(o for o in (str(x).rstrip("/") for x in cfg.frame_ancestors or [])
                               if re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?", o))
    access_required = cfg.need_ui_token()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        hh = (request.headers.get("host") or "").lower()
        host = hh.split("]")[0] + "]" if hh.startswith("[") else hh.split(":")[0]
        if host not in allowed_hosts and cfg.is_loopback():
            return PlainTextResponse("host not allowed", status_code=421)
        if access_required and request.url.path not in ("/login",) and not request.url.path.startswith(
                "/api/v1/events") and not _has_access(request):
            return PlainTextResponse("access token required: open /login?key=<token from the data folder>",
                                     status_code=401)
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path == "/" or request.url.path.endswith(".html"):
            resp.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: blob:" + _online_img_src(cfg) +
                "; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self' ws: wss:; "
                "frame-ancestors 'self'" + (" " + frame_ancestors if frame_ancestors else ""))
        return resp

    def _has_access(request: Request) -> bool:
        c = request.cookies.get("m17map_access", "")
        a = request.headers.get("authorization", "")
        return hmac.compare_digest(c, ingest_token) or hmac.compare_digest(a, f"Bearer {ingest_token}")

    def require_ui(request: Request) -> None:
        tok = request.headers.get("x-m17map-ui", "")
        if not hmac.compare_digest(tok, ui_token):
            raise HTTPException(403, "this action is only accepted from the Station Map page")

    def require_ingest(request: Request) -> None:
        a = request.headers.get("authorization", "")
        if not hmac.compare_digest(a, f"Bearer {ingest_token}"):
            raise HTTPException(401, "ingest token required (Authorization: Bearer <token>)")

    # ---- page ---------------------------------------------------------------------------------------------
    @app.get("/login")
    async def login(key: str = ""):
        if not hmac.compare_digest(key, ingest_token):
            return PlainTextResponse("wrong key", status_code=403)
        r = HTMLResponse('<meta http-equiv="refresh" content="0;url=/">')
        r.set_cookie("m17map_access", ingest_token, httponly=True, samesite="strict")
        return r

    @app.get("/", response_class=HTMLResponse)
    async def index():
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("__UI_TOKEN__", ui_token), headers={"Cache-Control": "no-store"})

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    # ---- info ---------------------------------------------------------------------------------------------
    def info() -> dict:
        h = cfg.history
        return {
            "app": "M17Link Station Map", "version": __version__, "schema": SCHEMA_VERSION,
            "time": timeutil.iso(timeutil.now()), "uptime_s": round(time.time() - started),
            "thresholds": cfg.to_dict()["thresholds"], "statuses": list(STATUSES),
            "history": {"real_enabled": h.real_enabled, "simulation_enabled": h.simulation_enabled,
                        "retention_hours": h.retention_hours, "max_points_per_station": h.max_points_per_station},
            "station_retention": {k: getattr(cfg.retention, k) for k in
                                  ("archive_inactive_days", "delete_inactive_days",
                                   "simulation_delete_inactive_hours")},
            "maps": maps.list(), "default_map": maps.default_id(),
            "online_sources": _online_sources(cfg), "online_maps": cfg.online_maps,
            "sharing": sharing.to_dict(), "simulation": runner.status(),
            "settings": store.get_setting("ui", {}) or {},
            "allowed_sources": cfg.allowed_sources, "simulation_allowed": engine.allow_simulation,
            "loopback": cfg.is_loopback(),
        }

    @app.get("/api/v1/health")
    async def health():
        return {"ok": True, "version": __version__, "schema": SCHEMA_VERSION}

    @app.get("/api/v1/info")
    async def get_info():
        return info()

    @app.get("/api/v1/schema")
    async def schema():
        return FileResponse(SCHEMA_FILE, media_type="application/schema+json")

    @app.get("/api/v1/stations")
    async def stations():
        return {"time_t": timeutil.now(), "stations": engine.snapshot(), "summary": engine.summary()}

    @app.get("/api/v1/stations-archive")
    async def stations_archive(limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)):
        """K18: stations archived after a long silence (kept in the database, not on the map)."""
        rows, total = await asyncio.to_thread(store.archived, limit, offset)
        now = timeutil.now()
        return {"total": total, "offset": offset, "stations": [{**engine.view(st, now), "archived": True}
                                                               for st in rows],
                "policy": {k: getattr(cfg.retention, k) for k in
                           ("archive_inactive_days", "delete_inactive_days", "simulation_delete_inactive_hours")}}

    @app.get("/api/v1/stations/{station_id}")
    async def station(station_id: str):
        st = engine.stations.get(station_id)
        if st is None:
            arch = await asyncio.to_thread(store.load_archived, station_id)
            if arch is None:
                raise HTTPException(404, "no such station")
            return {**engine.view(arch), "archived": True}
        return engine.view(st)

    @app.post("/api/v1/stations/{station_id}/restore")
    async def restore_station(station_id: str, request: Request):
        require_ui(request)
        if not await asyncio.to_thread(engine.restore_archived, station_id):
            raise HTTPException(404, "no such archived station")
        return {"ok": True}

    @app.post("/api/v1/stations/{station_id}/favorite")
    async def favorite(station_id: str, request: Request):
        require_ui(request)
        body = await _json(request, 1024)
        if not engine.set_favorite(station_id, bool(body.get("favorite"))):
            raise HTTPException(404, "no such station")
        return {"ok": True}

    @app.delete("/api/v1/stations/{station_id}")
    async def delete_station(station_id: str, request: Request):
        require_ui(request)
        if not await asyncio.to_thread(engine.delete_station, station_id):
            raise HTTPException(404, "no such station")
        return {"ok": True}

    @app.post("/api/v1/stations/merge")
    async def merge(request: Request):
        require_ui(request)
        body = await _json(request, 1024)
        try:
            ok = await asyncio.to_thread(engine.merge_station, str(body.get("old", "")), str(body.get("new", "")))
        except ValueError as e:
            raise HTTPException(400, str(e))
        if not ok:
            raise HTTPException(409, "both stations must exist, differ, and both be real or both simulated")
        return {"ok": True}

    @app.get("/api/v1/sources")
    async def sources():
        now = timeutil.now()
        out = {}
        for k, v in engine.sources.items():
            age = None if v["last_event"] is None else now - v["last_event"]
            out[k] = {**v, "allowed": engine.is_source_allowed(k, v.get("simulation", False)),
                      "last_event_age_s": age,
                      "connected": age is not None and age < max(30.0, cfg.thresholds.recent_s)}
        return out

    # ---- history ------------------------------------------------------------------------------------------
    @app.get("/api/v1/history")
    async def history(station_id: str | None = None, start: float | None = None, end: float | None = None,
                      simplify_m: float = Query(0, ge=0, le=10000), limit: int = Query(200000, ge=1, le=1000000)):
        rows = await asyncio.to_thread(store.history, station_id, start, end, limit)
        if simplify_m > 0:
            rows = _simplify(rows, simplify_m)
        return {"points": [[r["station_id"], r["t"], r["lat"], r["lon"], r["speed"], r["heading"], r["late"],
                            r["channel"], r["receiver_id"], r["alt"]] for r in rows],
                "columns": ["station_id", "t", "lat", "lon", "speed", "heading", "late", "channel", "receiver_id",
                            "alt"]}

    @app.get("/api/v1/history/bounds")
    async def history_bounds():
        lo, hi, n = await asyncio.to_thread(store.history_bounds)
        return {"start_t": lo, "end_t": hi, "points": n}

    @app.delete("/api/v1/history")
    async def delete_history(request: Request, station_id: str | None = None, confirm: bool = False):
        require_ui(request)
        if not confirm:
            raise HTTPException(400, "confirm=true is required")
        n = await asyncio.to_thread(engine.delete_history, station_id)
        return {"deleted": n}

    # ---- export / import ----------------------------------------------------------------------------------
    @app.get("/api/v1/export")
    async def do_export(request: Request, format: str = "geojson", station_id: str | None = None,
                        start: float | None = None, end: float | None = None, confirm: bool = False,
                        ui: str = ""):
        if not hmac.compare_digest(ui, ui_token):
            require_ui(request)
        if not confirm:
            raise HTTPException(400, "exports contain locations: confirm=true is required")
        if format not in export.FORMATS:
            raise HTTPException(400, f"format must be one of {sorted(export.FORMATS)}")
        rows = await asyncio.to_thread(store.history, station_id, start, end, 2_000_000)
        if not rows:  # no history: export current positions only
            rows = [_current_row(v) for v in engine.snapshot() if v["position"]
                    and (station_id is None or v["station_id"] == station_id)]
        calls = {sid: st.callsign for sid, st in engine.stations.items()}
        body = export.EXPORTERS[format](rows, calls)
        mime, ext = export.FORMATS[format]
        name = f"m17link-stations-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.{ext}"
        return Response(body, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/api/v1/import")
    async def do_import(request: Request, filename: str = ""):
        require_ui(request)
        data = await _body(request, export.MAX_IMPORT_BYTES)
        try:
            events, errors = await asyncio.to_thread(export.parse_import, data, filename)
        except export.ImportError_ as e:
            raise HTTPException(400, str(e))
        outcomes: dict[str, int] = {}
        for i in range(0, len(events), 2000):
            for r in await asyncio.to_thread(engine.ingest_many, events[i:i + 2000], "import"):
                outcomes[r.outcome] = outcomes.get(r.outcome, 0) + 1
        return {"events": len(events), "outcomes": outcomes, "parse_errors": errors}

    # ---- ingest -------------------------------------------------------------------------------------------
    @app.post("/api/v1/events")
    async def ingest(request: Request):
        require_ingest(request)
        data = await _body(request, MAX_INGEST_BODY)
        items = _parse_items(data)
        res = await asyncio.to_thread(engine.ingest_many, items, "http")
        return {"results": [r.to_dict() for r in res]}

    @app.websocket("/api/v1/ingest")
    async def ws_ingest(ws: WebSocket):
        auth = ws.headers.get("authorization", "")
        if not hmac.compare_digest(auth, f"Bearer {ingest_token}"):
            await ws.close(code=4401)
            return
        await ws.accept()
        try:
            while True:
                text = await ws.receive_text()
                if len(text) > MAX_INGEST_BODY:
                    await ws.send_json({"error": "message too large"})
                    continue
                try:
                    items = _parse_items(text.encode())
                except HTTPException as e:
                    await ws.send_json({"error": e.detail})
                    continue
                res = await asyncio.to_thread(engine.ingest_many, items, "websocket")
                counts: dict[str, int] = {}
                for r in res:
                    counts[r.outcome] = counts.get(r.outcome, 0) + 1
                await ws.send_json({"accepted": len(res), "outcomes": counts,
                                    "errors": [r.to_dict() for r in res if r.errors][:20]})
        except WebSocketDisconnect:
            pass

    # ---- live updates for the page ------------------------------------------------------------------------
    @app.websocket("/api/v1/live")
    async def live(ws: WebSocket):
        origin = ws.headers.get("origin")
        host = ws.headers.get("host", "")
        o_net = origin.split("://", 1)[-1] if origin else ""
        o_host = o_net.split("]")[0] + "]" if o_net.startswith("[") else o_net.split(":")[0]
        loop_ok = cfg.is_loopback() and o_host.lower() in allowed_hosts
        if origin and o_net != host and not loop_ok:
            await ws.close(code=4403)
            return
        if access_required and not hmac.compare_digest(ws.cookies.get("m17map_access", ""), ingest_token):
            await ws.close(code=4401)
            return
        await ws.accept()
        await ws.send_text(json.dumps({"type": "snapshot", "time_t": timeutil.now(), "stations": engine.snapshot(),
                                       "summary": engine.summary(), "simulation": runner.status()},
                                      separators=(",", ":")))
        hub.clients.add(ws)
        try:
            while True:
                msg = await ws.receive_text()
                if len(msg) > 4096:
                    continue
                with contextlib.suppress(ValueError, TypeError):
                    m = json.loads(msg)
                    if m.get("type") == "ping":
                        await ws.send_text(json.dumps({"type": "pong", "t": m.get("t"), "server_t": timeutil.now()}))
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)

    async def _broadcaster():
        last_summary = 0.0
        while True:
            await asyncio.sleep(cfg.broadcast_interval_s)
            try:
                t0 = time.perf_counter()
                changed, removed = engine.take_changes()
                now = time.monotonic()
                if changed or removed or now - last_summary > 1.0:
                    last_summary = now
                    await hub.send_all({"type": "delta", "time_t": timeutil.now(), "stations": changed,
                                        "removed": removed, "summary": engine.summary(),
                                        "simulation": {"state": runner.state,
                                                       "scenario": runner.params["scenario"]}})
                    if changed:
                        perf["deltas"] += 1
                perf["broadcast_ms_last"] = (time.perf_counter() - t0) * 1000
                perf["broadcast_ms_max"] = max(perf["broadcast_ms_max"], perf["broadcast_ms_last"])
            except Exception:  # never let the broadcaster die
                await asyncio.sleep(1.0)

    async def _maintenance():
        while True:
            await asyncio.sleep(60)
            with contextlib.suppress(Exception):
                await asyncio.to_thread(engine.maintenance)

    # ---- maps ---------------------------------------------------------------------------------------------
    @app.get("/api/v1/maps")
    async def list_maps():
        return {"maps": maps.list(), "default": maps.default_id(), "cache": maps.cache.stats(),
                "folders": [str(d) for d in cfg.all_map_dirs[:-1]]}

    @app.post("/api/v1/maps/rescan")
    async def rescan(request: Request):
        require_ui(request)
        return {"maps": await asyncio.to_thread(maps.rescan)}

    @app.post("/api/v1/maps/import")
    async def import_map(request: Request, filename: str = "upload.mbtiles"):
        require_ui(request)
        data = await _body(request, MAX_UPLOAD)
        name = Path(filename).name or "upload.mbtiles"
        tmp = cfg.data_path / "maps" / f".upload-{secrets.token_hex(4)}.mbtiles"
        tmp.write_bytes(data)
        try:
            src = await asyncio.to_thread(import_file, tmp, cfg.data_path / "maps", Path(name).stem)
        except MBTilesError as e:
            raise HTTPException(400, str(e))
        finally:
            tmp.unlink(missing_ok=True)
        await asyncio.to_thread(maps.rescan)
        return {"imported": src.info()}

    @app.get("/tiles/{source_id}/{z}/{x}/{y}.{ext}")
    async def tile(source_id: str, z: int, x: int, y: int, ext: str):
        data, mime = maps.tile(source_id, z, x, y)
        if data is None:
            return Response(status_code=404, headers={"Cache-Control": "max-age=60", "X-Tile": "missing"})
        return Response(data, media_type=mime, headers={"Cache-Control": "max-age=86400"})

    # ---- settings, sharing, bookmarks, simulation, geo ----------------------------------------------------
    @app.get("/api/v1/settings")
    async def get_settings():
        return store.get_setting("ui", {}) or {}

    @app.post("/api/v1/settings")
    async def set_settings(request: Request):
        require_ui(request)
        body = await _json(request, 16384)
        cur = store.get_setting("ui", {}) or {}
        for k, v in body.items():
            if k in UI_SETTINGS_KEYS:
                cur[k] = v
        if "online_maps" in body and not isinstance(body["online_maps"], bool):
            raise HTTPException(400, "online_maps must be true or false")
        try:
            _apply_settings(cfg, cur)
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))
        store.set_setting("ui", cur)
        return info()

    @app.get("/api/v1/sharing")
    async def get_sharing():
        return sharing.to_dict()

    @app.post("/api/v1/sharing")
    async def set_sharing(request: Request):
        require_ui(request)
        body = await _json(request, 1024)
        try:
            return sharing.set(bool(body.get("enabled")), body.get("confirm"))
        except PermissionError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/v1/bookmarks")
    async def bookmarks():
        return store.bookmarks()

    @app.post("/api/v1/bookmarks")
    async def add_bookmark(request: Request):
        require_ui(request)
        b = await _json(request, 2048)
        try:
            lat, lon = geo.check(b.get("lat"), b.get("lon"))
            zoom = int(b.get("zoom", 10))
            name = str(b.get("name", "")).strip()[:64] or f"{lat:.4f}, {lon:.4f}"
        except (geo.GeoError, TypeError, ValueError) as e:
            raise HTTPException(400, str(e))
        return {"id": store.add_bookmark(name, lat, lon, max(0, min(zoom, 22)))}

    @app.delete("/api/v1/bookmarks/{bid}")
    async def del_bookmark(bid: int, request: Request):
        require_ui(request)
        return {"ok": store.delete_bookmark(bid)}

    @app.get("/api/v1/sim")
    async def sim_status():
        return runner.status()

    @app.post("/api/v1/sim")
    async def sim_control(request: Request):
        require_ui(request)
        b = await _json(request, 2048)
        if not engine.allow_simulation:
            raise HTTPException(403, "simulation is disabled in the configuration")
        try:
            return await runner.control(str(b.get("action", "")), scenario=b.get("scenario"), seed=b.get("seed"),
                                        stations=b.get("stations"), interval_s=b.get("interval_s"),
                                        speed=b.get("speed"))
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))

    @app.get("/api/v1/geo/measure")
    async def measure(lat1: float, lon1: float, lat2: float, lon2: float):
        try:
            return {"distance_m": geo.distance_m(lat1, lon1, lat2, lon2),
                    "bearing_deg": geo.bearing_deg(lat1, lon1, lat2, lon2),
                    "reverse_bearing_deg": geo.bearing_deg(lat2, lon2, lat1, lon1),
                    "method": "WGS-84 geodesic (Vincenty), initial great-circle bearing"}
        except geo.GeoError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/v1/diagnostics")
    async def diagnostics(full: bool = False, request: Request = None):  # type: ignore[assignment]
        d = redacted_diagnostics(engine, store, maps, cfg, diag_salt)
        d["server"] = {"version": __version__, "uptime_s": round(time.time() - started),
                       "live_clients": len(hub.clients), "messages_sent": hub.sent, "clients_dropped": hub.dropped,
                       **{k: round(v, 2) if isinstance(v, float) else v for k, v in perf.items()},
                       "sim_tick_ms_max": round(runner.tick_ms_max, 2)}
        d["database"]["recovery"] = store.recovered and {"moved": store.recovered["moved"],
                                                         "reason": store.recovered["reason"][:120]}
        return d

    return app


def _online_sources(cfg: Config) -> list[dict]:
    """The online tile layers the page may offer: the operator's own, plus OpenStreetMap after the opt-in."""
    out = [{"id": s.get("id"), "name": s.get("name"), "url": s.get("url"), "attribution": s.get("attribution", ""),
            "maxzoom": s.get("maxzoom", 19), "kind": s.get("kind", "streets"), "builtin": False}
           for s in cfg.online_tile_sources if str(s.get("url", "")).startswith("https://")]
    if cfg.online_maps and not any(s["id"] == OSM_SOURCE["id"] for s in out):
        out.insert(0, dict(OSM_SOURCE))
    return out


def _online_img_src(cfg: Config) -> str:
    hosts = []
    for s in _online_sources(cfg):
        host = str(s["url"])[8:].split("/", 1)[0].replace("{s}", "*")
        if re.fullmatch(r"[A-Za-z0-9*.\-]+(:\d{1,5})?", host):  # nothing else may reach the CSP header
            hosts.append("https://" + host)
    return (" " + " ".join(dict.fromkeys(hosts))) if hosts else ""


def _apply_settings(cfg: Config, s: dict) -> None:
    th = s.get("thresholds")
    if isinstance(th, dict):
        c, r, st = float(th.get("current_s", 30)), float(th.get("recent_s", 120)), float(th.get("stale_s", 600))
        if not 0 < c < r < st <= 30 * 86400:
            raise ValueError("thresholds must satisfy 0 < current < recent < stale")
        cfg.thresholds.current_s, cfg.thresholds.recent_s, cfg.thresholds.stale_s = c, r, st
    if "online_maps" in s:
        if not isinstance(s["online_maps"], bool):
            raise ValueError("online_maps must be true or false")
        cfg.online_maps = s["online_maps"]
    h = s.get("history")
    if isinstance(h, dict):
        if "real_enabled" in h:
            cfg.history.real_enabled = bool(h["real_enabled"])
        if "simulation_enabled" in h:
            cfg.history.simulation_enabled = bool(h["simulation_enabled"])
        if "retention_hours" in h:
            v = float(h["retention_hours"])
            if not 0.01 <= v <= 24 * 365:
                raise ValueError("retention_hours must be within 0.01..8760")
            cfg.history.retention_hours = v


def _simplify(rows: list[dict], tol: float) -> list[dict]:
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["station_id"], []).append(r)
    out = []
    for pts in by.values():
        keep = geo.simplify_track([(p["lat"], p["lon"]) for p in pts], tol)
        out.extend(pts[i] for i in keep)
    out.sort(key=lambda r: r["t"])
    return out


def _current_row(v: dict) -> dict:
    p = v["position"]
    return {"station_id": v["station_id"], "t": p["time_t"], "fix_time": p["fix_time_t"],
            "received_time": p["received_time_t"], "lat": p["lat"], "lon": p["lon"], "alt": p["alt"],
            "speed": p["speed"], "heading": p["heading"], "accuracy": p["accuracy"], "receiver_id": p["receiver_id"],
            "channel": p["channel"], "source": p["source"], "simulation": int(v["simulation"]), "late": 0}


async def _body(request: Request, limit: int) -> bytes:
    cl = request.headers.get("content-length")
    if cl is not None:
        try:
            if int(cl) > limit:
                raise HTTPException(413, "body too large")
        except ValueError:
            raise HTTPException(400, "bad content-length")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, "body too large")
    return bytes(buf)


async def _json(request: Request, limit: int) -> dict:
    data = await _body(request, limit)
    try:
        obj = json.loads(data or b"{}")
    except ValueError:
        raise HTTPException(400, "invalid JSON")
    if not isinstance(obj, dict):
        raise HTTPException(400, "a JSON object is required")
    return obj


def _parse_items(data: bytes) -> list[Any]:
    from .validation import parse_json_event
    text = data.decode("utf-8", errors="replace").strip()
    if not text:
        raise HTTPException(400, "empty body")
    if text.startswith("["):
        try:
            items = json.loads(text)
        except ValueError:
            raise HTTPException(400, "invalid JSON")
        if len(items) > 5000:
            raise HTTPException(413, "at most 5000 events per request")
        return items
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) > 5000:
        raise HTTPException(413, "at most 5000 events per request")
    out: list[Any] = []
    for ln in lines:
        try:
            out.append(parse_json_event(ln))
        except (ValueError, RecursionError):
            out.append(None)  # counted as rejected (not_object) by the engine
    return out
