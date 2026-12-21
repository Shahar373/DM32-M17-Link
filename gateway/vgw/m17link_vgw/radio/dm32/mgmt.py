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
            8: "STATUS_EXT", 9: "QUICK_REPLIES", 10: "GATEWAY_META", 11: "SESSION_HOLD", 12: "RELIABLE", 13: "DEVICE_STATUS", 14: "RX_EVENT", 15: "SIMULATION"}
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
        row("device_status", has(13), has(13),
            "no DEVICE_STATUS capability (bit 13, firmware PR #50/#51): the radio does not report its role, link state or counters"),
        row("role", has(10), role_declared, "no GATEWAY_META capability: the radio has no host-role concept" if not has(10)
            else "the radio supports the gateway role; the Gateway declares it only while it can acknowledge (see reliable_ownership)"),
        row("host_session", ext, ext, "no STATUS_EXT capability: no session / arming report"),
        row("channel", status.get("channel_busy") is not None, status.get("channel_busy") is not None,
            "the firmware does not report channel activity (F1, STATUS_EXT valid bit 0x20): TX stays blocked (G1)"),
        row("reliable_ownership", has(12), reliable_owner == "gateway",
            "no RELIABLE capability bit (firmware without PR #45): the radio's repeat behaviour for host packets is not announced; "
            "the Gateway sends once and reports TRANSMITTED, never delivered" if not has(12) else
            reliable_reason or "reported by the radio; the Gateway has not taken ownership"),
        row("inbound_metadata", has(10) and role_declared, has(10) and role_declared,
            "RX_META needs the gateway role (GATEWAY_META capability and a declared role); the Gateway declares it only while it can "
            "acknowledge (see reliable_ownership), so none is read now"),
        row("gps_position", False, False,
            "location VD packets are not forwarded to the host by this firmware profile (F2) and the adapter does not read them"),
        row("voice", has(5) or has(6), False, "the adapter carries text only; the voice path through the DM32 is not implemented"),
        row("signal_quality", has(10) and role_declared, has(10) and role_declared,
            "RSSI / quality arrive only in RX_META (gateway role); none is read while the role is not declared, so the Gateway "
            "reports none (never invented)"),
        row("health", True, True, ""),
    ]


def _sdk() -> dict:
    try:
        from m17link_gateway.hostmsg import sdk_interfaces
        return sdk_interfaces()
    except Exception:  # noqa: BLE001
        return {"mode": "unknown"}


def identity_check(gw_last: tuple | None, rec) -> dict:  # noqa: ANN001
    """Does the radio's "latest host packet" carry the message id the Gateway handed over last? ``agree`` is None whenever either
    side is unknown. Agreement means the radio QUEUED that very message id; it never means aired or delivered."""
    hp = rec.to_view()["last_host_packet"] if rec is not None else None
    out = {"gateway_last": None if gw_last is None else {"vd_type": gw_last[0], "vd_id": gw_last[1]},
           "radio_last": None if hp is None else {"vd_type": hp["vd_type"], "vd_id": hp["vd_id"], "queued": hp["queued"]},
           "agree": None, "meaning": "agreement = the radio was handed that exact message id; not transmitted, not delivered"}
    if gw_last is not None and hp is not None and hp["vd_id"] is not None:
        out["agree"] = (gw_last[0], gw_last[1]) == (hp["vd_type"], hp["vd_id"])
    return out


