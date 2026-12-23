# SPDX-License-Identifier: MIT
"""Read-only hardware preflight for a DM32 gateway (``python -m m17link_vgw preflight --config FILE``).

It never opens the serial port (opening can move the control lines, and on this cable the data line is the PTT line),
never writes to the radio, never contacts Telegram, never reads a token and changes nothing: it looks at the
configuration, the file system, the lock directory, the database (opened read-only) and ``systemctl is-active``."""
from __future__ import annotations

import os
import shutil
import sqlite3
import stat
import subprocess

from .config import Config

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
PLACEHOLDERS = ("N0CALL", "GW0SIM", "N0FIELD")
OTHER_UNITS = (("--user", "m17link-rsp1b-rx.service"), ("--system", "m17link-vgw.service"))
GRABBERS = ("ModemManager", "brltty")


def _is_active(scope: str, unit: str) -> bool | None:
    """True / False, or None when systemd cannot be asked."""
    if not shutil.which("systemctl"):
        return None
    try:
        r = subprocess.run(["systemctl", scope, "is-active", unit], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    word = r.stdout.strip()
    return word == "active" if word in ("active", "inactive", "failed", "activating", "deactivating") else None


def run(cfg: Config, *, is_active=_is_active) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []

    def add(level: str, name: str, detail: str) -> None:
        out.append((level, name, detail))

    r, d = cfg.radio, cfg.radio.dm32
    if r.backend != "dm32":
        add(FAIL, "backend", f"radio.backend is {r.backend!r}: this preflight is for the dm32 profile")
        return out
    add(PASS, "backend", "dm32 (selected explicitly in the configuration; there is no automatic fail-over)")

    call, field = cfg.gateway.callsign, cfg.field.station
    add(FAIL if call in PLACEHOLDERS else PASS, "callsign",
        f"gateway {call}" + (": still a placeholder" if call in PLACEHOLDERS else "; the radio must be set to the same"))
    if not field:
        add(WARN, "field_station", "field.station is empty: no default destination, no field position")
    else:
        add(FAIL if field == call else PASS, "field_station",
            f"{field}" + (": the same as the gateway's callsign" if field == call else ""))

    add(WARN if r.tx_enabled else PASS, "tx",
        "radio.tx_enabled = true: an administrator can arm TX (commissioning starts with false)"
        if r.tx_enabled else "radio.tx_enabled = false: nothing can be transmitted")
    if d.voice_tx:
        add(WARN, "voice_tx", "radio.dm32.voice_tx = true")
    for name, c in (("hddata", cfg.hddata), ("hdlive", cfg.hdlive)):
        if c.real_transmit:
            add(WARN, name, f"{name}.real_transmit = true: it may be sent through a real radio once it is armed here and on the radio")
    if cfg.messaging.reliable.enabled and cfg.messaging.reliable.allow_physical:
        add(WARN, "reliable", "reliable messaging is allowed on a physical radio")
    add(PASS if cfg.messaging.hold_queued_after_restart else FAIL, "queued_after_restart",
        "held until an operator releases them" if cfg.messaging.hold_queued_after_restart else
        "messaging.hold_queued_after_restart = false: old queued messages would be transmitted after a restart")

    _port(cfg, add)
    _software(cfg, add)
    _data(cfg, add)

    for scope, unit in OTHER_UNITS:
        a = is_active(scope, unit)
        if a:
            add(FAIL, "other_gateway", f"{unit} is running: two gateways must never share the database; stop it first")
        elif a is None:
            add(WARN, "other_gateway", f"could not ask systemd about {unit}: check by hand that it is stopped")
    for unit in GRABBERS:
        if is_active("--system", f"{unit}.service"):
            add(WARN, "port_grabber", f"{unit} is running and may open serial adapters by itself")

    t = cfg.telegram
    if t.enabled and t.mode == "live":
        try:
            mode = stat.S_IMODE(os.stat(t.token_file).st_mode)
            add(PASS if not mode & 0o077 else WARN, "telegram",
                "live; token file present" + ("" if not mode & 0o077 else f" but readable by others ({mode:o})"))
        except OSError:
            add(FAIL, "telegram", "live mode and the token file is missing")
    else:
        add(PASS, "telegram", "mock or off: nothing is sent to Telegram")
    return out


def _port(cfg: Config, add) -> None:
    d = cfg.radio.dm32
    if "EDIT" in d.port:
        add(FAIL, "port", "radio.dm32.port is still the placeholder")
        return
    try:
        st = os.stat(d.port)
    except OSError as e:
        add(FAIL, "port", f"{d.port}: {e.strerror or e} (cable plugged in? see ls /dev/serial/by-id/)")
        return
    if not stat.S_ISCHR(st.st_mode):
        add(FAIL, "port", f"{d.port} is not a serial device")
        return
    real = os.path.realpath(d.port)
    add(PASS if d.port.startswith("/dev/serial/") else WARN, "port",
        f"{d.port} -> {real}" + ("" if d.port.startswith("/dev/serial/") else
                                 ": the number can change at re-plug; prefer /dev/serial/by-id/"))
    add(PASS if os.access(d.port, os.R_OK | os.W_OK) else FAIL, "port_access",
        "read and write allowed" if os.access(d.port, os.R_OK | os.W_OK) else
        "no permission: the service user needs the dialout group (log in again after adding it)")
    from m17link.devlock import holder, key_for, lock_path

    from .radio.devlocks import shared_dir
    h = holder(lock_path(d.lock_dir or shared_dir(cfg), key_for(d.port)))
    add(FAIL if h else PASS, "port_lock",
        f"held by {h.get('owner') or 'another program'} (pid {h.get('pid')})" if h else "no M17Link program holds it")


def _software(cfg: Config, add) -> None:
    for mod, what in (("serial", "pyserial"), ("m17link_gateway.radio", "the Phase 10 gateway package")):
        try:
            __import__(mod)
        except ImportError as e:
            add(FAIL, "software", f"{what} is missing: {e}")
    from .audio import Codec, Converter
    codec, conv = Codec(), Converter()
    add(PASS if codec.available else WARN, "codec2", "available" if codec.available else
        f"not available ({codec.problem}): no voice")
    add(PASS if conv.available else WARN, "ffmpeg", "available" if conv.available else "not found: no Telegram voice")


def _data(cfg: Config, add) -> None:
    data = cfg.gateway.data_dir
    path = os.path.join(data, "gateway.sqlite3")
    if not os.path.exists(path):
        add(WARN, "database", f"no database yet in {data} (if the RSP1B gateway has history, data_dir is wrong)")
        return
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
        try:
            check = con.execute("PRAGMA quick_check").fetchone()[0]
            n = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            waiting = sum(con.execute(f"SELECT COUNT(*) FROM {t} WHERE direction='out' AND state IN "
                                      f"('QUEUED','TRANSMITTING')").fetchone()[0] for t in ("messages", "voice"))
        finally:
            con.close()
    except sqlite3.Error as e:
        add(FAIL, "database", f"{path}: {e}")
        return
    add(PASS if check == "ok" else FAIL, "database", f"{path}: {check}, {n} messages")
    if waiting:
        add(WARN, "pending_tx", f"{waiting} outbound item(s) wait; they are held at start: review before releasing")
    free = shutil.disk_usage(data).free / 1e6
    add(PASS if free >= cfg.retention.min_free_disk_mb else WARN, "disk", f"{free:.0f} MB free")


def report(results: list[tuple[str, str, str]]) -> tuple[str, int]:
    lines = [f"{lv:4}  {name}: {detail}" for lv, name, detail in results]
    fails = sum(lv == FAIL for lv, _, _ in results)
    warns = sum(lv == WARN for lv, _, _ in results)
    lines.append(f"{'NOT READY' if fails else 'READY for the supervised checklist'}: {fails} failed, {warns} warnings. "
                 "The radio itself was not contacted.")
    return "\n".join(lines), 1 if fails else 0
