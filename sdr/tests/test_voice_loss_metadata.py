# SPDX-License-Identifier: MIT
"""G-3: frame-loss metadata of a received voice stream (SYNTHETIC IQ, HOST). What the receiver can and cannot know, with truth
from the generator. Includes the regression for the corrupted-frame-number bug (``frames_missing`` in the thousands)."""
import numpy as np
import pytest

pytest.importorskip("m17link.core")
from m17link_sdr import channel, modem, voice  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0
NFR = 75


def call(nfr=NFR, mode=3200):
    codec = bytes((i * 7 + 3) & 255 for i in range(nfr * (16 if mode == 3200 else 8)))
    z, n = voice.stream_iq(codec, mode, src="4X1ABC", dst="GW1TST", rate=RATE, offset_hz=OFF)
    return z, n


def hear(z, drops=(), seed=1, cnr=30.0):
    pad = np.zeros(int(0.3 * RATE), np.complex64)
    y = channel.apply(np.concatenate([pad, z, pad]), RATE, channel.Impairments(cnr_db=cnr, dropouts=list(drops)),
                      seed=seed, signal_power=0.09)
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC")
    for c in channel.chunks(y, "variable", seed=seed):
        s.feed(c)
    s.close()
    return [e for e in evs if e["type"] == "voice"]


def test_clean_call_reports_zero_loss_and_a_known_end():
    (e,) = hear(call()[0])
    v = modem.voice_loss_evidence(e)
    assert v["lost"] == 0 and v["lost_exact"] and not v["tail_unknown"] and v["frames_ok"] == NFR


@pytest.mark.parametrize("start,dur,lo,hi", [(1.5, 0.04, 1, 2), (1.0, 0.12, 3, 4), (1.0, 0.40, 10, 11)])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_interior_loss_is_counted_within_one_frame_of_the_physical_gap(start, dur, lo, hi, seed):
    """A gap of ``dur`` seconds covers dur/0.04 frames, one more when it straddles a frame boundary."""
    z, n = call()
    (e,) = hear(z, [(start, dur)], seed=seed)
    st = e["stats"]
    assert lo - 1 <= st["frames_missing"] <= hi + 1, st
    assert st["frames_span"] <= n and st["frames_ok"] + st["frames_untrusted"] + st["frames_missing"] == st["frames_span"]
    assert st["frames_implausible"] == 0 or st["frames_span"] <= n


def test_no_corrupted_frame_number_can_inflate_the_loss_count():
    """Regression: with a 1-frame dropout one seed produced ``frames_missing`` = 6940 (an untrusted frame with a corrupted
    number stretched the span). The span can never exceed the frames sent."""
    z, n = call()
    for seed in range(1, 9):
        for drops in ([(1.5, 0.04)], [(0.9, 0.04), (1.8, 0.05)], [(T, 0.4) for T in (2.7,)]):
            for e in hear(z, drops, seed=seed):
                assert e["stats"]["frames_span"] <= n, (seed, drops, e["stats"])
                assert e["stats"]["frames_missing"] <= 20


def test_assembler_ignores_implausible_frame_numbers():
    asm = voice.VoiceAssembler()
    out = []
    asm.on_stream = out.append
    lsf = {"event": "lsf", "crc_ok": True, "sample": 0,
           "lsf": modem.__dict__.get("_unused", "")}
    from m17link_sdr import synth
    lsf["lsf"] = synth.lsf("4X1ABC", "GW1TST", 0, stream_type=2).hex()
    asm.event(lsf)
    pay = "00" * 16
    for fn in range(0, 10):
        asm.event({"event": "stream", "fn": fn, "payload": pay, "trusted": True, "sample": 100 * fn})
    asm.event({"event": "stream", "fn": 5000, "payload": pay, "trusted": False, "sample": 5000})   # corrupted number
    asm.event({"event": "stream", "fn": 9000, "payload": pay, "trusted": True, "sample": 6000})     # implausible jump
    asm.event({"event": "stream", "fn": 10, "payload": pay, "trusted": True, "sample": 7000, "eos": True})
    (s,) = out
    st = s.stats()
    assert st["frames_span"] == 11 and st["frames_missing"] == 0 and st["frames_implausible"] >= 1 and st["eos_seen"]


def test_head_loss_is_reported_as_lead_and_tail_loss_as_unknown():
    z, n = call()
    T = len(z) / RATE
    (head,) = hear(z, [(0.05, 0.50)])
    vh = modem.voice_loss_evidence(head)
    assert vh["lost_lead"] > 0 and vh["lost"] == vh["lost_lead"] + vh["lost_interior"] and vh["lost_exact"]
    (tail,) = hear(z, [(T - 0.7 + 0.3, 0.8)])           # +0.3 s: the generator's leading pad
    vt = modem.voice_loss_evidence(tail)
    assert vt["tail_unknown"] and not vt["lost_exact"]
    assert vt["frames_ok"] < n and vt["lost"] == 0, "tail frames cannot be counted: the lower bound stays 0 and says so"


def test_mapping_ignores_other_event_types_and_keeps_rxframe_kwargs_unchanged():
    (e,) = hear(call()[0])
    kw = modem.to_rx_frame_kwargs(e)
    assert set(kw) == {"kind", "src", "dst", "voice_frames", "voice_mode", "signal", "rx_time", "can", "simulated", "raw_id"}
    assert modem.voice_loss_evidence({"type": "packet"}) is None
