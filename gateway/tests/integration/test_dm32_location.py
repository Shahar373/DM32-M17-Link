"""P4: the field handheld's location VD packet through the DM32 KISS connection (SIMULATION)."""
from __future__ import annotations

import asyncio, struct, time

import pytest

from test_dm32_reliable import FIELD, build
from vgw_fakes import wait_for


async def _loc(gw, be, lat, lon, alt=None):
    be.world.station(FIELD).send_location(lat, lon, alt)


@pytest.mark.asyncio
async def test_location_reaches_the_map_and_history(make_cfg, tmp_path):
    gw, be, field = await build(make_cfg, tmp_path)
    gw.set_location_switch("store_history", True, "test")
    try:
        await _loc(gw, be, 32.0853, 34.7818, 25)
        await wait_for(lambda: gw.location.current(FIELD) is not None, timeout=10, what="position stored")
        p = gw.location.current(FIELD)
        assert (round(p["lat"], 4), round(p["lon"], 4)) == (32.0853, 34.7818)
        assert p["alt_m"] == 25
        assert p["status"] == "valid"
        assert p["fix_known"] is False                       # VD v1 has no fix time: the age is time since reception
        assert p.get("accuracy_m") is None                    # never an invented precision
        assert len(gw.location.track(FIELD)) == 1
        assert be.role_counters["loc_in"] >= 1
    finally:
        await gw.stop()


def _d(peer, body, dup=False):
    return {"type": 2, "peer": peer, "id": 7, "body": body, "dup": dup, "text": "", "for_us": False, "broadcast": True,
            "ackreq": False, "crc": 0, "via": "packet"}


@pytest.mark.asyncio
async def test_bad_bodies_other_stations_and_repeats_are_counted_not_stored(make_cfg, tmp_path):
    gw, be, field = await build(make_cfg, tmp_path)
    try:
        good = struct.pack(">iihB", 320853000, 347818000, 0, 0).hex()
        for peer, body, dup in [(FIELD, good[:-2], False),                                    # truncated body
                                (FIELD, struct.pack(">iihB", 910000000, 0, 0, 0).hex(), False),  # latitude out of range
                                (FIELD, "zz", False),                                          # not hex
                                (FIELD, "", False),                                            # no body
                                ("4X9ZZZ", good, False),                                       # not the field handheld
                                (FIELD, good, True)]:                                          # a repeat of a packet
            be._on_vd_in(_d(peer, body, dup))
        await asyncio.sleep(0.5)
        assert gw.location.current(FIELD) is None
        c = be.role_counters
        assert (c["loc_bad"], c["loc_other"], c["loc_dup"]) == (4, 1, 1)
        assert not [x for x in gw.location.all_current() if x["position"]]
    finally:
        await gw.stop()


@pytest.mark.asyncio
async def test_status_ages_from_valid_to_stale_to_lost_and_an_unknown_fix_time_is_said(make_cfg, tmp_path):
    gw, be, field = await build(make_cfg, tmp_path)
    gw.set_location_switch("store_history", True, "test")
    try:
        await _loc(gw, be, 32.0, 34.0)
        await wait_for(lambda: gw.location.current(FIELD) is not None, timeout=10, what="position")
        cfg = gw.cfg.location
        row = gw.location.current(FIELD, raw=True)
        for age, want in [(1, "valid"), (cfg.stale_after_s + 5, "stale"), (cfg.lost_after_s + 5, "lost")]:
            gw.db.execute("UPDATE positions SET rx_time=?", (time.time() - age,))
            assert gw.location.current(FIELD)["status"] == want
        assert gw.location.status(None) == "missing"      # unavailable: no position was ever received
        assert row["fix_time"] is None
    finally:
        await gw.stop()


@pytest.mark.asyncio
async def test_a_dm32_position_reaches_the_telegram_mock_as_a_live_location(make_cfg, tmp_path):
    """SIMULATION + MockTransport: handheld -> DM32 KISS -> Gateway position -> Telegram mock (no real Telegram)."""
    from m17link_vgw.telegram.transport import MockTransport
    import test_dm32_reliable as R
    chat = 5001
    orig = R.cfg_rel

    def cfg(make_cfg_, sub, **kw):
        return orig(make_cfg_, sub, telegram={"enabled": True, "mode": "mock", "allowed_users": [1001],
                                              "routes": [{"chat_id": chat, "station": FIELD}]},
                    location={"sharing_enabled": True, "min_edit_interval_s": 10}, **kw)
    R.cfg_rel = cfg
    try:
        gw, be, field = await build(make_cfg, tmp_path)
    finally:
        R.cfg_rel = orig
    try:
        await _loc(gw, be, 32.0853, 34.7818)
        await wait_for(lambda: gw.location.current(FIELD) is not None, timeout=10, what="position")
        await gw.live.reconcile()
        sent = gw.telegram.api.to(chat, "sendLocation")
        assert len(sent) == 1
        assert round(sent[0]["lat"], 4) == 32.0853
    finally:
        await gw.stop()