def classify(be, caps: int, connected: bool, stale: bool) -> dict:
    """One honest classification of the link and one of the device role, from what the radio reported (never from config).

    ``link``: disconnected | unsupported_firmware | stale | limited | degraded | healthy | unknown
      * disconnected: the serial link is down (cable, reconnecting, host restart in progress);
      * unsupported_firmware: the radio answered but is not M17Link firmware the Gateway can drive;
      * stale: connected, but the radio's last status or device record is older than the freshness bound (never shown as live);
      * limited: supported firmware that lacks capabilities the full management view uses (older firmware);
      * degraded: the radio itself reports a degraded link (role / declaration mismatch, TX inhibit, no channel report);
      * unknown: connected, but the radio's device record is incomplete or of an unknown version.
    ``role``: HANDHELD | GATEWAY | PC / TERMINAL | UNKNOWN (UNKNOWN = the radio does not report it, e.g. firmware without GET_DEVICE)."""
    a = be.adapter
    dev = be.device
    rec = dev["rec"] if be.device_fresh() else None
    role = rec.to_view()["role"] if rec is not None else None
    if a is None or be.state in ("stopped",) or (not connected and a.state.connection != "unsupported"):
        return {"link": "disconnected", "role": "UNKNOWN", "role_source": "none",
                "why": f"serial link {be.state}" + (f": {be.last_error}" if be.last_error else "")}
    if a.state.connection == "unsupported" or not (a.info and a.info.supported):
        return {"link": "unsupported_firmware", "role": "UNKNOWN", "role_source": "none",
                "why": (a.info.problem if a.info else "") or "not M17Link firmware"}
    out = {"role": role or "UNKNOWN", "role_source": "radio (GET_DEVICE)" if role else "not reported by this firmware"}
    if stale or (caps & (1 << 13) and dev["rec"] is not None and not be.device_fresh()):
        return out | {"link": "stale", "why": "the radio has not answered recently: shown values are the last known, not live"}
    if caps & (1 << 13) and dev["rec"] is None and dev["error"]:
        return out | {"link": "unknown", "why": dev["error"]}
    if rec is not None:
        v = rec.to_view()
        if v["link"] in ("degraded", "held", "disconnected") or v["link_why"]:
            return out | {"link": "degraded" if v["link"] != "held" else "degraded",
                          "why": "the radio reports: " + ", ".join(v["link_why"] or [v["link"]])}
    missing = [n for b, n in ((8, "STATUS_EXT"), (10, "GATEWAY_META"), (12, "RELIABLE"), (13, "DEVICE_STATUS")) if not caps & (1 << b)]
    if missing:
        return out | {"link": "limited", "why": "older firmware: no " + ", ".join(missing)}
    return out | {"link": "healthy", "why": ""}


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
                 "selected_on_radio": (be.device["rec"].to_view()["role"] if be.device["rec"] and be.device_fresh() else None),
                 "echoed_by_radio": (info.host_role if info else None), "radio": "host-attached DM32 (text TNC)",
                 "meta_available": bool(caps & (1 << 10)),
                 "note": "the Gateway declares the gateway role only while it can acknowledge texts itself; RX_META is not read"},
        "reliable": {"owner": be.capabilities().reliable_owner, "reason": be.capabilities().reliable_reason,
                     "requirements": be.reliable_requirements(), "role_error": be._role_err or None,
                     "counters": dict(be.role_counters), "sdk": _sdk()},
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
        "device": {"supported": bool(caps & (1 << 13)), "record": (be.device["rec"].to_view() if be.device["rec"] else None),
                   "age_s": round(now - be.device["wall"], 1) if be.device["wall"] else None, "fresh": be.device_fresh(),
                   "error": be.device["error"] or None, "polls": be.device["polls"], "errors": be.device["errors"],
                   "refused": be.device["refused"], "poll_every_s": be.DEVICE_POLL_S,
                   "identity_check": identity_check(snap.get("last_host_vd"), be.device["rec"] if be.device_fresh() else None),
                   "note": "read-only GET_DEVICE; a field without its valid bit is UNKNOWN (None), never a default"},
    }
    rm = snap.get("rx_meta")
    out["rx_meta"] = {"available": rm is not None, "count": snap.get("rx_meta_count", 0),
                      "last": None if rm is None else {k: rm[k] for k in ("rssi_dbm", "quality", "can", "crc_ok", "location_vd")}
                      | {"age_s": round(max(0.0, now - rm["at"]), 1)},
                      "note": "the radio's measurement of its LAST reception (read-only); not tied to a message; absent unless the "
                              "gateway role is declared or receive event ids are on"}
    # RC2.3 C5: how many reports got their own level, and why the others did not (m17link.rx_assoc)
    out["rx_assoc"] = {"supported": bool(caps & (1 << 14)), "active": bool(info and info.rx_events),
                       "counters": snap.get("rx_assoc") or {}, "rssi_basis": "estimated: not calibrated on this radio"}
    out["state"] = classify(be, caps, connected, bool(snap.get("stale")))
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
