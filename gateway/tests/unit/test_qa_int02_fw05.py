# SPDX-License-Identifier: MIT
"""Findings INT-02 and FW-05 of the release readiness review (review/fp3-release-readiness @ 7459fe2). HOST / SIMULATION."""
from __future__ import annotations

import pytest

from m17link import kiss as K
from m17link.bearer import make_lsf
from m17link.client import RxLsf, RxStream
from m17link_vgw.radio.dm32.voice_rx import Dm32VoiceRx

LSF = make_lsf("@ALL", "4X1ABC", stream=True, data_type=2)


class Radio:
    """What the firmware writes for a received call: the LSF, and the LSF again after every six frames (KISS_INTERFACE.md, port 2)."""

    def __init__(self):
        self.out, self.t = [], 100.0
        self.rx = Dm32VoiceRx(self.out.append, clock=lambda: self.t)
        if not self.rx.available:
            pytest.skip(self.rx.unavailable)

    def lsf(self, lsf=LSF):
        self.rx.feed(RxLsf(lsf))

    def frames(self, first, n, eos=False, lsf=LSF, repeat=True):
        for i in range(n):
            fn = (first + i) & 0x7FFF
            self.t += .04
            self.rx.feed(RxStream(K.StreamFrame(bytes(5), fn % 6, fn, eos and i == n - 1, bytes([fn & 255] * 16))))
            if repeat and (fn + 1) % 6 == 0 and not (eos and i == n - 1):
                self.lsf(lsf)


def test_one_call_with_a_repeated_lsf_is_one_recording():
    r = Radio()
    r.lsf()
    r.frames(0, 75, eos=True)
    assert len(r.out) == 1 and len(r.out[0].voice_frames) == 75 * 16           # was: 12 recordings of 0.24 s
    assert r.rx.counters["streams"] == 1 and r.out[0].voice_rx["eos_seen"] and r.rx.counters["ended_new_lsf"] == 0


def test_a_changed_meta_field_is_still_the_same_call():
    r = Radio()
    r.lsf()
    r.frames(0, 6, repeat=False)
    body = LSF[:14] + bytes(range(14))
    r.lsf(body + K.crc16(body).to_bytes(2, "big"))
    r.frames(6, 6, eos=True, repeat=False)
    assert len(r.out) == 1 and len(r.out[0].voice_frames) == 12 * 16


def test_a_second_call_of_the_same_station_after_a_lost_end_is_a_second_recording():
    r = Radio()
    r.lsf()
    r.frames(0, 40)
    r.lsf()                                         # its end was not heard; it keys again at once
    r.frames(0, 30, eos=True)
    assert [len(f.voice_frames) // 16 for f in r.out] == [40, 30]


def test_another_station_ends_the_first_call():
    r = Radio()
    r.lsf()
    r.frames(0, 12)
    other = make_lsf("@ALL", "4X1XYZ", stream=True, data_type=2)
    r.lsf(other)
    r.frames(0, 12, eos=True, lsf=other)
    assert [f.src for f in r.out] == ["4X1ABC", "4X1XYZ"]


def test_the_rest_of_an_overlong_call_does_not_become_new_recordings():
    r = Radio()
    r.rx.max_frames = 24
    r.lsf()
    r.frames(0, 100, eos=True)
    assert len(r.out) == 1 and len(r.out[0].voice_frames) == 24 * 16
    r.lsf()
    r.frames(0, 12, eos=True)
    assert len(r.out) == 2


# ---- FW-05: "a position, not from GNSS" is not a valid fix --------------------------------------------------------------------------
@pytest.mark.parametrize("name,valid", [("FIX_GNSS", True), ("FIX_3D", True), ("FIX_OTHER", False)])
async def test_a_d1_position_that_is_not_from_gnss_is_not_stored_as_a_valid_fix(make_cfg, name, valid):
    from m17link.telemetry import locv2d, rc23rx
    from m17link_vgw.core.gateway import Gateway
    from m17link_vgw.radio.base import RxFrame
    gw = Gateway(make_cfg("fw05", telemetry={"alerts_enabled": True}))
    await gw.start()
    try:
        seen, alerts = [], []
        gw.location.ingest, gw.rc23.alerts.observe = lambda f, extra=None: seen.append(f.location), alerts.append
        rep = locv2d.D1(getattr(locv2d, name), 32.0, 34.8, 5, False, 10, 0.0, 0, 10.0, False)
        p = rc23rx.Rc23Packet.__new__(rc23rx.Rc23Packet)
        for k, v in {"kind": rc23rx.D1, "report": rep, "vd_id": 7}.items():
            object.__setattr__(p, k, v)
        f = RxFrame("location", "4X1ABC", "@ALL", rx_time=1000.0)
        gw.rc23._position(f, "4X1ABC", p, 1, {"fix_time_latest": 995.0})
        gw.rc23._observe("4X1ABC", p, {"rx_time": 1000.0})
        assert seen[0]["fix_valid"] is valid and alerts[0].fix_valid is valid
    finally:
        await gw.stop()
