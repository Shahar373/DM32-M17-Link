# SPDX-License-Identifier: MIT
"""Link quality history along a route (RC2.2, EXPERIMENTAL, host only).

A sample is kept only when it belongs to ONE identified reception:

* ``local``  - this Gateway's radio measured it (RX_META paired by ``position_rx`` with that very packet:
               ``reception_source == "local_rx_meta"``). Provenance MEASURED.
* ``remote`` - another station reported what it measured of our transmission (``add_remote``). Provenance REMOTE.

The two are stored apart and never mixed in one series. A free-floating RSSI reading (radio view, SDR level) without a
message identity is refused: it is not associated with any position. ``map_points`` places a sample only where the
report itself carried a usable position, never between reports: nothing is said about unmeasured areas.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from .model import SCHEMA, TelemetryRecord, iso


@dataclass(frozen=True)
class LinkSample:
    station: str                     # whose report was received (local) / who reported (remote)
    message_id: str
    time: float                      # host receive time of the measured reception
    kind: str                        # "local" | "remote"
    rssi_dbm: Optional[float]
    snr_db: Optional[float]
    quality: Optional[int]
    valid: bool                      # the measurement is in range and complete enough to use
    latitude: Optional[float] = None  # position the measured report itself carried (usable fix only)
    longitude: Optional[float] = None
    reporter: Optional[str] = None   # remote only: who measured


def _valid(rssi, snr, quality) -> bool:
    if rssi is None and snr is None and quality is None:
        return False
    return (rssi is None or -160 <= rssi <= 10) and (snr is None or -40 <= snr <= 60) and \
        (quality is None or 0 <= quality <= 255)


@dataclass
class LinkQualityHistory:
    maxlen: int = 4096
    local: deque = field(default_factory=deque)
    remote: deque = field(default_factory=deque)
    refused: int = 0

    def __post_init__(self):
        self.local = deque(self.local, maxlen=self.maxlen)
        self.remote = deque(self.remote, maxlen=self.maxlen)

    def add_record(self, r: TelemetryRecord) -> Optional[LinkSample]:
        """Take the reception metadata of a received report, if it carries its own measurement and identity."""
        if r.reception_source is None or not r.message_id:
            self.refused += 1
            return None
        pos = r.usable_position
        s = LinkSample(r.station, r.message_id, r.received_time,
                       "local" if r.reception_source == "local_rx_meta" else "remote",
                       r.rssi_dbm, r.snr_db, r.quality, _valid(r.rssi_dbm, r.snr_db, r.quality),
                       r.latitude if pos else None, r.longitude if pos else None)
        (self.local if s.kind == "local" else self.remote).append(s)
        return s

    def add_remote(self, reporter: str, message_id: str, time: float, *, rssi_dbm=None, snr_db=None,
                   quality=None, latitude=None, longitude=None) -> Optional[LinkSample]:
        """A station reported how it received OUR message ``message_id``. Without a message id it is refused."""
        if not message_id:
            self.refused += 1
            return None
        s = LinkSample(reporter, message_id, time, "remote", rssi_dbm, snr_db, quality,
                       _valid(rssi_dbm, snr_db, quality), latitude, longitude, reporter=reporter)
        self.remote.append(s)
        return s

    def add_unattributed(self, *_a, **_k) -> None:
        """An RSSI reading with no message identity: refused by design (counted)."""
        self.refused += 1

    def series(self, kind: str = "local", station: Optional[str] = None) -> list[LinkSample]:
        src = self.local if kind == "local" else self.remote
        return [s for s in src if station is None or s.station == station]

    def map_points(self, kind: str = "local", station: Optional[str] = None) -> dict:
        """GeoJSON FeatureCollection of measured points only (valid measurement and a position carried by the
        measured report). ``coverage_inferred`` is always false."""
        feats = []
        for s in self.series(kind, station):
            if not s.valid or s.latitude is None:
                continue
            feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [s.longitude, s.latitude]},
                          "properties": {"station": s.station, "message_id": s.message_id, "time_utc": iso(s.time),
                                         "kind": s.kind, "provenance": "MEASURED" if s.kind == "local" else "REMOTE",
                                         "rssi_dbm": s.rssi_dbm, "snr_db": s.snr_db, "quality": s.quality,
                                         "reporter": s.reporter}})
        return {"type": "FeatureCollection", "schema": SCHEMA + "+linkq", "coverage_inferred": False,
                "units": {"rssi_dbm": "dBm", "snr_db": "dB"}, "features": feats}
