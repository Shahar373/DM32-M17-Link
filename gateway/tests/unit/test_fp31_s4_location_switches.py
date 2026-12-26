# SPDX-License-Identifier: MIT
"""HOST. gw.location_policy (contract C13): the four switches, where they are kept, and what a restart makes of them."""
from __future__ import annotations

import pytest

from m17link.location_policy import LocationPolicy
from m17link_vgw.core.gateway import Gateway


def make(make_cfg, **location):
    return Gateway(make_cfg("loc", location={"sharing_enabled": False} | location))


def stop(gw):
    gw.db.close()


def test_a_fresh_installation_shows_and_keeps_nothing_else(make_cfg):
    gw = make(make_cfg)
    assert gw.location_policy == LocationPolicy()
    since = gw.db.kv_get("location.policy_since")
    assert since > 0
    stop(gw)
    again = make(make_cfg)
    assert again.db.kv_get("location.policy_since") == since       # written once
    stop(again)


def test_a_switch_is_one_switch_and_survives_a_restart_except_sharing(make_cfg):
    gw = make(make_cfg)
    for name in ("store_history", "external_sharing", "export_coordinates"):
        gw.set_location_switch(name, True, "test")
    gw.set_location_switch("local_display", False, "test")
    assert gw.location_policy == LocationPolicy(False, True, True, True)
    stop(gw)
    again = make(make_cfg)
    assert again.location_policy == LocationPolicy(False, True, False, True)      # sharing: the file's word again
    stop(again)


def test_the_file_is_a_persons_word_too(make_cfg):
    gw = make(make_cfg, store_history=True, export_coordinates=True, sharing_enabled=True)
    assert gw.location_policy == LocationPolicy(True, True, True, True)
    stop(gw)


@pytest.mark.parametrize("damaged", ["on", [], 1, {"store_history": "true", "export_coordinates": 1}, "{not json"])
def test_a_damaged_value_is_off(make_cfg, damaged):
    gw = make(make_cfg)
    if damaged == "{not json":
        gw.db.execute("INSERT OR REPLACE INTO kv(key,value) VALUES('location.switches', ?)", (damaged,))
    else:
        gw.db.kv_set("location.switches", damaged)
    stop(gw)
    again = make(make_cfg, store_history=True, export_coordinates=True)
    p = again.location_policy
    assert not (p.store_history or p.external_sharing or p.export_coordinates)
    stop(again)


@pytest.mark.parametrize("name,value", [("store_history", 1), ("share", True), ("export_coordinates", "true")])
def test_only_a_switch_and_only_true_or_false(make_cfg, name, value):
    gw = make(make_cfg)
    with pytest.raises(ValueError):
        gw.set_location_switch(name, value, "test")
    assert gw.location_policy == LocationPolicy()
    stop(gw)
