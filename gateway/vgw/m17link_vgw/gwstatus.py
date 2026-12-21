# SPDX-License-Identifier: MIT
"""RC2.3 C4: Gateway status (GWS1) provider and the return-telemetry bodies. Nothing here transmits: the production path
that hands these bytes to a radio (off by default) is ``returntel.py`` (C4B).

* :class:`GatewayStatusProvider` turns the Gateway's own recorded state (radio backend state, TX scheduler, alerts,
  NetworkMonitor's last probe, TelegramService state) into a :class:`m17link.telemetry.gws1.GWS1`. ``mock`` replaces
  any field with an explicit test input; nothing is probed (no Internet check, no Telegram request is made here).
* :func:`build_return` builds the VD envelopes the Gateway WOULD send to the field handheld: GWS1 (type 10),
  D1 (its own position, when it has a source) and DT1 (role gateway: uptime and its RSSI of the handheld), for the
  preview only: no backend is called and no TX queue is touched.
"""
from __future__ import annotations

import struct
import time
from typing import Optional

from m17link import vdata
from m17link.telemetry import devtel, gws1, locv2d

from .gwpos import GatewayPosition

HOST_CONNECTED = ("connected", "rx", "tx")
HOST_DEGRADED = ("reconnecting", "connecting")
HOST_DOWN = ("unavailable", "error", "disconnected")
SERVICE_ALERTS = ("database", "disk", "tx_stuck")
PROBE_MAX_S = 90.0           # an Internet probe (one every 30 s) older than this says nothing about now: unknown
RSSI_FRESH_S = 1012          # DT1 rssi_age range


def _boot_epoch(db) -> int:
    """A Gateway start counter (meta ``gws1_boot_count``), counted once per Gateway object."""
    n = int(db.scalar("SELECT value FROM meta WHERE key='gws1_boot_count'") or 0) + 1
    db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('gws1_boot_count', ?)", (str(n),))
    return n % 16


def _version(v: str) -> tuple[Optional[int], Optional[int]]:
    try:
        a, b = (int(x) for x in str(v).split(".")[:2])
    except (TypeError, ValueError):
        return None, None
    return (a if 0 <= a <= 14 else None), min(b, 14) if b >= 0 else None


class GatewayStatusProvider:
    def __init__(self, gw, pos=None):
        self.gw, self.pos = gw, pos
        self.boot_epoch = _boot_epoch(gw.db)
        self.mock: dict = {}          # explicit test inputs: host/radio/service/internet/bridge/status_age_s/...

    def _host_radio(self) -> tuple[Optional[str], Optional[str]]:
        st = self.gw.backend.state
        if st in HOST_CONNECTED:
            return "connected", ("degraded" if self.gw.scheduler.stuck else "ok")
        if st in HOST_DEGRADED:
            return "degraded", "degraded"
        if st in HOST_DOWN:
            return "disconnected", "unavailable"
        return None, None

    def snapshot(self, now: Optional[float] = None) -> tuple[gws1.GWS1, dict]:
        """(GWS1, provenance): provenance says per field where the value came from (recorded / mock / unknown)."""
        gw, now = self.gw, time.time() if now is None else now
        prov: dict = {}
        host, radio = self._host_radio()
        prov["host"] = prov["radio"] = f"backend.state={gw.backend.state}"
        errs = [a["code"] for a in gw.alerts() if a.get("level") == "error" and a.get("code") in SERVICE_ALERTS]
        service = "degraded" if errs else "ok"
        prov["service"] = f"alerts {errs}" if errs else "no service error alert"
        ages = []
        net = gw.network
        if net.internet_ok is None or not net.last_check:
            internet, prov["internet"] = None, "never checked"
        elif now - net.last_check > PROBE_MAX_S:
            internet, prov["internet"] = None, f"last probe {now - net.last_check:.0f} s ago: too old"
        else:
            internet = "connected" if net.internet_ok else "disconnected"
            ages.append(max(0.0, now - net.last_check))
            prov["internet"] = "NetworkMonitor last probe" + (" (simulated world)" if net.world is not None else "")
        caps = ["rx_v1", "rx_d1", "rx_dt1"]
        tg = gw.telegram
        if tg is None:
            bridge, prov["bridge"] = None, "not configured"
        else:
            caps.append("chat_bridge")
            bridge = {"online": "online", "degraded": "degraded", "connecting": "degraded",
                        "offline": "offline"}.get(tg.state)
            prov["bridge"] = f"TelegramService.state={tg.state}" + (" (mock API)" if tg.api.simulated else "")
        p: Optional[GatewayPosition] = self.pos.current(now) if self.pos else None
        pos_src = p.gws1_pos_src if p else None
        prov["pos_src"] = p.source if p else "no position service"
        rt = getattr(gw, "return_telemetry", None)
        if rt is not None and rt.cfg.enabled:
            caps += ["return_dt1"] + (["return_d1"] if p is not None and p.source != "none" else [])
        major, minor = _version(gw.version)
        v = dict(host=host, radio=radio, service=service, internet=internet, bridge=bridge, pos_src=pos_src,
                 status_age_s=max(ages) if ages else 0.0, caps=tuple(caps), sw_major=major, sw_minor=minor,
                 boot_epoch=self.boot_epoch)
        for k, x in self.mock.items():
            v[k] = x
            prov[k] = "mock"
        if v.get("bridge") is not None and "chat_bridge" not in v["caps"]:
            v["caps"] = tuple(v["caps"]) + ("chat_bridge",)
        return gws1.GWS1(**v), prov


