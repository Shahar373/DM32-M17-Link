# SPDX-License-Identifier: MIT
"""DM32 management view: what the Gateway KNOWS about the connected DM32, never what the configuration hopes.

Everything here is derived from the radio's own reports (GET_INFO capabilities, GET_STATUS, the connection state of the
exclusive serial link). A feature is "supported" only when the radio reported the capability bit AND the Gateway
implements the path; otherwise it is listed as unsupported with the reason. Nothing here writes to the radio.
``simulated`` is true when the device says it is a simulation (capability bit 15) or the backend was built on a virtual
radio; a simulated radio is never shown as hardware.
"""
from __future__ import annotations

import os
import time

# KISS capability bits (docs/protocol/KISS_INTERFACE.md). Bit 12 (RELIABLE) comes with firmware PR #45; the Gateway names
# it here so that a radio that reports it is shown correctly even with an older SDK.
CAP_BITS = {0: "RX_STREAM", 1: "RX_PACKET", 2: "TX_STREAM", 3: "TX_PACKET", 4: "BERT", 5: "VOICE_3200", 6: "VOICE_1600",
            8: "STATUS_EXT", 9: "QUICK_REPLIES", 10: "GATEWAY_META", 11: "SESSION_HOLD", 12: "RELIABLE", 15: "SIMULATION"}
ALLOWED_BAUD = (115200,)                    # the radio's UART0 (CH340 cable) speed; others are refused by validate()


def capability_list(caps: int) -> list[dict]:
    return [{"bit": b, "name": n, "reported": bool(caps & (1 << b))} for b, n in CAP_BITS.items()]


def features(caps: int, status: dict, connected: bool, *, role_declared: bool, reliable_owner: str = "none",
             reliable_reason: str = "") -> list[dict]:
    """The ten items of the DM32 plan, each with ``supported`` and, when not, why. ``used`` = the Gateway uses it today."""
    has = lambda b: bool(caps & (1 << b))  # noqa: E731
    ext = has(8)

    def row(key, supported, used, why=""):
        return {"key": key, "supported": bool(supported) and connected, "used": bool(used) and bool(supported) and connected,
                "reason": "" if supported and connected else (why if connected else "the DM32 is not connected")}
    return [
        row("identity", True, True, ""),
        row("role", has(10), role_declared, "no GATEWAY_META capability: the radio has no host-role concept" if not has(10)
            else "the radio supports the gateway role; the Gateway declares it only while it can acknowledge (see reliable_ownership)"),
        row("host_session", ext, ext, "no STATUS_EXT capability: no session / arming report"),
        row("channel", status.get("channel_busy") is not None, status.get("channel_busy") is not None,
            "the firmware does not report channel activity (F1, STATUS_EXT valid bit 0x20): TX stays blocked (G1)"),
        row("reliable_ownership", has(12), reliable_owner == "gateway",
            "no RELIABLE capability bit (firmware without PR #45): the radio's repeat behaviour for host packets is not announced; "
            "the Gateway sends once and reports TRANSMITTED, never delivered" if not has(12) else
            reliable_reason or "reported by the radio; the Gateway has not taken ownership"),
        row("inbound_metadata", has(10) and role_declared, False,
            "RX_META needs the gateway role (GATEWAY_META capability and a declared role); the Gateway declares none yet"),
        row("gps_position", False, False,
            "location VD packets are not forwarded to the host by this firmware profile (F2) and the adapter does not read them"),
        row("voice", has(5) or has(6), False, "the adapter carries text only; the voice path through the DM32 is not implemented"),
        row("signal_quality", has(10) and role_declared, False,
            "RSSI / quality arrive only in RX_META (gateway role); not read, so the Gateway reports none (never invented)"),
        row("health", True, True, ""),
    ]


