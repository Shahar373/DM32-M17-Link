# SPDX-License-Identifier: MIT
"""Start-up preflight checks and the offline diagnostics bundle. Both are read only: they open the database
read-only (or not at all), never take a device lock, never start anything, and never read a secret's value except
to check the gateway viewer token's role against the local gateway (Profile B, loopback by default)."""
from __future__ import annotations

import json
import os
import socket
import stat
import sys
import time

from . import __version__, redact
from . import config as C
from .db import SCHEMA_VERSION, open_readonly


def preflight(path: str | None, profile_hint: str | None = None) -> dict:
    items: list[dict] = []

    def add(level, what, detail="", fix=""):
        items.append({"level": level, "what": what, "detail": detail, "fix": fix})

    add("ok" if sys.version_info >= (3, 11) else "problem", f"Python {sys.version.split()[0]}")
    try:
        cfg = C.load(path)
        add("ok", "configuration", f"{path or '(defaults)'}: profile {cfg.station.profile}")
    except C.ConfigError as e:
        add("problem", "configuration", str(e), "fix the file; `m17link-home example-config` shows every key")
        return _done(items)
    if profile_hint and profile_hint != cfg.station.profile:
        add("problem", "profile", f"the configuration says {cfg.station.profile}, the installer expected "
                                  f"{profile_hint}")
    if path and os.name == "posix":
        st = os.stat(path)
        if st.st_mode & stat.S_IWOTH:
            add("problem", "configuration permissions", f"{path} is world-writable", f"chmod 640 {path}")
    for d, what in ((cfg.station.data_dir, "data directory"), (cfg.run_dir(), "run directory")):
        if os.path.isdir(d):
            ok = os.access(d, os.W_OK)
            mode = stat.S_IMODE(os.stat(d).st_mode)
            add("ok" if ok else "problem", what, f"{d} ({oct(mode)})", "" if ok else "the service user must own it")
            if mode & stat.S_IROTH:
                add("warning", f"{what} permissions", f"{d} is readable by every user", f"chmod 750 {d}")
        else:
            add("info", what, f"{d} does not exist yet (created at start)")
    dbp = cfg.db_path()
    if os.path.exists(dbp):
        try:
            c = open_readonly(dbp)
            ver = c.execute("PRAGMA user_version").fetchone()[0]
            qc = c.execute("PRAGMA quick_check").fetchone()[0]
            c.close()
            add("ok" if qc == "ok" else "problem", "database", f"schema {ver}, quick_check {qc}",
                "" if qc == "ok" else "restore the newest verified backup (BACKUP_RESTORE.md)")
            if ver > SCHEMA_VERSION:
                add("problem", "database schema", f"{ver} is newer than this software ({SCHEMA_VERSION})",
                    "roll back the database with the pre-upgrade backup, or upgrade")
            elif ver < SCHEMA_VERSION:
                add("info", "database migration", f"schema {ver} -> {SCHEMA_VERSION} at start (a backup is taken "
                                                  "by upgrade.sh first)")
        except Exception as e:  # noqa: BLE001
            add("problem", "database", redact.text(str(e)))
    else:
        add("info", "database", "not created yet")
    import shutil
    base = cfg.station.data_dir if os.path.isdir(cfg.station.data_dir) else os.path.dirname(
        os.path.abspath(cfg.station.data_dir)) or "/"
    try:
        du = shutil.disk_usage(base)
        free_mb = du.free // (1 << 20)
        pct = 100 * du.used / du.total
        lvl = "problem" if free_mb < cfg.disk.min_free_mb else "warning" if pct >= cfg.disk.warn_pct else "ok"
        add(lvl, "disk", f"{free_mb} MB free ({pct:.0f}% used)")
    except OSError as e:
        add("warning", "disk", str(e))
    with socket.socket(socket.AF_INET6 if ":" in cfg.dashboard.bind else socket.AF_INET) as s:
        try:
            s.bind((cfg.dashboard.bind if cfg.dashboard.bind != "localhost" else "127.0.0.1", cfg.dashboard.port))
            add("ok", "dashboard port", f"{cfg.dashboard.bind}:{cfg.dashboard.port} is free")
        except OSError:
            add("info", "dashboard port", f"{cfg.dashboard.bind}:{cfg.dashboard.port} is in use (the station may "
                                          "already run)")
    if cfg.station.profile == "receive-only" and cfg.receiver.adapter == "sdr-worker":
        _preflight_sdr(cfg, add)
    if cfg.station.profile == "gateway":
        _preflight_gateway(cfg, add)
    from .locks import held_locks
    for h in held_locks([cfg.run_dir()]):
        add("info", f"device lock {h['key']}", f"held by pid {h['pid']} ({h['owner']})")
    return _done(items)


