# SPDX-License-Identifier: MIT
"""What the operator needs to know, in one answer: who is which radio, its role (``fp31.role``), the communication mode
(``fp31.linkmode``), why nothing may be transmitted, and how fresh the data is.

Only what was observed is reported. An unknown value is ``unknown`` and an absent one is ``None``; neither is zero.
Nothing here transmits, opens a port or changes a setting.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

DATA_CONFIRMED_S = 600.0          # an acknowledgement newer than this confirms the data path (C10)
MODES = ("m17_3200", "m17_1600", "hd_live", "hd_data", "fm", "dmr", "text_only", "location_only", "unknown")
LINKED = ("connected", "idle", "rx", "tx")


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def role(gw) -> dict:
    """``fp31.role`` v1 as far as this gateway can know it. A connected cable is never enough for ``gateway``."""
    b = gw.backend
    live = b.state in LINKED
    a = getattr(b, "adapter", None)
    info = a.info if a is not None and getattr(a, "connected", False) else None
    rec = None
    if live and getattr(b, "device", None) and b.device.get("rec") is not None and b.device_fresh():
        rec = b.device["rec"].to_view()
    declared = bool(info is not None and info.host_role == 1)
    selected = str((rec or {}).get("role") or "").upper()
    effective = {"HANDHELD": "handheld", "GATEWAY": "gateway", "PC / TERMINAL": "terminal"}.get(selected, "unknown")
    own = str(getattr(info, "own_src", None) or "").strip().upper()
    return {"schema": "fp31.role", "version": 1,
            "requested": "auto",                     # the gateway only ever asks through the host role, when it may
            "effective": effective,
            "source": "radio_key" if effective != "unknown" else "default",
            "evidence": {"host_session": info is not None, "host_role_declared": declared,
                         # None: the radio did not say what its own callsign is
                         "callsign_match": own == gw.cfg.gateway.callsign.upper() if own else None,
                         "host_heartbeat_age_s": None}}


def link_mode(gw, now: float | None = None) -> dict:
    """``fp31.linkmode`` v1. ``requested`` is what a voice transmission from this gateway would use now; ``effective``
    is only what is being transmitted or received, never a guess."""
    now = time.time() if now is None else now
    b = gw.backend
    linked = b.state in LINKED and not gw.lease.active
    caps = b.capabilities()
    codecs = tuple(caps.live_codecs) if caps.live_voice else ()
    requested = "hd_live" if "imbe_4400" in codecs else "m17_3200" if caps.tx_voice else "text_only" if caps.tx_packet else "unknown"
    if gw.ptt.active:
        effective, reason = requested, "live_voice"
    elif gw.scheduler.tx_active:
        effective, reason = "unknown", "transmitting"
    else:
        effective, reason = "unknown", "no_traffic"
    last_ack = gw.db.scalar("SELECT MAX(updated_at) FROM messages WHERE state='ACKNOWLEDGED'")
    data = "lost" if not linked else "confirmed" if last_ack and now - last_ack <= DATA_CONFIRMED_S else "unconfirmed"
    return {"schema": "fp31.linkmode", "version": 1, "requested": requested, "effective": effective, "reason": reason,
            "since": _iso(gw.started), "voice": "unknown" if linked else "lost", "data": data}


def refusal(gw) -> dict | None:
    """Why nothing may be transmitted now, as a stable code; ``None`` when a transmission would be accepted."""
    if gw.cfg.rx_only:
        return {"code": "receive_only", "detail": "the gateway is receive-only"}
    if gw.lease.active:
        return {"code": "radio_leased", "detail": gw.gate.hold}
    if gw.backend.state not in LINKED:
        return {"code": "radio_silent", "detail": f"radio state: {gw.backend.state}"}
    d = gw.scheduler.check(channel=True)
    return None if d.allowed else {"code": d.reason, "detail": d.detail}


def radios(gw) -> list[dict]:
    """The two radios of the system, from the configuration and what was heard."""
    me = gw.cfg.gateway.callsign.upper()
    out = [{"id": "vehicle", "callsign": me, "kind": "gateway_radio", "state": gw.backend.state, "heard_age_s": None,
            "position_status": None, "position_age_s": None}]
    field = gw.cfg.field.station
    if field:
        st = gw.stations.get(field)
        p = gw.location.current(field, hd=False) if st else None
        seen = st.get("last_seen") if st else None
        out.append({"id": "field", "callsign": field.upper(), "kind": "handheld", "state": None,
                    "heard_age_s": round(max(0.0, time.time() - seen), 1) if seen else None,
                    "position_status": p["status"] if p else "missing", "position_age_s": p["age_s"] if p else None})
    return out


def pending(gw) -> dict:
    n = lambda table, state: int(gw.db.scalar(f"SELECT COUNT(*) FROM {table} WHERE direction='out' AND state=?", (state,)) or 0)  # noqa: E731
    return {k: {"queued": n(t, "QUEUED"), "held": int(gw.db.scalar(f"SELECT COUNT(*) FROM {t} WHERE state='QUEUED' AND held=1") or 0),
                "unknown": n(t, "DELIVERY_UNKNOWN")} for k, t in (("messages", "messages"), ("voice", "voice"))}


def snapshot(gw) -> dict:
    return {"radios": radios(gw), "role": role(gw), "link_mode": link_mode(gw), "tx_refusal": refusal(gw),
            # PD-40: the radio's own key wins over a waiting burst. During a computer transmission the DM32 does not see
            # its operator's PTT on this cable, so nothing promises an immediate stop.
            "ptt_priority": {"policy": "local", "immediate_during_host_tx": False, "hardware_verified": False},
            "pending": pending(gw), "at": time.time()}
