# SPDX-License-Identifier: MIT
"""RC2.2 location and telemetry: EXPERIMENTAL, host only, read only (docs/rc2-2/TELEMETRY.md).

``model`` (normalized record, bounded store), ``geo`` (distance, bearing, age, track), ``linkq`` (link quality
history), ``export`` (CSV, GeoJSON, GPX, Station Map JSONL), ``alerts`` (mock sinks), ``locv2`` (offline Location v2
reference), ``sim`` (synthetic routes, reporting study), ``demo``. Nothing in this package transmits.
"""
from .model import SCHEMA, TelemetryRecord, TelemetryStore, from_inbound_position, from_location_event, make

__all__ = ["SCHEMA", "TelemetryRecord", "TelemetryStore", "from_inbound_position", "from_location_event", "make"]
