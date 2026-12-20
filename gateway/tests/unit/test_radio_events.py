# SPDX-License-Identifier: MIT
"""Radio events on a physical backend (fake Pluto, HOST): the gateway's own transmission heard by its own receiver is
never an input, and Telegram hears about a radio outage once, not once per reconnect attempt."""
from __future__ import annotations

import sys

import pytest

from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.base import RxFrame
from vgw_fakes import fake_adi_module


@pytest.fixture
def gw(make_cfg, monkeypatch):
    monkeypatch.setitem(sys.modules, "adi", fake_adi_module())
    g = Gateway(make_cfg(radio={"backend": "pluto", "extra_lock_dirs": []}))
    yield g
    g.db.close()


async def test_own_callsign_is_dropped(gw):
    assert gw.backend.physical
    await gw._dispatch(RxFrame("text", "gw1tst", "4X1ABC", text="echo of our own burst"))
    assert gw.own_rx == 1 and gw.backend.counters["rx_own"] == 1
    assert gw.db.all("SELECT id FROM messages") == []
    await gw._dispatch(RxFrame("text", "4X1ABC", "GW1TST", text="שלום"))
    assert gw.own_rx == 1 and len(gw.db.all("SELECT id FROM messages")) == 1


def test_one_alert_per_outage(gw):
    sent = []

    class Tg:
        def notify(self, text):
            sent.append(text)

    gw.telegram = Tg()
    for i in range(5):                                   # five reconnect attempts during one outage
        gw._radio_state("reconnecting", f"attempt {i}")
    gw._radio_state("connected", "")
    gw._radio_state("connected", "")
    assert len(sent) == 2 and sent[0].startswith("Radio reconnecting") and "connected again" in sent[1]
