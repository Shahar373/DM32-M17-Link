"""RX_META read-only capture (SYNTHETIC event; no radio)."""
import pytest

pytest.importorskip("m17link")
from m17link import kiss as K  # noqa: E402
from m17link_gateway.hostmsg import HostMessenger  # noqa: E402


def test_rx_meta_is_remembered_as_the_last_measured_reception_and_unknowns_stay_none():
    m = HostMessenger("N0CALL", history=None)
    assert m.rx_meta is None and m.rx_meta_count == 0
    m._on_event(K.RxMeta(seq=1, kind=1, ref=7, rssi_dbm=None, quality=None, can=3, crc_ok=True, location_vd=False))
    assert m.rx_meta_count == 1 and m.rx_meta["rssi_dbm"] is None and m.rx_meta["quality"] is None and m.rx_meta["can"] == 3
    m._on_event(K.RxMeta(seq=2, kind=1, ref=8, rssi_dbm=-97, quality=80, can=3, crc_ok=False, location_vd=True))
    assert m.rx_meta["rssi_dbm"] == -97 and m.rx_meta["crc_ok"] is False and m.rx_meta_count == 2
