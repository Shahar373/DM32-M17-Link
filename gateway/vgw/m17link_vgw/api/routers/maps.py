# SPDX-License-Identifier: MIT
"""``/api/v1/maps/offline``: which offline map packages are installed, what they cover and whether they say who made
them and under what terms. S4 mounts it beside the existing ``/api/v1/maps``. Nothing is downloaded here or anywhere
in M17Link: an operator copies a licensed MBTiles file into ``<data>/maps``."""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import APIRouter, Depends, Query


def package_status(info: dict) -> dict:
    """An MBTiles source without attribution or a licence statement is usable only after the operator checks it."""
    attribution = (info.get("attribution") or "").strip()
    licence = (info.get("license") or info.get("licence") or "").strip()
    return {"id": info.get("id"), "name": info.get("name"), "available": bool(info.get("available")),
            "bounds": info.get("bounds"), "minzoom": info.get("minzoom"), "maxzoom": info.get("maxzoom"),
            "bundled": bool(info.get("bundled")), "attribution": attribution or None, "licence": licence or None,
            "terms_known": bool(attribution or licence)}


def covers(bounds: Optional[list], lat: float, lon: float) -> Optional[bool]:
    """None when the package does not say its bounds (never assumed to cover)."""
    if not bounds or len(bounds) != 4:
        return None
    w, s, e, n = bounds
    return s <= lat <= n and w <= lon <= e


def create_router(list_sources: Callable[[], list], *, viewer: Callable) -> APIRouter:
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

    return r