def envelope(t: int, body: bytes, vd_id: int) -> bytes:
    b = bytes([vdata.MAGIC, t, 0]) + struct.pack(">H", vd_id & 0xFFFF) + bytes([len(body)]) + body
    return b + struct.pack(">H", vdata.crc16(b))


def d1_body(p: GatewayPosition) -> Optional[bytes]:
    if p.source == "none":
        return None                                  # no source: nothing is sent, nothing is made up
    if not p.valid:
        return locv2d.encode(fix=locv2d.FIX_NONE, age_s=None)
    fix = locv2d.FIX_OTHER if p.source == "configured" else locv2d.FIX_GNSS
    return locv2d.encode(fix=fix, lat=p.lat, lon=p.lon, age_s=p.age_s)


def dt1_body(gw, field: str, now: float) -> bytes:
    """The level is the last one measured on a packet FROM ``field``, with the age of that measurement. A DM32's level is an
    uncalibrated estimate (stations.rssi_basis); DT1 has no field that says so."""
    st = gw.stations.get(field) if field else None
    rssi = (st or {}).get("rssi_dbm")
    at = (st or {}).get("link_at")
    kw = {}
    if rssi is not None and at and now - at <= RSSI_FRESH_S and -254 <= round(rssi) <= 0:
        kw = dict(rssi_dbm=int(round(rssi)), rssi_kind="last", rssi_age_s=max(0, int(now - at)),
                  rssi_tag=devtel.addr_tag(field))
    return devtel.encode(devtel.DT1(role="gateway", caps=frozenset({"text", "ack"}),
                                    uptime_s=int(max(0.0, now - gw.started)), **kw))


def build_return(gw, provider: GatewayStatusProvider, vd_id: int, now: Optional[float] = None) -> dict:
    """The return telemetry the Gateway would send now, as bytes. SIMULATION: never handed to a backend."""
    now = time.time() if now is None else now
    field = gw.cfg.field.station
    if not field:
        return {"dst": None, "packets": [], "reason": "no field station configured", "transmitted": False}
    g, prov = provider.snapshot(now)
    t = gws1.VD_TYPE_PROPOSED
    out = [{"kind": "gws1", "vd_type": t, "raw": envelope(t, gws1.encode(g), vd_id)}]
    p = provider.pos.current(now) if provider.pos else None
    b = d1_body(p) if p else None
    if b is not None:
        out.append({"kind": "d1", "vd_type": vdata.LOCATION, "raw": envelope(vdata.LOCATION, b, vd_id + 1)})
    out.append({"kind": "dt1", "vd_type": devtel.VD_TYPE_PROPOSED,
                "raw": envelope(devtel.VD_TYPE_PROPOSED, dt1_body(gw, field, now), vd_id + 2)})
    return {"src": gw.cfg.gateway.callsign, "dst": field, "status": g, "provenance": prov,
            "position": p.to_dict() if p else None, "packets": out, "transmitted": False}
