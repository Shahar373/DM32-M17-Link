# SPDX-License-Identifier: MIT
"""m17link-home: the home station command line.

  run                     the station controller and dashboard (systemd: m17link-home.service)
  receiver                the SDR receiver worker (systemd: m17link-home-receiver.service, Profile A)
  demo                    the offline demonstration (simulated receiver, mock Telegram, one command)
  check-config            validate the configuration (exit 0 / 2); used by ExecStartPre
  example-config          print an example configuration
  discover [--json]       read-only hardware discovery
  preflight [--json]      start-up checks: configuration, directories, permissions, database, disk, ports
  diagnostics [--out F]   a redacted diagnostics bundle (works while the service is stopped or degraded)
  token create|list|revoke
  backup [--dir D]        a backup archive now (consistent online SQLite copy)
  verify-backup FILE      check a backup completely in a temporary directory
  restore FILE            replace the database with a verified backup (stop the service first)
  integrity               PRAGMA integrity_check on the database
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import signal
import socket
import sys
import tempfile
import threading
import time

from . import PRODUCT, __version__
from . import config as C


def _load(a) -> C.Config:
    return C.load(a.config)


def serve(hs, host: str, port: int, banner: str = "") -> int:
    import uvicorn

    from .receiver_worker import sd_notify
    from .web.app import create_app

    class _Server(uvicorn.Server):
        @contextlib.contextmanager
        def capture_signals(self):
            def stop(signum, frame):
                self.should_exit = True

            def hup(signum, frame):
                try:
                    r = hs.reload_config("signal:HUP")
                    print(f"configuration reloaded: {r}", flush=True)
                except Exception as e:  # noqa: BLE001
                    print(f"configuration NOT reloaded (kept the running one): {e}", flush=True)
            old = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGINT)}
            if hasattr(signal, "SIGHUP"):              # Windows has no SIGHUP (Phase 16.2: Studio starts it there)
                old[signal.SIGHUP] = signal.signal(signal.SIGHUP, hup)
            try:
                yield
            finally:
                for s, h in old.items():
                    signal.signal(s, h)

    app = create_app(hs)
    server = _Server(uvicorn.Config(app, host=host, port=port, log_level="warning", access_log=False,
                                    ws_ping_interval=None, lifespan="off", limit_concurrency=200,
                                    timeout_keep_alive=10))
    stop_wd = threading.Event()

    def watchdog():
        while not stop_wd.wait(10):
            c = hs.sup.components.get("ingest")
            if c and c.snapshot()["state"] != "dead":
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
        hs.stop()
    return 0


def cmd_run(a) -> int:
    from .station import HomeStation
    cfg = _load(a)
    if cfg.simulated and not a.allow_simulated:
        print("[receiver] adapter = simulated is for development: use `m17link-home demo`, or pass "
              "--allow-simulated", file=sys.stderr)
        return 2
    hs = HomeStation(cfg)
    return serve(hs, cfg.dashboard.bind, cfg.dashboard.port,
                 f"{PRODUCT} {__version__} on http://{cfg.dashboard.bind}:{cfg.dashboard.port}/ "
                 f"(profile {cfg.station.profile})")


def free_port(host: str = "127.0.0.1") -> int:
    with socket.socket() as s:
        s.bind((host, 0))
        return s.getsockname()[1]


class Scenario(threading.Thread):
    """The demo's scripted events, every one labelled SIMULATED in the station's log."""
    STEPS = [(20, "disconnect"), (35, "reconnect"), (50, "telegram-outage"), (80, "telegram-restore"),
             (95, "telegram-timeout"), (110, "burst"), (135, "crash"), (150, "component-failure"),
             (170, "slow-client")]

    def __init__(self, hs, period: float = 200.0, loop: bool = True):
        super().__init__(daemon=True, name="demo-scenario")
        self.hs, self.period, self.loop = hs, period, loop
        self.stop_event = threading.Event()
        self.slow = None

    def run(self) -> None:
        while not self.stop_event.is_set():
            t0 = time.time()
            for at, step in self.STEPS:
                if self.stop_event.wait(max(0.0, t0 + at - time.time())):
                    return
                self.do(step)
            if not self.loop or self.stop_event.wait(max(0.0, t0 + self.period - time.time())):
                return

    def do(self, step: str) -> None:
        s, hs = self.hs.sim, self.hs
        hs.db.event("warning", "simulation", step, f"SIMULATED scenario: {step}")
        if step == "disconnect":
            s.disconnect()
        elif step == "reconnect":
            s.reconnect()
        elif step == "telegram-outage":
            s.telegram_outage(True)
        elif step == "telegram-restore":
            s.telegram_outage(False)
        elif step == "telegram-timeout":
            s.telegram_timeouts(1)
        elif step == "burst":
            s.burst(300)
        elif step == "crash":
            s.restart(clean=False)
        elif step == "component-failure":
            c = hs.sup.components["hardware"]
            orig = c.step

            def failing():
                c.step = orig
                raise RuntimeError("SIMULATED failure of an optional component")
            c.step = failing
            c.restart()
        elif step == "slow-client":
            self.slow_client(25.0)

    def slow_client(self, seconds: float) -> None:
        """A browser that cannot keep up: a small event queue read once every two seconds."""
        import asyncio

        def run():
            loop = asyncio.new_event_loop()
            q = self.hs.bus.subscribe_queue(loop, maxsize=5)

            async def main():
                end = time.time() + seconds
                while time.time() < end:
                    try:
                        await asyncio.wait_for(q.get(), 2.0)
                    except asyncio.TimeoutError:
                        pass
                    await asyncio.sleep(2.0)
            try:
                loop.run_until_complete(main())
            finally:
                self.hs.bus.unsubscribe_queue(q)
                loop.close()
        threading.Thread(target=run, daemon=True, name="slow-client").start()


def demo_config(data_dir: str, port: int, language: str = "en", station_map: str = "") -> C.Config:
    return C.from_dict({"station": {"name": "Demo Home Station (SIMULATED)", "data_dir": data_dir,
                                    "language": language},
                        "integrations": {"station_map": True, "station_map_url": station_map} if station_map else {},
                        "receiver": {"adapter": "simulated", "poll_interval_s": 0.5},
                        "dashboard": {"port": port},
                        "retention": {"health_interval_s": 5.0},
                        "backup": {"interval_hours": 0, "keep": 5},
                        "services": {"watch": ["m17link-home.service", "m17link-home-receiver.service"]}})


def cmd_demo(a) -> int:
    from .station import HomeStation
    data = a.data_dir or tempfile.mkdtemp(prefix="m17link-home-demo-")
    port = a.port or free_port()
    cfg = demo_config(data, port, a.language, a.station_map or "")
    hs = HomeStation(cfg)
    token, _ = hs.tokens.create("demo-admin", "admin", created_by="demo", ttl_hours=24)
    with open(os.path.join(data, "demo-admin.token"), "w", encoding="utf-8") as f:
        os.chmod(f.name, 0o600)
        f.write(token + "\n")
    sc = None
    if not a.no_scenario:
        sc = Scenario(hs, loop=not a.once)
        sc.start()
    banner = (f"\n{PRODUCT} — OFFLINE DEMO (everything is SIMULATED; no radio, no serial port, no Telegram)\n"
              f"  Dashboard:  http://127.0.0.1:{port}/\n"
              f"  Admin token (random, valid 24 h, also in {data}/demo-admin.token):\n    {token}\n"
              f"  Data:       {data}\n  Stop with Ctrl+C.\n")
    timer = None
    try:
        if a.seconds:
            timer = threading.Timer(a.seconds, lambda: os.kill(os.getpid(), signal.SIGINT))
            timer.daemon = True                  # Ctrl+C before the time is up must not wait for it
            timer.start()
        return serve(hs, "127.0.0.1", port, banner)
    finally:
        if timer:
            timer.cancel()
        if sc:
            sc.stop_event.set()


def cmd_check(a) -> int:
    try:
        cfg = _load(a)
    except C.ConfigError as e:
        print(f"configuration error: {e}", file=sys.stderr)
        return 2
    print(f"configuration OK: profile {cfg.station.profile}, adapter {cfg.receiver.adapter}, dashboard "
          f"{cfg.dashboard.bind}:{cfg.dashboard.port}")
    return 0


def cmd_discover(a) -> int:
    from . import discovery
    dirs = [a.run_dir] if a.run_dir else []
    if a.config:
        try:
            dirs.append(_load(a).run_dir())
        except C.ConfigError:
            pass
    rep = discovery.run(run_dirs=dirs or ["/run/m17link"])
    print(json.dumps(rep.to_dict(), indent=1, ensure_ascii=False) if a.json else rep.text())
    return 1 if rep.problems else 0


def cmd_preflight(a) -> int:
    from .preflight import preflight
    res = preflight(a.config, profile_hint=a.profile)
    print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else res["text"])
    return 0 if res["ok"] else 1


def cmd_diagnostics(a) -> int:
    if a.redact_stdin:      # a filter for journal output: secrets are removed line by line
        from . import redact
        for line in sys.stdin:
            sys.stdout.write(redact.text(line))
        return 0
    from .preflight import offline_diagnostics
    d = offline_diagnostics(a.config)
    s = json.dumps(d, indent=1, ensure_ascii=False, default=str)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(s)
        os.chmod(a.out, 0o600)
        print(f"diagnostics (redacted) -> {a.out}")
    else:
        print(s)
    return 0


def _db(cfg):
    from .db import Database
    return Database(cfg.db_path())


def cmd_token(a) -> int:
    from .auth import Tokens
    cfg = _load(a)
    db = _db(cfg)
    t = Tokens(db, cfg.auth.token_ttl_hours, cfg.auth.max_token_ttl_hours)
    if a.action == "create":
        if not a.name:
            print("token create NAME [ROLE]", file=sys.stderr)
            return 2
        tok, info = t.create(a.name, a.role or "viewer", created_by=f"cli:{os.environ.get('USER', '?')}",
                             ttl_hours=a.ttl)
        print(tok)
        print(f"# {info['role']} token '{info['name']}', expires {info['expires_at']}. Shown once.", file=sys.stderr)
    elif a.action == "list":
        for r in t.list():
            print(f"{r['prefix']}  {r['state']:8} {r['role']:6} {r['name']:20} expires {r['expires_at']}")
    elif a.action == "revoke":
        n = t.revoke(a.name, f"cli:{os.environ.get('USER', '?')}")
        print(f"revoked {n}")
        return 0 if n else 1
    db.close()
    return 0


def cmd_backup(a) -> int:
    from . import backup, positions
    cfg = _load(a)
    db = _db(cfg)
    try:
        # a folder of its own choosing is a copy to take away: without positions, unless switched on AND asked for
        away = bool(a.dir) and os.path.realpath(a.dir) != os.path.realpath(cfg.backup_dir())
        if a.include_locations and away and not positions.policy(cfg).export_coordinates:
            print("NOT created: location_export_off: coordinates in files are switched off (Settings, location)", file=sys.stderr)
            return 1
        info = backup.create(db, cfg, a.dir or cfg.backup_dir(), tag=a.tag or "",
                             whole=not away or a.include_locations or a.whole_local)
        gone = backup.rotate(a.dir or cfg.backup_dir(), cfg.backup.keep) if not a.no_rotate else []
        db.set_setting("backup.last_at", __import__("m17link_home.db", fromlist=["utcnow"]).utcnow())
    finally:
        db.close()
    info.pop("path", None)
    print(json.dumps({**info, "rotated": gone}, indent=1))
    return 0


def cmd_verify(a) -> int:
    from . import backup
    try:
        m = backup.verify(a.file)
    except backup.BackupError as e:
        print(f"BACKUP INVALID: {e}")
        return 1
    print(f"backup OK: schema {m['schema']}, {m['counts']}, software {m['software']}, created {m['created']}, "
          f"stored positions: { {True: 'yes', False: 'no'}.get(m.get('contains_coordinates'), 'not known (older than the location switches)')}")
    return 0


def cmd_restore(a) -> int:
    from . import backup
    cfg = _load(a)
    if not a.yes:
        try:
            has = backup.verify(a.file).get("contains_coordinates")
            print({True: "this backup has stored positions", False: "this backup has NO stored positions: after restoring it the history of "
                   "positions is only in the kept copy"}.get(has, "this backup is older than the location switches: it may have positions"))
        except backup.BackupError as e:
            print(f"BACKUP INVALID: {e}", file=sys.stderr)
        print("restore replaces the database (the current one is kept beside it). Stop the service first, then "
              "run again with --yes.", file=sys.stderr)
        return 2
    try:
        r = backup.restore(a.file, cfg.db_path())
    except backup.BackupError as e:
        print(f"NOT restored: {e}", file=sys.stderr)
        return 1
    print(json.dumps(r, indent=1))
    return 0


def cmd_integrity(a) -> int:
    from .db import open_readonly
    cfg = _load(a)
    c = open_readonly(cfg.db_path())
    try:
        r = "; ".join(x[0] for x in c.execute("PRAGMA integrity_check").fetchall())
    finally:
        c.close()
    print(r)
    return 0 if r == "ok" else 1


def _subcommand_index(argv: list[str]) -> int | None:
    """The position of the subcommand: the first word that is neither an option nor the value of --config."""
    i = 0
    while i < len(argv):
        w = argv[i]
        if w == "--config":
            i += 2
            continue
        if w.startswith("-"):
            i += 1
            continue
        return i
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="m17link-home", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="configuration file (TOML)")
    ap.add_argument("--version", action="version", version=f"{PRODUCT} {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--allow-simulated", action="store_true")
    p.set_defaults(fn=cmd_run)
    sub.add_parser("receiver", add_help=False).set_defaults(fn=None)
    p = sub.add_parser("demo")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--data-dir")
    p.add_argument("--language", choices=["en", "he"], default="en")
    p.add_argument("--seconds", type=float, default=0)
    p.add_argument("--no-scenario", action="store_true")
    p.add_argument("--once", action="store_true", help="run the scenario once instead of looping")
    p.add_argument("--station-map", metavar="URL", help="show synthetic positions and link to a Station Map at URL "
                                                         "(e.g. http://127.0.0.1:8417/)")
    p.set_defaults(fn=cmd_demo)
    sub.add_parser("check-config").set_defaults(fn=cmd_check)
    sub.add_parser("example-config").set_defaults(fn=lambda a: print(C.EXAMPLE, end="") or 0)
    p = sub.add_parser("discover")
    p.add_argument("--json", action="store_true")
    p.add_argument("--run-dir")
    p.set_defaults(fn=cmd_discover)
    p = sub.add_parser("preflight")
    p.add_argument("--json", action="store_true")
    p.add_argument("--profile", choices=["receive-only", "gateway"])
    p.set_defaults(fn=cmd_preflight)
    p = sub.add_parser("diagnostics")
    p.add_argument("--out")
    p.add_argument("--redact-stdin", action="store_true", help="copy stdin to stdout with secrets removed")
    p.set_defaults(fn=cmd_diagnostics)
    p = sub.add_parser("token")
    p.add_argument("action", choices=["create", "list", "revoke"])
    p.add_argument("name", nargs="?", help="token name (create) or prefix (revoke)")
    p.add_argument("role", nargs="?", choices=["admin", "viewer"])
    p.add_argument("--ttl", type=float, help="lifetime in hours")
    p.set_defaults(fn=cmd_token)
    p = sub.add_parser("backup")
    p.add_argument("--dir")
    p.add_argument("--tag")
    p.add_argument("--no-rotate", action="store_true")
    p.add_argument("--include-locations", action="store_true", help="with --dir: stored positions too (needs the export switch)")
    p.add_argument("--whole-local", action="store_true", help="for scripts: --dir is on this computer and the copy stays here (update, removal)")
    p.set_defaults(fn=cmd_backup)
    p = sub.add_parser("verify-backup")
    p.add_argument("file")
    p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("restore")
    p.add_argument("file")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(fn=cmd_restore)
    sub.add_parser("integrity").set_defaults(fn=cmd_integrity)
    argv = list(sys.argv[1:] if argv is None else argv)
    i = _subcommand_index(argv)
    if i is not None and argv[i] == "receiver":
        from .receiver_worker import main as rmain
        return rmain(argv[:i] + argv[i + 1:])
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except C.ConfigError as e:
        print(f"configuration error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