def _preflight_sdr(cfg, add) -> None:
    p = cfg.receiver.sdr_config
    if not p or not os.path.isfile(p):
        add("problem", "SDR receiver configuration", p or "(not set)", "set [receiver] sdr_config")
        return
    try:
        from m17link_sdr import config as SC
        sc = SC.load(p)
        errs = SC.validate(sc, for_live=sc.receiver.source in ("sdrconnect", "soapy", "pluto"))
        add("problem" if errs else "ok", "SDR receiver configuration", "; ".join(errs) or
            f"source {sc.receiver.source}, channel {sc.receiver.channel_hz / 1e6:.4f} MHz")
        if sc.telegram.enabled:
            probs = SC.token_file_problems(sc.telegram.token_file) if sc.telegram.token_file else ["no token_file"]
            add("warning" if probs else "ok", "Telegram token file (permissions only; not read)",
                "; ".join(probs) or "owner-only")
            if not sc.filters.allowed_sources:
                add("warning", "Telegram allow-list", "allowed_sources is empty: nothing will be forwarded")
        else:
            add("info", "Telegram", "forwarding is off in the receiver's configuration")
    except Exception as e:  # noqa: BLE001
        add("problem", "SDR receiver configuration", redact.text(str(e)))
    from .discovery import native_decoder
    ok, det = native_decoder()
    add("ok" if ok else "problem", "M17Link core library", det,
        "" if ok else "gateway/deploy/build-native.sh VENV (cmake, gcc)")


def _preflight_gateway(cfg, add) -> None:
    tf = cfg.gateway.token_file
    if not tf:
        add("problem", "gateway viewer token", "[gateway] token_file is not set",
            "m17link-gateway token create home-station viewer > FILE; chmod 600 FILE")
        return
    try:
        token = C.read_secret_file(tf)
    except (OSError, C.ConfigError) as e:
        add("problem", "gateway viewer token", redact.text(str(e)))
        return
    from .adapters.gateway_api import GatewayApiAdapter, GatewayRefused
    a = GatewayApiAdapter(cfg.gateway.url, token, timeout=cfg.gateway.timeout_s)
    try:
        st = a._get("/api/v1/status")
        a._check_role(st)
        add("ok", "gateway", f"{cfg.gateway.url} answers; token role viewer")
    except GatewayRefused as e:
        add("problem", "gateway token role", str(e))
    except OSError as e:
        add("warning", "gateway", f"{redact.text(str(e))} (the gateway may not run yet; the station starts anyway "
                                  "and shows it as not responding)")


def _done(items: list[dict]) -> dict:
    mark = {"ok": "[ OK ]", "info": "[INFO]", "warning": "[WARN]", "problem": "[FAIL]"}
    lines = [f"{mark[i['level']]} {i['what']}" + (f": {i['detail']}" if i["detail"] else "") +
             (f"\n       fix: {i['fix']}" if i["fix"] else "") for i in items]
    n = sum(1 for i in items if i["level"] == "problem")
    lines.append(f"\npreflight: {n} problem(s)")
    return {"ok": n == 0, "problems": n, "items": items, "text": "\n".join(lines)}


def offline_diagnostics(path: str | None) -> dict:
    """Diagnostics without the running service (it may be stopped, crashing or wedged)."""
    from . import backup, discovery
    from .sysmon import Host, network, systemd_units
    out: dict = {"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "software": __version__,
                 "mode": "offline (read only)", "preflight": preflight(path)}
    try:
        cfg = C.load(path)
    except C.ConfigError as e:
        out["config_error"] = str(e)
        return redact.obj(out)
    out["config"] = cfg.public_dict()
    out["host"] = Host(cfg.station.data_dir if os.path.isdir(cfg.station.data_dir) else "/").sample()
    out["network"] = network()
    out["units"] = systemd_units(cfg.services.watch, cfg.services.use_systemctl)
    out["discovery"] = discovery.run(run_dirs=[cfg.run_dir()], check_native=False).to_dict()
    try:
        with open(cfg.status_file(), encoding="utf-8") as f:
            hb = json.load(f)
        hb["age_s"] = round(time.time() - float(hb.get("written", 0)), 1)
        out["receiver_heartbeat"] = hb
    except (OSError, ValueError):
        out["receiver_heartbeat"] = None
    if os.path.exists(cfg.db_path()):
        try:
            c = open_readonly(cfg.db_path())
            out["database"] = {"schema": c.execute("PRAGMA user_version").fetchone()[0],
                               "quick_check": c.execute("PRAGMA quick_check").fetchone()[0],
                               "messages": c.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
                               "fwd_states": dict(c.execute("SELECT fwd_state, COUNT(*) FROM messages GROUP BY 1")
                                                  .fetchall())}
            out["events"] = [dict(r) for r in c.execute("SELECT at, level, component, kind, text FROM events WHERE "
                                                        "level IN ('warning','error') ORDER BY id DESC LIMIT 200")]
            c.close()
        except Exception as e:  # noqa: BLE001
            out["database"] = {"error": str(e)}
    out["backups"] = backup.list_backups(cfg.backup_dir())
    return redact.obj(out)
