# SPDX-License-Identifier: MIT
"""Link quality and radio health, read from the radio's own debug view (docs/phase10/WEB_DASHBOARD.md).

The radio reports per-transmission counts in its debug view (lq.* keys, docs/architecture/LINK_QUALITY_BACKEND.md)
and its health (health.*). This service reads that view, read only, at view_interval_s when [radio] view_url is set
(simulation: the SimWorld's view, labelled). Nothing is estimated: a value the radio did not send is None and shown as
"unavailable". lq.scaled = 1 means the radio halved every count of a long transmission together: the ratios stay
exact, the counts are smaller than the frames received. It is not a reception fault.

The gateway's own evidence (packets it received per station, from KISS) is kept apart from the radio's measurements.
"""
from __future__ import annotations

import threading
import time

from m17link.health import fetch_view

from . import db as D

LQ_INT = ("frames", "frames_bad", "lich_bad", "fn_missing", "bits_corrected", "corrected_ppm", "rssi_avg_dbm",
          "unattributed")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_lq(view: dict) -> dict | None:
    src = (view.get("lq.src") or "").strip()
    if not src or src == "-":
        return None
    out = {"src": src.upper(), "active": _int(view.get("lq.active")) == 1, "late": _int(view.get("lq.late")) == 1,
           "scaled": _int(view.get("lq.scaled")) == 1}
    for k in LQ_INT:
        out[k] = _int(view.get("lq." + k))
    f, bad = out["frames"], out["frames_bad"]
    out["frame_success"] = None if not f else round((f - (bad or 0)) / f, 4)
    return out


class LinkQualityService:
    def __init__(self, core):
        self.core = core
        self.url = core.cfg.radio.view_url
        self.interval = max(1.0, core.cfg.radio.view_interval_s)
        self.view: dict | None = None
        self.view_at: str | None = None
        self.view_source = "simulation" if core.sim is not None else ("radio" if self.url else "none")
        self.last_lq: dict | None = None
        self._last_key = None
        self._next = 0.0
        self._fetching = False

    def process(self) -> None:
        now = time.monotonic()
        if now < self._next or self.view_source == "none":
            return
        self._next = now + self.interval
        if self.core.sim is not None:
            self._got(self.core.sim.view())
        elif not self._fetching:
            # the HTTP read must not hold the pump: it runs in a short-lived thread
            self._fetching = True
            threading.Thread(target=self._fetch, name="radio-view", daemon=True).start()

    def _fetch(self) -> None:  # pragma: no cover - needs a radio's HTTP server
        try:
            v = fetch_view(self.url, timeout=2.0)
        finally:
            self._fetching = False
        with self.core.lock:
            self._got(v)

    def _got(self, v: dict | None) -> None:
        self.view = v
        self.view_at = D.utcnow() if v is not None else self.view_at
        lq = parse_lq(v) if v else None
        if lq is None:
            return
        key = (lq["src"], lq["frames"], lq["frames_bad"], lq["scaled"])
        self.last_lq = lq
        if key == self._last_key or lq["active"]:
            return                     # record a transmission once, when it has ended
        self._last_key = key
        sim = int(self.core.simulated)
        self.core.db.insert("link_metrics", {
            "at": D.utcnow(), "callsign": lq["src"], "source": "radio-lq", "rssi_dbm": lq["rssi_avg_dbm"],
            "frames": lq["frames"], "frames_lost": lq["frames_bad"], "bits_corrected": lq["bits_corrected"],
            "lich_failures": lq["lich_bad"], "scaled": int(lq["scaled"]), "simulated": sim})
        if lq["rssi_avg_dbm"] is not None:
            self.core.db.execute("UPDATE contacts SET last_rssi = ? WHERE callsign = ?", (lq["rssi_avg_dbm"], lq["src"]))
        self.core.bus.publish("metrics.updated", {"link": lq, "simulated": bool(sim)})

    def health(self) -> dict:
        return {"problem": ""}

    def radio_health(self) -> dict:
        """The radio's health.* values as typed fields, unavailable = None."""
        from m17link.health import FIELDS, _typed
        v = self.view or {}
        return {"source": self.view_source, "at": self.view_at, "simulated": self.view_source == "simulation",
                "fields": [{"key": k, "label": lab, "value": _typed(v.get(k), kind)} for k, lab, kind in FIELDS
                           if k.startswith("health.")]}


def station_quality(core, callsign: str) -> dict:
    """What the gateway knows about one station's link, from evidence only."""
    cs = callsign.upper()
    c = core.db.one("SELECT * FROM contacts WHERE callsign = ?", (cs,))
    rx = core.db.one("SELECT COUNT(*) AS n, MAX(at) AS last FROM link_metrics WHERE callsign = ? AND source = 'kiss'",
                     (cs,))
    rows = core.db.query("SELECT * FROM link_metrics WHERE callsign = ? AND source = 'radio-lq' ORDER BY id DESC "
                         "LIMIT 20", (cs,))
    tx = [dict(r, scaled=bool(r["scaled"]), simulated=bool(r["simulated"]),
               frame_success=None if not r["frames"] else round((r["frames"] - (r["frames_lost"] or 0)) / r["frames"], 4))
          for r in rows]
    out = {"callsign": cs, "known": c is not None, "last_heard": c["last_heard"] if c else None,
           "packets_received": rx["n"], "last_packet": rx["last"], "transmissions": tx,
           "delivered": c["delivered"] if c else 0, "failed": c["failed"] if c else 0,
           "rssi_dbm": tx[0]["rssi_dbm"] if tx else None, "scaled": bool(tx and tx[0]["scaled"]),
           "simulated": bool((c and c["simulated"]) or (tx and tx[0]["simulated"]))}
    if c is None:
        out["summary"] = f"{cs}: never heard."
        return out
    lines = [f"{cs}: last heard {c['last_heard'] or 'never'} (heard is not online)",
             f"Packets received by the gateway: {rx['n']}; delivered to it: {out['delivered']}, failed: {out['failed']}"]
    if tx:
        t = tx[0]
        fs = "unavailable" if t["frame_success"] is None else f"{t['frame_success'] * 100:.1f}%"
        rs = "unavailable" if t["rssi_dbm"] is None else f"{t['rssi_dbm']} dBm"
        lines.append(f"Last voice transmission (radio's counts): frames {t['frames']}, good {fs}, RSSI {rs}"
                     + (", SCALED: counts were halved during a long transmission; the percentages are exact"
                        if t["scaled"] else ""))
    else:
        lines.append("Voice link quality: unavailable (no transmission measured by the radio)")
    if out["simulated"]:
        lines.append("[SIMULATION]")
    out["summary"] = "\n".join(lines)
    return out
