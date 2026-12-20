# SPDX-License-Identifier: MIT
"""The settings-write lock simulation (research/storage/settings/lock_sim.py): its arithmetic and its claims. SIMULATION."""
import importlib.util
import sys
import pathlib

spec = importlib.util.spec_from_file_location("lock_sim", pathlib.Path(__file__).resolve().parents[2] / "research/storage/settings/lock_sim.py")
ls = importlib.util.module_from_spec(spec)
sys.modules["lock_sim"] = ls
spec.loader.exec_module(ls)


def test_one_write_is_1302_ms_under_the_planning_maxima():
    assert ls.WRITE_MS == 1302


def test_blocking_write_stalls_a_reader_for_the_whole_remaining_hold():
    r = ls.simulate("blocking", horizon=8000)
    assert r.write_started == 2000 and r.write_done == 3302
    assert r.max_stall["radio"] >= 1280          # a read that arrives just after the write began waits ~the whole hold
    assert r.max_stall["audio"] == 0             # no storage call in the audio task's static call graph (model, not a measurement)


def test_phase_split_bounds_the_stall_to_one_phase():
    r = ls.simulate("phase_split", horizon=8000)
    assert max(r.max_stall.values()) <= ls.ERASE_MS + (ls.PAGES // ls.ERASES) * ls.PAGE_MS
    assert r.write_done > r.write_started + ls.WRITE_MS - 5          # the write itself is not faster


def test_idle_deferral_moves_the_write_past_a_call_and_never_into_it():
    r = ls.simulate("idle_deferred", call_busy=((1500, 6000),), horizon=9000)
    assert r.write_started == 6000 and r.deferred_ms == 4000
    assert not any(a <= r.write_started < b for a, b in ((1500, 6000),))


def test_a_call_that_starts_mid_write_still_waits_for_the_blocking_hold():
    """Deferral only chooses the start; once the lock is held, a reader arriving later waits (honest limit of the policy)."""
    r = ls.simulate("idle_deferred", horizon=8000)
    assert r.max_stall["radio"] >= 1280
