# SPDX-License-Identifier: MIT
"""m17link-gateway command line.

  run           start the gateway (config: --config or /etc/m17link-gateway/gateway.toml)
  demo          the offline demo: simulated radios, mock Telegram, dashboard (nothing leaves this computer)
  demo-check    every offline scenario, headless, with a pass/fail report
  check-config  validate a configuration file
  example-config  print a commented configuration
  init-db       create or migrate the database
  token create NAME ROLE [--ttl-days N] | token list | token revoke PREFIX
  backup DEST | restore SRC (the gateway must be stopped)
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import threading

from m17link import location_policy
from m17link.location_policy import LocationPolicy
from . import __version__
from . import auth as A
from . import config as C
from . import db as D

DEFAULT_CONFIG = "/etc/m17link-gateway/gateway.toml"


def _cfg(path: str | None) -> C.Config:
    if path is None and os.path.exists(DEFAULT_CONFIG):
        path = DEFAULT_CONFIG
    return C.load(path)


def _db(cfg: C.Config) -> D.Database:
    os.makedirs(cfg.gateway.data_dir, mode=0o750, exist_ok=True)
    return D.Database(os.path.join(cfg.gateway.data_dir, "gateway.sqlite3"))


def sd_notify(msg: str) -> None:
    """systemd Type=notify (no dependency): READY=1, STOPPING=1, WATCHDOG=1."""
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(addr)
            s.send(msg.encode())
    except OSError:
        pass


def serve(gw, host: str, port: int, banner: str = "") -> int:
    import contextlib
    import signal

    import uvicorn

    from .web.server import create_app

    class _Server(uvicorn.Server):
        """SIGTERM/SIGINT end the serve loop and return here, so the gateway closes its database and radio
        (uvicorn's own handler re-raises the signal after shutdown, which would skip that)."""

        @contextlib.contextmanager
        def capture_signals(self):
            def stop(signum, frame):
                self.should_exit = True
            old = {sig: signal.signal(sig, stop) for sig in (signal.SIGTERM, signal.SIGINT)}
            try:
                yield
            finally:
                for sig, h in old.items():
                    signal.signal(sig, h)

    app = create_app(gw)
    server = _Server(uvicorn.Config(app, host=host, port=port, log_level="warning", access_log=False,
                                           ws_ping_interval=None, lifespan="off"))
    stop_wd = threading.Event()

    def watchdog():
        while not stop_wd.wait(10):
            if gw.core.health()["pump_alive"]:
                sd_notify("WATCHDOG=1")

    threading.Thread(target=watchdog, daemon=True, name="sd-watchdog").start()
    if banner:
        print(banner, flush=True)
    sd_notify("READY=1")
    try:
        server.run()
    finally:
        sd_notify("STOPPING=1")
        stop_wd.set()
        gw.stop()
    return 0


def cmd_run(a) -> int:
    from .app import Gateway
    cfg = _cfg(a.config)
    gw = Gateway(cfg)
    print(f"m17link-gateway {__version__}: radio {cfg.radio.transport}"
          f"{' (SIMULATION)' if cfg.simulated else ''}, http://{cfg.api.bind}:{cfg.api.port}/", flush=True)
    return serve(gw, cfg.api.bind, cfg.api.port)


def cmd_demo(a) -> int:
    from .app import Gateway
    from .demo import demo_config, open_station_files
    data = a.data_dir or os.path.abspath("gateway-demo-data")
    cfg = demo_config(data, auto=a.auto, port=a.port)
    gw = Gateway(cfg)
    open_station_files(gw)       # files and voice sent to any simulated station are acknowledged
    tok = A.create_token(gw.db, "demo-admin", "admin")
    url = f"http://127.0.0.1:{a.port}/#token={tok}"
    if a.token_file:
        fd = os.open(a.token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(tok + "\n")
    banner = ("M17Link Gateway OFFLINE DEMO (SIMULATION: no radio, no RF, no Internet; Telegram is a mock)\n"
              f"Dashboard: {url}\nData: {data}\nCtrl+C stops it.")
    if a.scenario:
        from .demo import run_scenario
        threading.Thread(target=run_scenario, args=(gw,), daemon=True, name="demo-scenario").start()
    return serve(gw, "127.0.0.1", a.port, banner)


def cmd_check(a) -> int:
    try:
        cfg = _cfg(a.config)
    except C.ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    print(f"ok: radio {cfg.radio.transport}, api {cfg.api.bind}:{cfg.api.port}, telegram "
          f"{'on (' + cfg.telegram.mode + ')' if cfg.telegram.enabled else 'off'}")
    return 0


def cmd_init_db(a) -> int:
    db = _db(_cfg(a.config))
    print(f"database schema v{db.version()} at {db.path}")
    db.close()
    return 0


def cmd_token(a) -> int:
    db = _db(_cfg(a.config))
    try:
        if a.action == "create":
            if not a.name or a.role not in A.ROLES:
                print("token create NAME admin|operator|viewer", file=sys.stderr)
                return 2
            cfg = _cfg(a.config)
            ttl = cfg.api.token_ttl_days if a.ttl_days is None else a.ttl_days
            try:
                print(A.create_token(db, a.name, a.role, ttl_days=ttl or None,
                                     max_ttl_days=cfg.api.token_max_ttl_days if ttl else None))
            except A.AuthError as e:
                print(f"token create: {e}", file=sys.stderr)
                return 2
            print("Shown once: keep it somewhere safe.", file=sys.stderr)
        elif a.action == "list":
            for t in A.list_tokens(db):
                state = ("  REVOKED" if t["revoked"] else "  EXPIRED" if A.expired(t["expires_at"]) else "")
                legacy = "  LEGACY (grace after upgrade: replace it)" if t.get("legacy_grace") and not state else ""
                print(f"{t['prefix']}  {t['name']:<16} {t['role']:<9} created {t['created_at']} last used "
                      f"{t['last_used'] or '-'} expires {t['expires_at'] or 'no expiry'}{state}{legacy}")
        elif a.action == "revoke":
            print(f"revoked {A.revoke(db, a.name)} token(s)")
    finally:
        db.close()
    return 0


def cmd_backup(a) -> int:
    cfg = _cfg(a.config)
    if a.include_positions and not a.whole_local:
        said = LocationPolicy(export_coordinates=cfg.location.export_coordinates is True)
        if not location_policy.load(cfg.gateway.data_dir, default=said).export_coordinates:
            print("location_export_off: exporting coordinates is switched off. Without --include-positions the backup has none.",
                  file=sys.stderr)
            return 2
    db = _db(cfg)
    info = db.backup(a.dest, positions=a.whole_local or a.include_positions)
    db.close()
    print(f"backup {a.dest}: {info['bytes']} bytes, integrity {info['integrity']}, "
          f"contains_coordinates {str(info['contains_coordinates']).lower()}")
    return 0


def cmd_restore(a) -> int:
    cfg = _cfg(a.config)
    info = D.restore(a.src, os.path.join(cfg.gateway.data_dir, "gateway.sqlite3"))
    print(f"restored schema v{info['schema']}; the previous database is kept as {info['previous']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="m17link-gateway", description="Headless M17Link Gateway")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--config", "-c")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run").set_defaults(fn=cmd_run)
    d = sub.add_parser("demo")
    d.add_argument("--port", type=int, default=8017)
    d.add_argument("--data-dir")
    d.add_argument("--token-file")
    d.add_argument("--auto", action="store_true", help="simulated operators authorize every transmission")
    d.add_argument("--scenario", action="store_true", help="play the demo traffic")
    d.set_defaults(fn=cmd_demo)
    dc = sub.add_parser("demo-check", help="run every offline scenario headless and report")
    dc.add_argument("--json", action="store_true")
    dc.add_argument("--keep", action="store_true", help="keep the scenario data directories")
    dc.set_defaults(fn=lambda a: __import__("m17link_gateway.demo", fromlist=["check"]).check(a.json, a.keep))
    sub.add_parser("check-config").set_defaults(fn=cmd_check)
    sub.add_parser("example-config").set_defaults(fn=lambda a: print(C.EXAMPLE) or 0)
    sub.add_parser("init-db").set_defaults(fn=cmd_init_db)
    t = sub.add_parser("token")
    t.add_argument("action", choices=["create", "list", "revoke"])
    t.add_argument("name", nargs="?")
    t.add_argument("role", nargs="?")
    t.add_argument("--ttl-days", type=float, default=None,
                   help="lifetime of a new token in days (default [api] token_ttl_days; 0 = no expiry)")
    t.set_defaults(fn=cmd_token)
    b = sub.add_parser("backup")
    b.add_argument("dest")
    b.add_argument("--include-positions", action="store_true", help="with coordinates; only when exporting them is on")
    b.add_argument("--whole-local", action="store_true", help="everything, for a copy this computer keeps for itself")
    b.set_defaults(fn=cmd_backup)
    r = sub.add_parser("restore")
    r.add_argument("src")
    r.set_defaults(fn=cmd_restore)
    a = ap.parse_args(argv)
    return a.fn(a)
