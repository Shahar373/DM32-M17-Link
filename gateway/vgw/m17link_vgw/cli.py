# SPDX-License-Identifier: MIT
"""Command line: ``m17link-vgw`` (or ``python -m m17link_vgw``).

  run   --config FILE          the service (systemd runs this)
  sim   [--port N] [--data D] [--autonomy]  the complete simulated gateway on http://127.0.0.1:8480 (no hardware, no Internet,
                               no Telegram credentials; Telegram is the in-memory mock)
  check-config --config FILE   validate a configuration file and print the effective, non-secret values
  token create NAME --role admin|viewer | token list | token revoke NAME
  backup --config FILE --out F  online database backup, without coordinates (--include-positions, --whole-local)
  migrate --config FILE        apply database migrations and exit
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import sys

from . import __version__
from .config import load


def _setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _tokens(cfg):
    from .security import TokenStore
    return TokenStore(cfg.security.token_file or os.path.join(cfg.gateway.data_dir, "tokens.json"))


def demo_config_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "demo.toml")


def serve(cfg, *, static_dir: str | None = None, simulated_dm32: bool = False, dm32_fw: str = "plain",
          quiet_sim: bool = False) -> int:
    import uvicorn

    from .api import create_app
    from .core.gateway import Gateway
    backend = None
    if simulated_dm32:                  # only ever built here, by `sim --dm32`; no configuration file can produce it
        from .radio.dm32.simulated import Dm32SimBackend
        # SIMULATED firmware generations: plain = the Phase 10 radio (no role, no bit 12/13); reliable = bits 10 + 12 (PR #45);
        # roles = + DEVICE_STATUS bit 13 and the operator-selected role (PR #50/#51)
        fw = {"plain": None, "reliable": {}, "roles": {"device_status": True, "device_role": 0, "identity": True}}[dm32_fw]  # the operator starts on Handheld
        backend = Dm32SimBackend(cfg, firmware=fw)
    gw = Gateway(cfg, backend=backend)
    if quiet_sim and hasattr(gw.backend, "auto_traffic"):
        gw.backend.auto_traffic = False     # SIMULATION: no automatic traffic; only explicit simulator actions
    app = create_app(gw, static_dir=static_dir)
    config = uvicorn.Config(app, host=cfg.server.host, port=cfg.server.port, log_level="warning",
                            proxy_headers=False, server_header=False, ws_ping_interval=20, ws_ping_timeout=20,
                            timeout_graceful_shutdown=5)
    server = uvicorn.Server(config)
    _notify_systemd_later(server, gw)
    try:
        server.run()
    except KeyboardInterrupt:       # Ctrl+C / SIGTERM: uvicorn re-raises it after its clean shutdown
        pass
    return 0


def status_line(gw) -> str:
    r = gw.readiness()
    d = r["receive"]
    age = "" if d["age_s"] is None else f" ({d['age_s']:.0f} s ago)"
    return (f"web up; {r['radio']['backend']} {r['radio']['state']}; receive {d['basis']} {'ok' if d['ok'] else 'NO DATA'}{age}; "
            f"tx {'ready' if r['tx']['ready'] else 'blocked' if r['tx']['enabled'] else 'off'}")


def _notify_systemd_later(server, gw=None) -> None:
    """sd_notify READY=1 once listening, and WATCHDOG=1 while the event loop is alive (Type=notify units)."""
    sock_path = os.environ.get("NOTIFY_SOCKET")
    if not sock_path:
        return
    import socket

    def send(msg: str) -> None:
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            addr = "\0" + sock_path[1:] if sock_path.startswith("@") else sock_path
            s.sendto(msg.encode(), addr)
            s.close()
        except OSError:
            pass

    tasks: list = []            # held, so the loop's background tasks are not collected
    wd_us = int(os.environ.get("WATCHDOG_USEC", "0") or 0)
    orig = server.startup

    async def startup(*a, **kw):
        await orig(*a, **kw)
        send("READY=1")
        if gw is not None:          # `systemctl status` shows the radio's state apart from "active (running)"
            async def report():
                while True:
                    try:
                        send("STATUS=" + status_line(gw))
                    except Exception:  # noqa: BLE001 - reporting never harms the service
                        pass
                    await asyncio.sleep(10.0)
            tasks.append(asyncio.get_running_loop().create_task(report()))
        if wd_us:
            async def beat():
                while True:
                    await asyncio.sleep(wd_us / 2e6)
                    send("WATCHDOG=1")
            tasks.append(asyncio.get_running_loop().create_task(beat()))

    server.startup = startup


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="m17link-vgw", description="M17Link vehicle gateway")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--config", required=True)
    r.add_argument("--static", default=None)
    r.add_argument("--log-level", default="INFO")
    s = sub.add_parser("sim")
    s.add_argument("--port", type=int, default=8480)
    s.add_argument("--data", default="./vgw-sim-data")
    s.add_argument("--static", default=None)
    s.add_argument("--time-scale", type=float, default=1.0)
    s.add_argument("--modem", action="store_true", help="run every burst through the real M17 modem (IQ)")
    s.add_argument("--auth", action="store_true", help="require login (prints an admin token)")
    s.add_argument("--autonomy", action="store_true",
                   help="SIMULATION of the G16 autonomous session: the simulator applies the arming rules "
                        "(simulation.enforce_arming) and [autonomy] is enabled")
    s.add_argument("--autonomy-report-min", type=float, default=None, metavar="MINUTES",
                   help="with --autonomy: the heartbeat interval of the SIMULATION (at least 1; the service's default is 60)")
    s.add_argument("--reliable", nargs="?", const="gateway", choices=["gateway", "none"], default=None,
                   help="SIMULATION of reliable messaging (messaging.reliable on; stations always answer a receipt "
                        "request, 2 s window). 'none' = a simulated backend that cannot carry the exchange")
    s.add_argument("--telemetry-demo", action="store_true",
                   help="RC2.2 SIMULATION: one field handheld (N0FIELD), no automatic traffic; "
                        "POST /api/v1/telemetry/demo injects the synthetic route")
    s.add_argument("--rc23-demo", action="store_true",
                   help="RC2.3 C3 SIMULATION: gateway 4X1ABC at an explicitly configured stationary position, one "
                        "field handheld 4X1XYZ, local mock alerts; POST /api/v1/telemetry/rc23/inject receives raw "
                        "firmware packets (docs/rc2-3/golden)")
    s.add_argument("--dm32", action="store_true",
                   help="SIMULATION of the DM32 backend: the real DM32 adapter over the Phase 10 virtual radio (stations 4X1ABC, 4X5DEF)")
    s.add_argument("--dm32-fw", choices=["plain", "reliable", "roles"], default="plain",
                   help="with --dm32: which SIMULATED firmware generation the virtual DM32 reports (default plain)")
    s.add_argument("--hdlive", action="store_true", help="with --dm32: a SIMULATED firmware that carries HD LIVE calls both ways (needs an IMBE library)")
    s.add_argument("--hd-tx", action="store_true", help="with --dm32 --hddata: the SIMULATED firmware also sends")
    s.add_argument("--hddata", type=float, nargs="?", const=1.0, metavar="SPEED",
                   help="HD DATA with a simulated partner, at SPEED times real time (0 = as fast as possible); with --dm32: receive only "
                        "over the simulated DM32")
    c = sub.add_parser("check-config")
    c.add_argument("--config", required=True)
    pf = sub.add_parser("preflight", help="read-only DM32 hardware preflight (never opens the serial port)")
    pf.add_argument("--config", required=True)
    t = sub.add_parser("token")
    t.add_argument("action", choices=["create", "list", "revoke"])
    t.add_argument("name", nargs="?")
    t.add_argument("--role", default="viewer", choices=["viewer", "admin"])
    t.add_argument("--config", default=None)
    b = sub.add_parser("backup")
    b.add_argument("--config", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--include-positions", action="store_true", help="with coordinates; only when exporting them is on")
    b.add_argument("--whole-local", action="store_true",
                   help="everything, for a copy this computer keeps for itself (daily, before an update or removal)")
    m = sub.add_parser("migrate")
    m.add_argument("--config", required=True)
    a = p.parse_args(argv)

    if a.cmd == "run":
        _setup_logging(a.log_level)
        cfg = load(a.config)
        return serve(cfg, static_dir=a.static)
    if a.cmd == "sim":
        _setup_logging("INFO")
        over = {"gateway": {"data_dir": a.data}, "server": {"port": a.port},
                "simulation": {"time_scale": a.time_scale, "use_modem": a.modem},
                "security": {"auth_required": bool(a.auth)}}
        if a.autonomy:
            over["simulation"]["enforce_arming"] = True
            over["autonomy"] = {"enabled": True}
            if a.autonomy_report_min is not None:
                over["autonomy"]["report_every_min"] = a.autonomy_report_min
            over["radio"] = {"tx_enabled": True}
        if a.reliable:
            over["messaging"] = {"ttl_s": 60, "reliable": {"enabled": True, "ack_timeout_s": 2.0}}
            over["simulation"]["ack_probability"] = 1.0
            over["simulation"]["reliable_owner"] = a.reliable
        if a.dm32:
            over["radio"] = {"backend": "dm32", "tx_enabled": True}
            over["field"] = {"station": "4X1ABC"}
            over["simulation"]["enforce_arming"] = False
        if a.hddata is not None:
            over["hddata"] = {"enabled": True, "source": "dm32" if a.dm32 else "simulator", "speed": a.hddata} | ({"transmit": True} if a.dm32 and a.hd_tx else {})
        if a.hdlive and a.dm32:
            over["hdlive"] = {"enabled": True, "transmit": True}
        if a.telemetry_demo:
            over["field"] = {"station": "N0FIELD"}
        if a.rc23_demo:
            over["gateway"] |= {"callsign": "4X1ABC", "latitude": 32.0790, "longitude": 34.7700}
            over["field"] = {"station": "4X1XYZ"}
            over["telemetry"] = {"alerts_enabled": True, "distance_m": 2000.0}
        cfg = load(demo_config_path(), over)
        if a.auth:
            tok = _tokens(cfg).create("sim-admin", "admin")
            print(f"admin token (shown once): {tok}", flush=True)
        print(f"M17Link Gateway SIMULATION on http://{cfg.server.host}:{cfg.server.port}/  (Ctrl+C to stop)")
        print("No radio, no RF, no Internet and no Telegram credentials are used.")
        return serve(cfg, static_dir=a.static, simulated_dm32=a.dm32, dm32_fw=a.dm32_fw,
                     quiet_sim=a.telemetry_demo or a.rc23_demo)
    if a.cmd == "check-config":
        try:
            cfg = load(a.config)
        except Exception as e:  # noqa: BLE001
            print(f"INVALID: {e}", file=sys.stderr)
            return 2
        print(json.dumps(cfg.public_dict(), indent=1, ensure_ascii=False))
        warn = []
        if cfg.physical and cfg.radio.tx_enabled:
            warn.append("radio.tx_enabled = true with a physical backend: TX is possible after an admin arms it")
        if cfg.telegram.mode == "live" and not cfg.telegram.allowed_users and not cfg.telegram.admin_users:
            warn.append("telegram live mode with no allowed users: nobody can use the bot")
        if cfg.server.host not in ("127.0.0.1", "::1", "localhost"):
            warn.append(f"server.host = {cfg.server.host}: make sure only Tailscale / the LAN reaches it")
        from . import _paths
        if cfg.radio.backend == "pluto":
            from .radio.pluto import filter_edge_warning
            note = filter_edge_warning(cfg.radio.pluto.rx_rf_bandwidth_hz, cfg.radio.pluto.lo_offset_hz)
            if note:
                print("note: radio.pluto." + note, file=sys.stderr)
        if cfg.radio.backend in ("pluto", "split_sdr") and cfg.radio.receiver == "modem":
            warn.append("radio.receiver = modem: opt-in until the SDR physical checks SDR-PL-01..05 pass; "
                        "it falls back to baseline on failure")
        sdr = _paths.copies("m17link_sdr")
        if len(sdr) > 1:
            warn.append("more than one m17link_sdr is importable (" + ", ".join(sdr) + "): install exactly one "
                        "copy, vendored or pip, never both (SDR handoff G7)")
        for w in warn:
            print(f"WARNING: {w}", file=sys.stderr)
        print("OK", file=sys.stderr)
        return 0
    if a.cmd == "preflight":
        from . import _paths  # noqa: F401 - makes the sibling packages importable
        from . import preflight
        try:
            cfg = load(a.config)
        except Exception as e:  # noqa: BLE001
            print(f"INVALID: {e}", file=sys.stderr)
            return 2
        text, code = preflight.report(preflight.run(cfg))
        print(text)
        return code
    if a.cmd == "token":
        cfg = load(a.config) if a.config else load(None)
        ts = _tokens(cfg)
        if a.action == "create":
            if not a.name:
                p.error("token create needs a NAME")
            print(ts.create(a.name, a.role))
            print(f"(token for {a.name!r}, role {a.role}; shown once, store it safely)", file=sys.stderr)
        elif a.action == "list":
            for x in ts.list():
                print(f"{x['name']}\t{x['role']}")
        else:
            print("revoked" if ts.revoke(a.name or "") else "no such token")
        return 0
    if a.cmd == "backup":
        from .storage import Database
        cfg = load(a.config)
        db = Database(os.path.join(cfg.gateway.data_dir, "gateway.sqlite3"))
        from . import locbackup
        try:
            about = locbackup.write(cfg, db, a.out, include_positions=a.include_positions, whole=a.whole_local)
        except PermissionError as e:
            print(f"{e}: exporting coordinates is switched off. Without --include-positions the backup has none.",
                  file=sys.stderr)
            return 2
        finally:
            db.close()
        print(a.out)
        print(f"contains_coordinates: {str(about['contains_coordinates']).lower()}"
              + (f" ({about['points_left_out']} stored points left out)" if about["points_left_out"] else ""), file=sys.stderr)
        return 0
    if a.cmd == "migrate":
        from .storage import Database
        cfg = load(a.config)
        db = Database(os.path.join(cfg.gateway.data_dir, "gateway.sqlite3"))
        print(f"schema {db.version()}")
        db.close()
        return 0
    return 1


if __name__ == "__main__":  # pragma: no cover
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    sys.exit(main())
