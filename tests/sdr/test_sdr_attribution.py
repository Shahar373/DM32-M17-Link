# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 12.3 regression (docs/phase12/SDR_DECODER_AUDIT.md): a packet is attributed only to the LSF of its own
transmission. Before the fix the decoder kept the last valid LSF for ever, so a packet whose own LSF was lost could
be reported as sent by the previous station. All IQ here is SYNTHETIC; nothing is transmitted."""
from __future__ import annotations

import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "sdr"), str(ROOT / "host" / "sdk" / "python")]
from m17link_sdr import decoder, synth  # noqa: E402
from m17link import core  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0


def run(z):
    out = []
    d = decoder.Decoder(RATE, OFF, label="SYNTHETIC", on_message=out.append)
    d.feed(z)
    d.flush()
    return out, d


def test_packet_event_carries_its_session_lsf():
    bb = core.synth_packet_baseband(synth.lsf("4X1AB"), synth.sms_payload("hello"))
    ev = []
    d = decoder.Decoder(RATE, OFF, label="SYNTHETIC", on_event=ev.append)
    d.feed(synth.to_iq(np.frombuffer(bb, np.float32), RATE, OFF) * np.float32(0.3))
    d.flush()
    pk = [e for e in ev if e["event"] == "packet"]
    assert len(pk) == 1 and pk[0]["lsf_crc_ok"] and pk[0]["lsf"] == synth.lsf("4X1AB").hex()


def test_lost_lsf_is_not_replaced_by_the_previous_station():
    rng = np.random.default_rng(7)
    a = core.synth_packet_baseband(synth.lsf("4X1AB"), synth.sms_payload("first"))
    b = np.array(np.frombuffer(core.synth_packet_baseband(synth.lsf("4Z5XYZ"), synth.sms_payload("second")),
                               np.float32))
    # destroy the second transmission's LSF frame (40 ms after the 40 ms preamble): its packet frames stay intact
    b[1920:3840] = rng.normal(0, 800, 1920).astype(np.float32)
    gap = np.zeros(int(0.4 * 48000), np.float32)
    bb = np.concatenate([gap, np.frombuffer(a, np.float32), gap, b, gap])
    z = synth.to_iq(bb, RATE, OFF) * np.float32(0.3)
    z = z + (rng.normal(0, 0.003, len(z)) + 1j * rng.normal(0, 0.003, len(z))).astype(np.complex64)
    out, d = run(z)
    assert [(m.src, m.text) for m in out if m.text == "first"] == [("4X1AB", "first")]
    assert not any(m.text == "second" and m.src == "4X1AB" for m in out), "attributed to the previous station"
    s = d.stages.summary()
    assert s["validated"]["messages"] == len(out)


def test_event_level_rules():
    d = decoder.Decoder(RATE, OFF, label="SYNTHETIC")
    got = []
    d.on_message = got.append
    lsf_a = synth.lsf("4X1AB").hex()
    body = synth.sms_payload("x").hex()
    # an older core without the packet's own LSF: the LSF ends with the transmission (eot)
    d._event({"event": "lsf", "crc_ok": True, "lsf": lsf_a, "sample": 0}, None)
    d._event({"event": "eot", "sample": 10}, None)
    d._event({"event": "packet", "crc_ok": True, "data": body, "sample": 100000}, None)
    assert got == [] and d.stages.c["packet_no_session_lsf"] == 1 and d.stages.c["lsf_expired"] == 1
    # the current core: the packet's own LSF wins over any earlier one
    d._event({"event": "lsf", "crc_ok": True, "lsf": lsf_a, "sample": 200000}, None)
    d._event({"event": "packet", "crc_ok": True, "data": body, "sample": 300000, "lsf_crc_ok": False,
              "lsf": None}, None)
    assert got == [] and d.stages.c["packet_no_session_lsf"] == 2
    lsf_b = synth.lsf("4Z5XYZ").hex()
    d._event({"event": "packet", "crc_ok": True, "data": synth.sms_payload("y").hex(), "sample": 400000,
              "lsf_crc_ok": True, "lsf": lsf_b}, None)
    assert [m.src for m in got] == ["4Z5XYZ"] and d.stages.c["packet_validated"] == 1


def test_summary_separates_candidates_from_validated():
    z = synth.scene([{"kind": "sms", "text": "QSL"}], RATE, OFF)
    out, d = run(z)
    s = d.stages.summary()
    assert s["candidates"]["packets"] >= 1 and s["validated"]["messages"] == 1
    assert "noise" in s["note"]
    rng = np.random.default_rng(3)
    n = (rng.normal(0, 0.05, int(RATE * 3)) + 1j * rng.normal(0, 0.05, int(RATE * 3))).astype(np.complex64)
    out, d = run(n)
    assert out == [] and d.stages.summary()["validated"]["messages"] == 0
