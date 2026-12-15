# SPDX-License-Identifier: MIT
"""Phase 16: the SDK's location module (SDR, gateway) and the Station Map's own copy give identical events.

The Station Map installs on its own, so it keeps its copy (station_map/m17link_station_map/adapters/m17.py). This
test is what stops the two from drifting. Synthetic coordinates only."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "station_map")]

import pytest  # noqa: E402

from m17link import location as sdk  # noqa: E402
from m17link_station_map.adapters import m17 as smap  # noqa: E402

BODIES = [
    sdk.encode_vd_location_v2(31.25, -0.5, fix_time=1796112000, source="gps"),
    sdk.encode_vd_location_v2(-0.25, 34.1, fix_time=None, source="fixed"),
    sdk.encode_vd_location_v2(10.0, 20.0, fix_time=1796112000, source="host", alt_m=120, fix_dimension=3),
    sdk.encode_vd_location_v2(10.0, 20.0, fix_time=1796112000, source="dmr")[:11],     # a v1 body
]


@pytest.mark.parametrize("body", BODIES)
def test_vd_location_parity(body):
    a = sdk.decode_vd_location(body, accept_v2=True)
    b = smap.decode_vd_location(body)
    for k in ("latitude", "longitude", "altitude_m", "fix_time", "position_source", "version"):
        assert a[k] == b[k], k
    kw = dict(callsign="SIM-A01", source="sdr-sim", received_time=1796112031.5, receiver_id="rx", channel="CH1",
              frequency_hz=433475000, message_id=7)
    assert sdk.vd_location_event(a, **kw) == smap.vd_location_event(body, **kw)


def test_meta_gnss_parity():
    g = sdk.decode_meta_gnss(sdk.encode_meta_gnss(31.5, 34.8, validity=0xF, alt_m=50, speed_kmh=12.5, bearing=270,
                                                  radius_log2=3))
    kw = dict(callsign="SIM-B02", source="sdr-sim", received_time=1796112031.5, receiver_id="rx")
    assert sdk.meta_gnss_event(g, **kw) == smap.meta_gnss_event(g, **kw)


@pytest.mark.parametrize("q", [5, 6, 0x18, 0x20, 0x80])
def test_invalid_source_byte_rejected_by_both(q):
    body = sdk.encode_vd_location_v2(1.0, 2.0, fix_time=1, source="gps")[:15] + bytes([q])
    with pytest.raises(sdk.LocationError):
        sdk.decode_vd_location(body, accept_v2=True)
    with pytest.raises(smap.FormatError):
        smap.decode_vd_location(body)
