# SPDX-License-Identifier: MIT
"""HOST. gw.location_policy (contract C13): the four switches, where they are kept, and what a restart makes of them."""
from __future__ import annotations

import os

import pytest
from m17link import location_policy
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


@pytest.mark.parametrize("damaged", ['"on"', "[]", "1", '{"store_history": "true", "export_coordinates": 1}', "{not json"])
def test_a_damaged_value_is_off(make_cfg, damaged):
    gw = make(make_cfg)
    path = os.path.join(gw.cfg.gateway.data_dir, location_policy.FILE)
    stop(gw)
    with open(path, "w", encoding="utf-8") as f:
        f.write(damaged)
    again = make(make_cfg, store_history=True, export_coordinates=True, sharing_enabled=True)
    p = again.location_policy
    assert not (p.store_history or p.export_coordinates)
    assert p.external_sharing is damaged.startswith('{"')       # not readable at all: sharing is off too
    stop(again)


def test_a_copied_database_brings_no_consent(make_cfg):
    gw = make(make_cfg)
    gw.set_location_switch("store_history", True, "test")
    os.remove(os.path.join(gw.cfg.gateway.data_dir, location_policy.FILE))     # the database alone
    stop(gw)
    again = make(make_cfg)
    assert again.location_policy == LocationPolicy()
    stop(again)


def test_a_switch_that_cannot_be_kept_did_not_change(make_cfg, monkeypatch):
    gw = make(make_cfg)

    def full(*a):
        raise OSError(28, "no space left on device")
    monkeypatch.setattr(location_policy, "save", full)
    with pytest.raises(OSError):
        gw.set_location_switch("store_history", True, "test")
    assert gw.location_policy == LocationPolicy()
    stop(gw)


@pytest.mark.parametrize("name,value", [("store_history", 1), ("share", True), ("export_coordinates", "true")])
def test_only_a_switch_and_only_true_or_false(make_cfg, name, value):
    gw = make(make_cfg)
    with pytest.raises(ValueError):
        gw.set_location_switch(name, value, "test")
    assert gw.location_policy == LocationPolicy()
    stop(gw)
