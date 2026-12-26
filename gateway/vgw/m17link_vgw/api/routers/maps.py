# SPDX-License-Identifier: MIT
"""``/api/v1/maps/offline``: which offline map packages are installed, what they cover and whether they say who made
them and under what terms. S4 mounts it beside the existing ``/api/v1/maps``. Nothing is downloaded here or anywhere
in M17Link: an operator copies a licensed MBTiles file into ``<data>/maps``."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query


def package_status(info: dict) -> dict:
    """An MBTiles source without attribution or a licence statement is usable only after the operator checks it."""
    attribution = (info.get("attribution") or "").strip()
    licence = (info.get("license") or info.get("licence") or "").strip()
    return {"id": info.get("id"), "name": info.get("name"), "available": bool(info.get("available")),
            "bounds": info.get("bounds"), "minzoom": info.get("minzoom"), "maxzoom": info.get("maxzoom"),
            "bundled": bool(info.get("bundled")), "attribution": attribution or None, "licence": licence or None,
            "terms_known": bool(attribution or licence),
            "tiles": info.get("tile_count"), "size_bytes": info.get("size_bytes"), "file": info.get("file"),
            "description": info.get("description") or None,
            "problem": None if info.get("available") else (info.get("reason") or "unavailable")}


def covers(bounds: Optional[list], lat: float, lon: float) -> Optional[bool]:
    """None when the package does not say its bounds (never assumed to cover)."""
    if not bounds or len(bounds) != 4:
        return None
    w, s, e, n = bounds
    return s <= lat <= n and w <= lon <= e


def create_router(list_sources: Callable[[], list], *, viewer: Callable,
                  verify: Optional[Callable[[str], Optional[dict]]] = None) -> APIRouter:
    r = APIRouter(prefix="/api/v1/maps")

    @r.get("/offline")
    def offline(lat: Optional[float] = Query(None, ge=-90, le=90), lon: Optional[float] = Query(None, ge=-180, le=180),
                _=Depends(viewer)):
        out = []
        for info in list_sources():
            s = package_status(info)
            if lat is not None and lon is not None:
                s["covers_point"] = covers(s["bounds"], lat, lon)
            out.append(s)
        return {"packages": out, "any_available": any(p["available"] for p in out)}

    @r.get("/offline/{source}/check")
    def check(source: str, _=Depends(viewer)):
        """Reads the whole package: on request only."""
        out = verify(source) if verify else None
        if out is None:
            raise HTTPException(404, {"error": "no_package", "detail": "no such map package"})
        return out

    return r


# ---- mounting by the gateway ------------------------------------------------------------------------------------------
NAME = "maps"


def build(ctx) -> APIRouter:
    """Read-only package status over the same directories the gateway's own tile route uses."""
    import m17link_station_map
    from m17link_station_map.mbtiles import MapRegistry
    from m17link_station_map.mbtiles import verify as verify_file

    dirs = [Path(ctx.cfg.gateway.data_dir) / "maps", Path(m17link_station_map.__file__).parent / "data"]
    registry = MapRegistry(dirs)

    def verify(source: str):
        s = registry.sources.get(source)
        return None if s is None else verify_file(s.path)

    return create_router(registry.list, viewer=ctx.viewer, verify=verify)
