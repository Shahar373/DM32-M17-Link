# SPDX-License-Identifier: MIT
"""Command line: ``python -m m17link_station_map <command>``.

  serve        run the map (http://127.0.0.1:8417)
  demo         run the map with the simulated network and open the browser
  replay       send a JSONL file (or - for stdin) to a running map, or into the database (--offline)
  validate     check a JSONL file against m17link.location.v1 without storing anything
  maps         list the offline maps, import an .mbtiles file, or pack a z/x/y tile folder (convert)
  export       write the stored history (CSV, JSON, GeoJSON, GPX, KML); needs --yes
  delete-history  delete the stored history of one station or all; needs --yes
  token        show where the ingest token is (and the token with --show)
  check        self-test of the installation (configuration, database, maps)
  paths        print the data, database and map folders
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__, config as cfgmod


def _cfg(a) -> cfgmod.Config:
    return cfgmod.load(Path(a.config) if getattr(a, "config", None) else None,
                       {"data_dir": getattr(a, "data_dir", None), "host": getattr(a, "host", None),
                        "port": getattr(a, "port", None)})


def cmd_serve(a, demo=False) -> int:
    import uvicorn

    from .server import create_app
    cfg = _cfg(a)
    if not cfg.is_loopback():
        print(f"WARNING: listening on {cfg.host}: the page needs the access token (see 'token').", file=sys.stderr)
    app = create_app(cfg, demo=demo or a.demo, demo_scenario=a.scenario)
    url = f"http://{'127.0.0.1' if cfg.is_loopback() else cfg.host}:{cfg.port}/"
    print(f"M17Link Station Map {__version__}  {url}")
    print(f"data folder: {cfg.data_path}")
    if a.open or demo:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level=a.log_level)
    return 0


def cmd_replay(a) -> int:
    from .adapters.base import client_sink, engine_sink
    from .adapters.replay import from_path
    ad = from_path(a.file, realtime=a.realtime, speed=a.speed, keep_times=a.keep_times)
    outcomes: dict[str, int] = {}

    def count(res):
        for r in res:
            o = r.outcome if hasattr(r, "outcome") else r["outcome"]
            outcomes[o] = outcomes.get(o, 0) + 1

    if a.offline:
        from .engine import Engine
        from .store import Store
        cfg = _cfg(a)
        store = Store(cfg.db_path)
        eng = Engine(cfg, store)
        sink = engine_sink(eng)
        stats = ad.run(lambda evs: count(sink(evs)))
        store.close()
    else:
        from .client import StationMapClient, StationMapError
        cfg = _cfg(a)
        token = a.token or (cfg.data_path / "ingest_token").read_text(encoding="utf-8").strip()
        client = StationMapClient(a.url, token)
        sink = client_sink(client)
        try:
            stats = ad.run(lambda evs: count(sink(evs)))
        except StationMapError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
    print(json.dumps({"lines": stats, "outcomes": outcomes}, indent=1))
    return 0


def cmd_validate(a) -> int:
    from .validation import parse_json_event, validate_event
    bad = ok = 0
    stream = sys.stdin if a.file == "-" else open(a.file, encoding="utf-8")
    with stream:
        for i, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                r = validate_event(parse_json_event(line))
            except (ValueError, RecursionError) as e:
                print(f"line {i}: invalid JSON: {e}")
                bad += 1
                continue
            if r.ok:
                ok += 1
                if r.warnings and a.verbose:
                    print(f"line {i}: ok, warnings {r.warnings}")
            else:
                bad += 1
                print(f"line {i}: {r.errors[0][0]}: {r.errors[0][1]}")
    print(f"{ok} valid, {bad} invalid")
    return 1 if bad else 0


def cmd_maps(a) -> int:
    from .mbtiles import MapRegistry, MBTilesError, from_tile_dir, import_file, open_source
    cfg = _cfg(a)
    if a.action == "convert":
        if not a.file or not a.out:
            print("maps convert needs a tile folder and --out file.mbtiles", file=sys.stderr)
            return 2
        try:
            src = from_tile_dir(Path(a.file), Path(a.out), scheme=a.scheme, name=a.name,
                                attribution=a.attribution or "")
        except MBTilesError as e:
            print(f"not converted: {e}", file=sys.stderr)
            return 1
        print(json.dumps(src.info(), indent=1))
        if not a.attribution:
            print("note: no --attribution given; add the licence holder's attribution if the licence requires it",
                  file=sys.stderr)
        return 0
    if a.action == "import":
        if not a.file:
            print("maps import needs a file", file=sys.stderr)
            return 2
        try:
            src = import_file(Path(a.file), cfg.all_map_dirs[0])
        except MBTilesError as e:
            print(f"not imported: {e}", file=sys.stderr)
            return 1
        print(json.dumps(src.info(), indent=1))
        return 0
    if a.action == "info":
        s = open_source(Path(a.file))
        print(json.dumps(s.info(), indent=1))
        return 0 if s.available else 1
    reg = MapRegistry(cfg.all_map_dirs, 1, bundled_dir=cfg.all_map_dirs[-1])
    for m in reg.list():
        flag = "ok " if m["available"] else "BAD"
        print(f"{flag} {m['id']:24} z{m['minzoom']}-{m['maxzoom']:<3} {m['tile_count']:>7} tiles  {m['name']}"
              + ("" if m["available"] else f"  ({m['reason']})"))
    print("map folders: " + ", ".join(str(d) for d in cfg.all_map_dirs))
    return 0


def cmd_export(a) -> int:
    from . import export
    from .store import Store
    if not a.yes:
        print("an export contains locations; add --yes to confirm", file=sys.stderr)
        return 2
    cfg = _cfg(a)
    store = Store(cfg.db_path)
    rows = store.history(a.station)
    calls = {sid: st.callsign for sid, st in store.load_stations().items()}
    body = export.EXPORTERS[a.format](rows, calls)
    store.close()
    Path(a.out).write_text(body, encoding="utf-8")
    print(f"{len(rows)} points -> {a.out}")
    return 0


def cmd_delete_history(a) -> int:
    from .store import Store
    if not a.yes:
        print("add --yes to confirm the deletion", file=sys.stderr)
        return 2
    cfg = _cfg(a)
    store = Store(cfg.db_path)
    n = store.delete_history(a.station)
    store.conn.execute("VACUUM")
    store.close()
    print(f"deleted {n} points")
    return 0


def cmd_token(a) -> int:
    from .server import _token_file
    cfg = _cfg(a)
    p = cfg.data_path / "ingest_token"
    tok = _token_file(p)
    print(f"ingest token file: {p}")
    if a.show:
        print(tok)
    return 0


def cmd_check(a) -> int:
    from .engine import Engine
    from .mbtiles import MapRegistry
    from .store import Store
    cfg = _cfg(a)
    print(f"version {__version__}, python {sys.version.split()[0]}")
    print(f"data folder {cfg.data_path}")
    store = Store(cfg.db_path)
    eng = Engine(cfg, store)
    st = store.stats()
    print(f"database ok: {st['journal_mode']}, {st['stations']} stations, {st['positions']} points"
          + (f", RECOVERED from a damaged file: {st['recovered']['moved']}" if st["recovered"] else ""))
    reg = MapRegistry(cfg.all_map_dirs, 1, bundled_dir=cfg.all_map_dirs[-1])
    avail = [m for m in reg.list() if m["available"]]
    print(f"maps: {len(avail)} available of {len(reg.list())}")
    from .simulation.simulator import Simulator
    evs = Simulator("demo").step(0) + Simulator("demo").step(1)
    print(f"simulator ok, engine ok ({len(eng.stations)} stations loaded)")
    store.close()
    return 0 if avail and evs is not None else 1


def cmd_paths(a) -> int:
    cfg = _cfg(a)
    print(json.dumps({"data": str(cfg.data_path), "database": str(cfg.db_path),
                      "maps": [str(d) for d in cfg.all_map_dirs], "config": str(cfg.data_path / "config.json")},
                     indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m17link-station-map", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--data-dir", help="data folder (default: %%LOCALAPPDATA%%\\M17Link\\StationMap or "
                                          "~/.local/share/m17link-station-map)")
        p.add_argument("--config", help="configuration file (default: <data folder>/config.json)")
        return p

    for name in ("serve", "demo"):
        p = common(sub.add_parser(name))
        p.add_argument("--host")
        p.add_argument("--port", type=int)
        p.add_argument("--demo", action="store_true", help="start the simulated network")
        p.add_argument("--scenario", default="demo")
        p.add_argument("--open", action="store_true", help="open the browser")
        p.add_argument("--log-level", default="warning")
    p = common(sub.add_parser("replay"))
    p.add_argument("file", help="JSONL file, or - for standard input")
    p.add_argument("--url", default="http://127.0.0.1:8417")
    p.add_argument("--token", help="ingest token (default: read from the data folder)")
    p.add_argument("--offline", action="store_true", help="write into the database instead of a running map")
    p.add_argument("--realtime", action="store_true")
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--keep-times", action="store_true", help="keep received_time_utc from the file")
    p = sub.add_parser("validate")
    p.add_argument("file")
    p.add_argument("-v", "--verbose", action="store_true")
    p = common(sub.add_parser("maps"))
    p.add_argument("action", nargs="?", default="list", choices=["list", "import", "info", "convert"])
    p.add_argument("file", nargs="?", help="an .mbtiles file (import, info) or a z/x/y tile folder (convert)")
    p.add_argument("--out", help="convert: the .mbtiles file to write")
    p.add_argument("--scheme", default="xyz", choices=["xyz", "tms"], help="convert: row order of the folder")
    p.add_argument("--name", help="convert: map name")
    p.add_argument("--attribution", help="convert: attribution text required by the tiles' licence")
    p = common(sub.add_parser("export"))
    p.add_argument("--format", default="geojson", choices=["csv", "json", "geojson", "gpx", "kml"])
    p.add_argument("--out", required=True)
    p.add_argument("--station")
    p.add_argument("--yes", action="store_true")
    p = common(sub.add_parser("delete-history"))
    p.add_argument("--station")
    p.add_argument("--yes", action="store_true")
    p = common(sub.add_parser("token"))
    p.add_argument("--show", action="store_true")
    common(sub.add_parser("check"))
    common(sub.add_parser("paths"))
    a = ap.parse_args(argv)
    return {
        "serve": lambda: cmd_serve(a), "demo": lambda: cmd_serve(a, demo=True), "replay": lambda: cmd_replay(a),
        "validate": lambda: cmd_validate(a), "maps": lambda: cmd_maps(a), "export": lambda: cmd_export(a),
        "delete-history": lambda: cmd_delete_history(a), "token": lambda: cmd_token(a),
        "check": lambda: cmd_check(a), "paths": lambda: cmd_paths(a),
    }[a.cmd]()


if __name__ == "__main__":
    sys.exit(main())
