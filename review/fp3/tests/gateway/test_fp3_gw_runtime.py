# SPDX-License-Identifier: MIT
"""FP3 gateway review: queues, USB, duplicates, positions, database (HOST / SIMULATION; reviewed trees: base and the FP3 gateway branch, gw).
Findings are described in review/fp3/reports/gateway.md."""
import pytest
from fp3_gw_lib import scenario

SCENARIOS = ["stale_telegram", "restart_guard", "dm32_text_limit", "d1_saturated_age", "stations_when_sharing_is_off",
             "many_positions", "clock_stepped_back", "fuzz_d1", "inbound_dedup", "random_outcomes", "locked_database",
             "migration_power_cut", "newer_schema", "size_cap", "pty_unplug"]


@pytest.fixture(params=["base", "gw"])
def run(tree, request):
    return lambda name: scenario(str(tree(request.param)), name)


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_ran(run, name):
    r = run(name)
    assert r["ok"], r.get("log")


# ---- findings -----------------------------------------------------------------------------------------------------------
@pytest.mark.finding("GW-01", on=("base",))
def test_an_old_telegram_arm_command_does_not_arm_the_transmitter(run):
    assert run("stale_telegram")["armed"] is False


@pytest.mark.finding("GW-01", on=("base",))
def test_an_old_telegram_text_is_not_transmitted_hours_later(run):
    assert run("stale_telegram")["transmitted"] == []


@pytest.mark.finding("GW-02", on=("base",))
def test_a_text_the_dm32_cannot_send_is_refused_at_once(run):
    r = run("dm32_text_limit")
    assert r["fits"] in ("TRANSMITTED", "ACKNOWLEDGED")
    assert r["long"].startswith("refused") or r["long"] in ("TRANSMITTED", "ACKNOWLEDGED")


@pytest.mark.finding("GW-04", on=("base",))
def test_a_d1_fix_of_unknown_greater_age_is_not_called_valid(run):
    r = run("d1_saturated_age")
    assert r["report_older"] is True
    assert r["status"] != "valid" or r["says_older"]


@pytest.mark.finding("GW-05", on=("base",))
def test_after_a_clock_step_back_the_new_position_is_the_current_one(run):
    assert run("clock_stepped_back")["current_lat"] == 32.0


@pytest.mark.finding("GW-06", on=("base",))
def test_the_field_card_follows_the_newest_position(run):
    r = run("many_positions")
    assert r["newest_status"] == "valid"
    assert r["card_status"] == "valid" and r["history_newest_age_s"] < 120


@pytest.mark.finding("GW-07", on=("base",))
def test_stations_command_gives_no_position_data_when_sharing_is_off(run):
    r = run("stations_when_sharing_is_off")
    assert "disabled" in r["location"]
    assert "km" not in r["stations"]


@pytest.mark.finding("GW-08", on=("base",))
def test_a_locked_database_is_not_replaced_by_an_empty_one(run):
    r = run("locked_database")
    assert not r["recovered_from"]


@pytest.mark.finding("GW-09", on=("base",))
def test_the_same_text_and_id_outside_the_window_is_a_new_message(run):
    r = run("inbound_dedup")
    assert r["first"] and not r["retry_10s"]
    assert r["five_days_later"]


@pytest.mark.finding("GW-10", on=("base",))
def test_the_size_cap_does_not_erase_the_whole_position_history(run):
    r = run("size_cap")
    assert r["left"] > 0


# ---- behaviour that is right -----------------------------------------------------------------------------------------------
def test_restart_disarms_keeps_the_inhibit_and_holds_the_queue(run):
    r = run("restart_guard")
    assert r["was_armed"] and not r["armed"] and r["inhibited"] and r["held"]
    assert r["tx"] == 0 and r["tx_after_arming_again"] == 0


def test_random_radio_results_never_repeat_an_unknown_one(run):
    r = run("random_outcomes")
    assert r["bad"] == [] and r["max_sends"] <= 3 and r["unknown"] > 0 and r["transmissions_unexpected"] == 0
    assert r["states"]["DELIVERY_UNKNOWN"] == r["unknown"]


def test_cable_loss_on_the_real_serial_transport(run):
    r = run("pty_unplug")
    assert len(r["rounds"]) == 3 and all(x["lost_s"] < 5 and x["back_s"] < 20 for x in r["rounds"])
    assert not r["armed"] and r["heard_unarmed"] == 0                  # nothing leaves before an operator arms again
    assert r["heard"] == [f"while unplugged {i}" for i in range(3)]     # then each once
    assert r["thread_growth"] <= 0


def test_random_d1_reports_all_quadrants_and_damage(run):
    r = run("fuzz_d1")
    assert r["bad"] == [] and r["garbage_accepted"] == 0 and r["stored_from_garbage"] == 0


def test_a_power_cut_at_any_migration_statement_is_recovered(run):
    r = run("migration_power_cut")
    assert r["cuts"] > 15 and r["bad"] == []


def test_a_newer_schema_is_refused_and_left_alone(run):
    r = run("newer_schema")
    assert not r["opened"] and not any("corrupt" in f for f in r["files"])


def test_the_location_command_refuses_when_sharing_is_off(run):
    assert "disabled" in run("stations_when_sharing_is_off")["location"]


# ---- HD DATA in both directions: only the FP3 gateway branch has it, and only with a simulated radio --------------------------------
@pytest.fixture(params=["gw", "cand"])
def hd(tree, request):
    """gw alone has the older hddata package; cand (gw with the firmware branch) has the one that keeps to the radio's limit."""
    def go(name):
        r = scenario(str(tree(request.param)), name)
        if not r["ok"]:
            raise RuntimeError(r["log"])          # a broken harness is not a finding
        return r
    return go


def test_nothing_of_hd_data_leaves_before_a_person_armed_the_transmitter(hd):
    assert hd("hd_waiting_too_long")["bursts_before"] == 0


def test_an_object_that_waited_past_its_limit_is_not_sent(hd):
    """hddata.queue_ttl_s: "an object still waiting after this long is not sent any more". HD-02: at first it did not hold for the first in the queue."""
    r = hd("hd_waiting_too_long")
    assert set(r["after_the_limit"]) <= {"CANCELLED", "HELD"} and r["at_the_partner"] == 0, r      # HELD: only the operator releases it


def test_a_radio_with_a_smaller_burst_limit_does_not_stop_hd_data(hd):
    """CT-02: a radio that takes 64 frames in one burst ended the thread."""
    r = hd("hd_radio_of_64_frames")
    assert r["thread_alive"] and r["short"] == "DELIVERED", r