def snapshot(be) -> dict:
    """Management view of a Dm32SerialBackend ``be``. Safe to call at any time; reads cached state only."""
    a = be.adapter
    info = a.info if a else None
    caps = int(info.capabilities) if info else 0
    st = (a.state.status if a else {}) or {}
    connected = bool(a and a.connected)
    now = time.time()
    snap = a.snapshot() if a else {}
    armed, why = be.armed_effective() if a else (False, "the DM32 is not connected")
    simulated = bool(be.device_simulated or caps & (1 << 15) or (info and info.simulated))
    ch = be.channel_state()
    last = a.state.last_status_at if a else 0.0
    d = be.cfg.radio.dm32
    out = {
        "backend": "dm32", "simulated": simulated,
        "identity": {"model": "Baofeng DM32-UV (M17Link firmware)" if connected else None,
                     "firmware": (info.firmware if info else "") or None, "profile": (info.profile if info else "") or None,
                     "own_callsign": (info.own_src if info else None), "channel_can": (info.channel_can if info else None),
                     "max_tx_seconds": (info.max_tx_seconds if info else None), "supported": bool(info and info.supported),
                     "problem": (info.problem if info else "") or None},
        "role": {"declared": "gateway" if (info and info.host_role == 1) else "none" if (info and info.host_role == 0) else "none",
                 "echoed_by_radio": (info.host_role if info else None), "radio": "host-attached DM32 (text TNC)",
                 "meta_available": bool(caps & (1 << 10)),
                 "note": "the Gateway declares the gateway role only while it can acknowledge texts itself; RX_META is not read"},
        "reliable": {"owner": be.capabilities().reliable_owner, "reason": be.capabilities().reliable_reason,
                     "requirements": be.reliable_requirements(), "role_error": be._role_err or None,
                     "counters": dict(be.role_counters)},
        "serial": {"state": be.state, "connected": connected, "port": d.port, "baudrate": d.baudrate,
                   "since": be.state_since, "exclusive_lock": True, "lock_dir": d.lock_dir or None},
        "kiss": {"protocol_version": (info.protocol_version if info else None), "status_ext": st.get("status_ext", 0),
                 "stale": bool(snap.get("stale"))},
        "capabilities": capability_list(caps),
        "features": features(caps, st, connected, role_declared=bool(info and info.host_role == 1),
                              reliable_owner=be.capabilities().reliable_owner, reliable_reason=be.capabilities().reliable_reason),
        "channel": {"state": ch.state or None, "busy": ch.busy, "rx_active": ch.rx_active, "age_s": ch.age_s,
                    "detail": ch.detail or None, "reported": ch.busy is not None},
        "authorization": {"armed": armed, "reason": why or None, "device_armed": bool(st.get("armed")),
                          "arm_pending": bool(st.get("arm_pending")), "tx_inhibit": a.tx_inhibit if a else None,
                          "tx_enabled_in_config": bool(be.cfg.radio.tx_enabled), "session": be.session.to_dict()},
        "last_communication": {"at": last or None, "age_s": round(now - last, 1) if last else None},
        "counters": (snap.get("counters") or {}) | {
            "rx_messages": (snap.get("sdk_stats") or {}).get("rx_messages"), "tx_messages": (snap.get("sdk_stats") or {}).get("tx_messages"),
            "reconnects": snap.get("reconnects"), "restarts_seen": snap.get("restarts_seen")},
        "connection": {"disconnect_reason": (be.last_error or snap.get("last_error") or None) if not connected else None,
                       "reconnect": ("in progress" if be.state in ("connecting", "reconnecting") else "not needed" if connected
                                     else "idle"), "reconnects": snap.get("reconnects", 0),
                       "backoff_s": be.cfg.radio.reconnect_backoff_s},
        "line": be.line.to_dict(),
    }
    return out


def validate_config(port: str, baudrate: int, lock_dir: str = "") -> dict:
    """Safe configuration validation: stats and permission checks only. It never opens the serial port (so it can neither
    disturb a running link nor key a radio) and never writes anything."""
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
    add("baudrate", baudrate in ALLOWED_BAUD, f"{baudrate} (the DM32 UART0 / CH340 link runs at {ALLOWED_BAUD[0]})")
    add("port_syntax", bool(port) and (port.startswith("/dev/") or port.upper().startswith("COM")),
        f"{port!r}: a device path like /dev/ttyUSB0 or /dev/serial/by-id/...; a TCP address is for tests only")
    exists = os.path.exists(port) if port.startswith("/dev/") else None
    add("port_exists", exists is not False, "present" if exists else "not present now (unplugged or another name)" if exists is False
        else "not checked (not a /dev path)")
    if exists:
        add("port_access", os.access(port, os.R_OK | os.W_OK), "read/write permission for the service user "
            "(group dialout); checked without opening the port")
    ld = lock_dir or os.environ.get("M17LINK_RUN_DIR") or ""
    if ld:
        add("lock_dir", os.path.isdir(ld) and os.access(ld, os.W_OK), f"{ld}: the shared device-lock directory must be writable")
    return {"ok": all(c["ok"] for c in checks), "checks": checks,
            "note": "static checks only: the serial port was not opened and nothing was sent to a radio"}
