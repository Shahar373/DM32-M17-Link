# SPDX-License-Identifier: MIT
"""Half-duplex timing through the real API on the simulator (SIMULATION): the scheduler and the simulator record a
timeline per transmission, and it is visible in /radio. Measurement only."""
from __future__ import annotations

from vgw_fakes import wait_until


def test_a_transmission_leaves_a_timeline(client):
    m = client.post("/api/v1/messages", json={"station": "4X1ABC", "text": "timing"})
    assert m.status_code in (200, 201), m.text
    t = client.gw.scheduler.timing
    wait_until(lambda: t.items and "receiver_ready" in t.items[-1].marks, what="timeline complete")
    d = t.items[-1].to_dict()
    assert d["simulated"] is True and d["ok"] is True
    for k in ("accepted", "submitted", "dequeued", "clear_wait_start", "clear_granted", "encode_done", "rx_suspended",
              "tx_done_est", "tx_cleanup_done", "returned", "receiver_ready"):
        assert k in d["marks_s"], d["marks_s"]
    ph = d["phases"]
    assert ph["queue_wait_s"] is not None and ph["end_to_end_s"] is not None and ph["full_rx_recovery_s"] is not None
    tm = client.get("/api/v1/radio").json()["scheduler"]["timing"]
    assert tm["count"] >= 1 and tm["summary"]["end_to_end_s"]["n"] >= 1
