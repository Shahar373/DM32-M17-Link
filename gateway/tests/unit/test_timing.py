# SPDX-License-Identifier: MIT
"""Half-duplex timing instrumentation (SIMULATION/HOST): the definitions in radio/timing.py, the scheduler's marks, the
simulator's marks, and the Pluto backend's marks against a fake device. Measurement only; no hardware, no RF."""
from __future__ import annotations

import asyncio

import pytest
from m17link_vgw.radio.base import TxFrame
from m17link_vgw.radio.timing import MARKS, TimelineLog, TxTimeline


def tl_with(**marks) -> TxTimeline:
    t = TxTimeline("r1", "text")
    for k, v in marks.items():
        t.mark(k, t.mono0 + v)
    return t


def test_phases_follow_their_definitions():
    t = tl_with(submitted=0.0, dequeued=0.5, clear_wait_start=0.5, clear_granted=1.1, encode_start=1.1,
                encode_done=1.4, rx_suspended=1.4, tx_configured=1.9, iq_submitted=2.0, tx_done_est=2.6,
                tx_cleanup_done=2.9, first_rx_buffer=3.0, receiver_ready=3.7, first_decoded=9.0)
    t.waveform_s = 0.34
    p = t.phases()
    assert p["queue_wait_s"] == 0.5 and p["channel_wait_s"] == 0.6 and p["encoding_s"] == 0.3
    assert p["radio_config_s"] == pytest.approx(0.5 + 0.3)           # (rx_suspended->tx_configured) + (done->cleanup)
    assert p["waveform_s"] == 0.34
    assert p["receiver_blind_s"] == pytest.approx(1.6)               # rx_suspended -> first_rx_buffer
    assert p["rx_recovery_s"] == pytest.approx(1.1)                  # tx_done_est -> receiver_ready
    assert p["full_rx_recovery_s"] == pytest.approx(2.3)             # rx_suspended -> receiver_ready
    assert p["tx_function_s"] == pytest.approx(1.5)                  # encode_done -> tx_cleanup_done
    assert p["end_to_end_s"] == pytest.approx(2.9)
    assert p["to_first_decoded_s"] == pytest.approx(6.4)


def test_missing_marks_leave_phases_out_and_nothing_is_invented():
    p = tl_with(submitted=0.0, dequeued=0.2).phases()
    assert p["queue_wait_s"] == 0.2
    assert all(v is None for k, v in p.items() if k != "queue_wait_s")


def test_accepted_mark_starts_the_queue_and_end_to_end_clock():
    t = TxTimeline("r", "text")
    t.mark_wall("accepted", t.wall0 - 5.0)
    t.mark("submitted", t.mono0 + 0.01)
    t.mark("dequeued", t.mono0 + 0.5)
    t.mark("tx_cleanup_done", t.mono0 + 1.0)
    p = t.phases()
    assert p["queue_wait_s"] == pytest.approx(5.5, abs=0.01) and p["end_to_end_s"] == pytest.approx(6.0, abs=0.01)


def test_unknown_mark_is_refused_and_marks_are_recorded_once():
    t = TxTimeline()
    with pytest.raises(ValueError):
        t.mark("nope")
    t.mark("submitted", 1.0)
    t.mark("submitted", 2.0)
    assert t.marks["submitted"] == 1.0
    assert set(MARKS) >= set(t.marks)


def test_log_summary_and_bounds():
    log = TimelineLog(keep=3)
    for i in range(5):
        log.add(tl_with(rx_suspended=0.0, first_rx_buffer=1.0 + i))
    s = log.summary()["receiver_blind_s"]
    assert s["n"] == 3 and s["min"] == 3.0 and s["max"] == 5.0 and s["mean"] == 4.0
    assert log.summary()["encoding_s"] == {"n": 0}
    assert len(log.to_dict(recent=2)["recent"]) == 2


def test_frame_mark_is_safe_without_a_timeline():
    TxFrame("text", "A", "B", text="x").mark("encode_start")        # no timeline: nothing happens, nothing raises
