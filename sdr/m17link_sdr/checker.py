# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Dependency and readiness checker (CHECK_SDR.bat). Read-only: it changes no setting in SDRconnect, opens no SDR
stream and, unless --online is given, does not contact Telegram. With --online it calls getMe and getChat only."""
from __future__ import annotations

import json
import os
import platform
import shutil
import struct
import subprocess
import sys

OK, WARN, FAIL, INFO = "OK", "WARN", "FAIL", "INFO"
COMPETING = ["SDRuno.exe", "SDRconnect.exe", "SDRconnect_headless.exe", "OnAir.exe", "sdrpp.exe", "SDRSharp.exe",
             "HDSDR.exe", "CubicSDR.exe", "sdrangel.exe", "gqrx.exe"]


class Report:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, level: str, what: str, detail: str = "", fix: str = "") -> None:
        self.items.append({"level": level, "check": what, "detail": detail, "fix": fix})

    @property
    def failed(self) -> bool:
        return any(i["level"] == FAIL for i in self.items)

    def text(self) -> str:
        out = []
        for i in self.items:
            out.append(f"[{i['level']:>4}] {i['check']}" + (f": {i['detail']}" if i["detail"] else ""))
            if i["fix"]:
                out.append(f"       -> {i['fix']}")
        n = {lv: sum(1 for i in self.items if i["level"] == lv) for lv in (OK, WARN, FAIL)}
        out.append(f"\n{n[OK]} OK, {n[WARN]} warnings, {n[FAIL]} failures")
        return "\n".join(out)


def _tasklist() -> list[str]:
    if os.name != "nt":
        return []
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [ln.split('","')[0].strip('"') for ln in out.splitlines() if ln.startswith('"')]


def check_python(rep: Report) -> None:
    v = sys.version_info
    bits = struct.calcsize("P") * 8
    lvl = OK if (v >= (3, 11) and bits == 64) else FAIL
    rep.add(lvl, "Python", f"{platform.python_version()} {bits}-bit, {platform.platform()}",
            "" if lvl == OK else "install Python 3.12 x64 from python.org (64-bit)")
    try:
        import numpy
        rep.add(OK, "numpy", numpy.__version__)
    except ImportError:
        rep.add(FAIL, "numpy", "not installed", "py -3.12 -m pip install numpy")


def check_core(rep: Report) -> None:
    try:
        from m17link import core
    except OSError as e:
        rep.add(FAIL, "M17Link native library", f"could not load: {e}",
                "use the Windows package (sdk\\python\\m17link\\m17link.dll is beside core.py)")
        return
    except ImportError as e:
        rep.add(FAIL, "M17Link SDK", str(e), "run from the unpacked package folder")
        return
    rep.add(OK, "M17Link native library", core._find_lib())
    try:
        from . import decoder, synth
        out = []
        d = decoder.Decoder(250000.0, 50000.0, label="SYNTHETIC", on_message=out.append)
        d.feed(synth.scene([{"kind": "sms", "text": "בדיקה TEST"}], 250000.0, 50000.0))
        d.flush()
        good = [m.text for m in out] == ["בדיקה TEST"]
        rep.add(OK if good else FAIL, "M17 decoder self-test (SYNTHETIC IQ, real encoder and decoder)",
                "one Hebrew+Latin SMS decoded byte for byte" if good else f"got {[m.text for m in out]}")
    except Exception as e:  # noqa: BLE001
        rep.add(FAIL, "M17 decoder self-test", f"{type(e).__name__}: {e}")


def check_sdrplay(rep: Report, procs: list[str]) -> None:
    if os.name != "nt":
        rep.add(INFO, "SDRplay API service", "only checked on Windows")
        return
    dll = [p for p in (r"C:\Program Files\SDRplay\API\x64\sdrplay_api.dll",
                       r"C:\Program Files\SDRplay\API\x86\sdrplay_api.dll") if os.path.exists(p)]
    try:
        q = subprocess.run(["sc", "query", "SDRplayAPIService"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        q = ""
    running = "RUNNING" in q
    if running:
        rep.add(OK, "SDRplay API service", "running" + (f"; {dll[0]}" if dll else ""))
    elif "STATE" in q:
        rep.add(WARN, "SDRplay API service", "installed but not running",
                "restart it: Services -> SDRplay API Service -> Start (or reboot)")
    else:
        rep.add(WARN, "SDRplay API service", "not found (SDRconnect brings its own; SoapySDRPlay3 needs the API)",
                "install SDRconnect or the SDRplay API 3.15+ from sdrplay.com")
    others = [p for p in procs if p.lower() in {c.lower() for c in COMPETING}]
    if others:
        rep.add(INFO, "SDR programs running", ", ".join(sorted(set(others))),
                "only ONE program may use an SDRplay receiver. With source = sdrconnect keep SDRconnect and close the rest")


def check_sdrconnect(rep: Report, host: str, port: int, procs: list[str], device_name: str = "",
                     device_serial: str = "") -> dict:
    running = [p for p in procs if p.lower().startswith("sdrconnect")]
    if os.name == "nt":
        if len(running) > 1:
            rep.add(WARN, "SDRconnect", f"{len(running)} copies running", "close all but one SDRconnect")
        elif running:
            rep.add(OK, "SDRconnect process", running[0])
        else:
            rep.add(WARN, "SDRconnect process", "not running", "start SDRconnect with the receiver (RSP1A, RSP1B) connected")
    from . import sources, wsclient
    src = sources.SdrConnectSource(host, port, control=False)
    props = {}
    try:
        src.ws = wsclient.WebSocket(host, port, "/", timeout=3.0)
        src._get(["api_version", "valid_devices", "active_device", "can_control", "started", "device_sample_rate",
                  "device_center_frequency", "lna_state", "lna_state_min", "lna_state_max", "valid_antennas",
                  "active_antenna", "overload"], wait=4.0)
        props = dict(src.props)
    except ConnectionRefusedError:
        rep.add(FAIL, f"SDRconnect WebSocket API ({host}:{port})", "nothing is listening",
                "SDRconnect: Preferences -> WebSocket Server -> enable (port 5454), then run this check again")
        return {}
    except OSError as e:
        rep.add(FAIL, f"SDRconnect WebSocket API ({host}:{port})",
                f"something answers on the port, but not the SDRconnect API: {type(e).__name__}",
                "update SDRconnect to 1.0.6 or later and enable Preferences -> WebSocket Server")
        return {}
    finally:
        if src.ws:
            src.ws.close()
    if not props:
        rep.add(FAIL, f"SDRconnect WebSocket API ({host}:{port})", "connected, but no property was answered",
                "update SDRconnect to 1.0.6 or later (WebSocket API 1.0.3)")
        return {}
    rep.add(OK, f"SDRconnect WebSocket API ({host}:{port})", f"API {props.get('api_version', '?')}")
    dev = props.get("active_device") or ""
    valid = [d.strip() for d in props.get("valid_devices", "").split(",") if d.strip()]
    if dev:
        rep.add(OK, "SDR receiver in SDRconnect", f"active: {dev}; connected: {', '.join(valid) or dev}")
    elif valid:
        rep.add(WARN if len(valid) == 1 else FAIL, "SDR receiver in SDRconnect",
                f"none active; connected: {', '.join(valid)}",
                "the receiver opens the only one by itself" if len(valid) == 1 else
                "select one in SDRconnect, or set device_name in the configuration")
    else:
        rep.add(FAIL, "SDR receiver in SDRconnect", "no receiver",
                "check the receiver's USB cable (RSP1A, RSP1B); SDRconnect itself must show it")
    if device_name:
        if device_name == dev:
            rep.add(OK, "Configured receiver", f"{device_name} is active")
        elif device_name in valid:
            rep.add(INFO, "Configured receiver", f"{device_name} is connected; the receiver will switch to it")
        else:
            rep.add(FAIL, "Configured receiver", f"{device_name!r} is not connected (connected: "
                    f"{', '.join(valid) or 'none'})", "connect it, or clear device_name to use the active receiver")
    elif device_serial:
        rep.add(INFO, "Configured receiver", f"serial {device_serial}: SDRconnect's API reports names only, so it "
                "is checked when the receiver starts", "device_name is easier to check")
    else:
        rep.add(INFO, "Configured receiver", "none: the receiver uses whichever one SDRconnect has active")
    if props.get("lna_state_min") is not None:
        rep.add(INFO, "Receiver capabilities", f"LNA state {props.get('lna_state_min')}..{props.get('lna_state_max')}"
                f" at the current frequency; antennas: {props.get('valid_antennas') or 'not selectable'}")
    if props.get("can_control", "").lower() == "false":
        rep.add(WARN, "Device control", "SDRconnect cannot control the device (another client?)",
                "close other SDR programs, or set control = false to use SDRconnect's current settings")
    rate, cen = props.get("device_sample_rate"), props.get("device_center_frequency")
    rep.add(INFO, "SDRconnect now", f"sample rate {rate}, centre {cen} Hz, LNA state {props.get('lna_state')} "
            f"({props.get('lna_state_min')}..{props.get('lna_state_max')}), antenna {props.get('active_antenna')}, "
            f"streaming {props.get('started')}, overload {props.get('overload')}")
    return props


def check_soapy(rep: Report, args: str | None) -> None:
    try:
        import SoapySDR
    except ImportError:
        rep.add(INFO, "SoapySDR", "not installed (not needed with source = sdrconnect)")
        return
    try:
        found = SoapySDR.Device.enumerate(args or "")
        rep.add(OK, "SoapySDR", f"{len(found)} device(s): " + "; ".join(
            f"{d.get('driver', '?')} {d.get('label', '')} {d.get('serial', '')}" for d in map(dict, found)))
    except Exception as e:  # noqa: BLE001
        rep.add(WARN, "SoapySDR", f"enumerate failed: {e}")


def check_pluto_iio(rep: Report, uri: str) -> None:
    """pyadi-iio is importable and (if a URI is given) the Pluto answers. Read-only: nothing is written."""
    try:
        import adi  # noqa: F401
    except ImportError:
        rep.add(FAIL, "pyadi-iio", "not installed", "pip install pyadi-iio (libiio from the OS: apt install libiio0 libiio-utils)")
        return
    ver = getattr(adi, "__version__", "?")
    try:
        import iio
        ctx = iio.Context(uri) if uri else iio.scan_contexts() and iio.Context()
        rep.add(OK, "Pluto (libiio)", f"pyadi-iio {ver}; {uri or 'default'}: {ctx.attrs.get('hw_model', '?')} "
                f"fw {ctx.attrs.get('fw_version', '?')}")
    except Exception as e:  # noqa: BLE001
        rep.add(WARN, "Pluto (libiio)", f"pyadi-iio {ver} is installed; the device did not answer at {uri!r}: {e}")


def check_config(rep: Report, path: str | None, online: bool) -> object:
    from . import config as C
    try:
        cfg = C.load(path)
    except C.ConfigError as e:
        rep.add(FAIL, "Configuration", str(e), "run SETUP_TELEGRAM.bat")
        return None
    errs = C.validate(cfg)
    if errs:
        for e in errs:
            rep.add(FAIL, "Configuration", e, f"edit {cfg.path}")
    else:
        r = cfg.receiver
        rep.add(OK, "Configuration", f"{cfg.path}: source {r.source}, channel {r.channel_hz / 1e6:.6f} MHz, "
                f"{r.sample_rate:.0f} S/s, SDR centre {(r.channel_hz - r.lo_offset_hz) / 1e6:.6f} MHz")
    t = cfg.telegram
    if not t.enabled:
        rep.add(INFO, "Telegram", "forwarding disabled (enable it in SETUP_TELEGRAM.bat)")
        return cfg
    probs = C.token_file_problems(t.token_file) if t.token_file else ["no token_file"]
    if probs:
        for p in probs:
            rep.add(FAIL, "Telegram token file", p)
        return cfg
    rep.add(OK, "Telegram token file", "present and private")
    rep.add(OK if t.chat_id else FAIL, "Telegram chat id", "set" if t.chat_id else "not set")
    rep.add(OK if cfg.filters.allowed_sources else FAIL, "Allowed source callsigns",
            ", ".join(cfg.filters.allowed_sources) or "none")
    if online:
        from .telegram import BotApi, TelegramError
        try:
            api = BotApi(C.read_token(t.token_file))
            me = api.get_me()
            rep.add(OK, "Telegram getMe", f"bot @{me.get('username')}")
            ch = api.get_chat(t.chat_id)
            kind = ch.get("type")
            rep.add(OK if kind == "private" else WARN, "Telegram chat", f"type {kind}",
                    "" if kind == "private" else "the brief asks for a private chat with your own account")
        except (TelegramError, C.ConfigError, ValueError) as e:
            rep.add(FAIL, "Telegram online check", str(e))
    return cfg


def run(path: str | None = None, *, online: bool = False, as_json: bool = False) -> int:
    rep = Report()
    check_python(rep)
    check_core(rep)
    procs = _tasklist()
    cfg = check_config(rep, path, online)
    src = getattr(getattr(cfg, "receiver", None), "source", "sdrconnect")
    check_sdrplay(rep, procs)
    if src == "sdrconnect":
        check_sdrconnect(rep, cfg.receiver.host if cfg else "127.0.0.1", cfg.receiver.port if cfg else 5454, procs,
                         cfg.receiver.device_name if cfg else "", cfg.receiver.device_serial if cfg else "")
    if src == "pluto_iio":
        check_pluto_iio(rep, cfg.receiver.pluto_uri if cfg else "")
    if src in ("soapy", "pluto") or shutil.which("SoapySDRUtil"):
        check_soapy(rep, cfg.receiver.soapy_args if cfg and src == "soapy" else None)
    if as_json:
        print(json.dumps(rep.items, indent=1, ensure_ascii=False))
    else:
        print(rep.text())
    return 1 if rep.failed else 0
