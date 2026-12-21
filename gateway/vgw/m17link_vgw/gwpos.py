# SPDX-License-Identifier: MIT
"""RC2.3 C4: the Gateway's own position, read-only, with explicit provenance, validity and freshness.

Sources that exist today (audit in docs/rc2-3/PHASE_C4.md, "Gateway position sources"):

* ``configured``: ``[gateway] latitude/longitude`` typed in by the operator. A stationary position, never a GNSS fix
  (D1 ``fix`` = 3 "not GNSS"); it has no measurement time, so no age.
* ``simulated_gnss``: fixes fed explicitly by the simulator or a test (:class:`SimulatedGnss`). SIMULATION only.

Not available (and therefore never reported): the DM32's own GPS (neither KISS nor GET_DEVICE carries a position),
an external GNSS receiver (no gpsd/NMEA reader in the Gateway). Nothing here estimates or fabricates a position: with
no source the answer is ``source="none"`` without coordinates.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Optional

from .location import LocationError, validate

GNSS_STALE_S = 30.0          # a GNSS fix older than this is not current (1 Hz receivers; generous for the simulator)


@dataclass(frozen=True)
class GatewayPosition:
    source: str                      # configured | simulated_gnss | none
    valid: bool                      # usable for distance/bearing
    lat: Optional[float] = None
    lon: Optional[float] = None
    gnss_fix: Optional[bool] = None  # None: not a GNSS source; False: GNSS without fix
    measured_at: Optional[float] = None
    age_s: Optional[float] = None    # None: stationary (configured) or unknown
    stale: bool = False
    simulated: bool = False
    note: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def gws1_pos_src(self) -> Optional[str]:
        """The GWS1 ``pos_src`` this position is reported as."""
        if self.source == "configured":
            return "configured"
        if self.source == "simulated_gnss":
            return "simulated" if self.valid else "gnss_no_fix"
        return "none"


class SimulatedGnss:
    """Explicit simulated GNSS input. Nothing is generated: only what ``feed`` was given."""

    def __init__(self):
        self.last: Optional[dict] = None

    def feed(self, lat: Optional[float], lon: Optional[float], fix: bool, at: Optional[float] = None) -> None:
        if fix:
            lat, lon = validate(lat, lon)
        self.last = {"lat": lat if fix else None, "lon": lon if fix else None, "fix": bool(fix),
                     "at": time.time() if at is None else at}


class GatewayPositionService:
    def __init__(self, cfg, gnss: Optional[SimulatedGnss] = None):
        self.cfg, self.gnss = cfg, gnss

    def configured(self) -> Optional[GatewayPosition]:
        g = self.cfg.gateway
        if g.latitude is None or g.longitude is None:
            return None
        try:
            lat, lon = validate(g.latitude, g.longitude)
        except LocationError as e:
            return GatewayPosition("none", False, note=f"configured coordinates rejected: {e}")
        return GatewayPosition("configured", True, lat, lon, note="stationary, typed in; not a GNSS fix")

    def current(self, now: Optional[float] = None) -> GatewayPosition:
        """Priority: a fresh simulated GNSS fix, then the configured position, then nothing."""
        now = time.time() if now is None else now
        conf = self.configured()
        s = self.gnss.last if self.gnss else None
        if s is not None:
            age = max(0.0, now - s["at"])
            if s["fix"] and age <= GNSS_STALE_S:
                return GatewayPosition("simulated_gnss", True, s["lat"], s["lon"], True, s["at"], age,
                                       simulated=True, note="SIMULATION")
            if conf is None or not conf.valid:
                return GatewayPosition("simulated_gnss", False, None, None, bool(s["fix"]), s["at"], age,
                                       stale=bool(s["fix"]), simulated=True,
                                       note="simulated GNSS fix too old" if s["fix"] else "simulated GNSS, no fix")
        if conf is not None:
            return conf
        return GatewayPosition("none", False, note="no Gateway position source configured")
