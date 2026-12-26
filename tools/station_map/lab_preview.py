#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run the lab API and the development build of the lab page on 127.0.0.1, with SYNTHETIC data only. For screenshots
and development before S4 mounts the feature. No radio, no authentication (loopback only), no network access.

    (cd gateway/frontend && npx vite build --config src/features/lab/dev/vite.config.ts --outDir /tmp/labdist)
    python tools/station_map/lab_preview.py --web /tmp/labdist --data /tmp/labdata
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in ("gateway/vgw", "host/sdk/python", "station_map", "sdr"):
    sys.path.insert(0, str(ROOT / p))

from fastapi import FastAPI, Response                                  # noqa: E402
from fastapi.staticfiles import StaticFiles                            # noqa: E402

from m17link_vgw.api.routers import lab as lab_routes, maps as map_routes   # noqa: E402
from m17link_vgw.lab import LabService, LabStore                       # noqa: E402


def build_app(web: str | None, data: str, *, sdr: bool = True) -> FastAPI:
    from m17link_station_map.mbtiles import MapRegistry, verify as verify_file
    import m17link_station_map
    os.makedirs(data, exist_ok=True)
    bundled = Path(m17link_station_map.__file__).parent / "data"
    maps = MapRegistry([Path(data) / "maps", bundled], cache_mb=8, bundled_dir=bundled)
    service = LabService(LabStore(os.path.join(data, "lab.sqlite3"), min_free_bytes=0),
                         research_dir=Path(data) / "research" / "s5")
    spectrum, info = None, list
    if sdr:
        try:
            from m17link_sdr.provider import SyntheticProvider, available_providers
            provider = SyntheticProvider()
            provider.start("preview")
            list(provider.samples())
            spectrum, info = (lambda: provider.spectrum()), available_providers
        except Exception as e:                        # noqa: BLE001 - the SDR is optional
            print(f"SDR preview unavailable: {e}", file=sys.stderr)

    app = FastAPI()
    local = {"name": "local", "role": "admin"}
    app.include_router(lab_routes.create_router(service, viewer=lambda: local, admin=lambda: local,
                                                spectrum=spectrum, provider_info=info))
    def verify(source: str):
        s = maps.sources.get(source)
        return None if s is None else verify_file(s.path)

    app.include_router(map_routes.create_router(maps.list, viewer=lambda: local, verify=verify))

    @app.get("/api/v1/maps")
    def map_list():
        return {"sources": maps.list(), "default": maps.default_id(), "online_sources": []}

    @app.get("/tiles/{source}/{z}/{x}/{y}")
    def tile(source: str, z: int, x: int, y: str):
        data_, fmt = maps.tile(source, z, x, int(y.split(".")[0]))
        return Response(status_code=204) if data_ is None else Response(data_, media_type=fmt)

    if web:
        app.mount("/", StaticFiles(directory=web, html=True))
    return app


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--web", help="the built harness directory")
    ap.add_argument("--data", required=True)
    ap.add_argument("--port", type=int, default=8499)
    ap.add_argument("--no-sdr", action="store_true")
    a = ap.parse_args(argv)
    import uvicorn
    uvicorn.run(build_app(a.web, a.data, sdr=not a.no_sdr), host="127.0.0.1", port=a.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
