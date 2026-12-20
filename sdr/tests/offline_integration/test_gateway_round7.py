# SPDX-License-Identifier: MIT
"""[REAL Gateway code, PR #23 head edb2cf6 or newer, read only] Round 7: both G-6 protections together: the SDR receiver's airtime-bounded
span (``VoiceAssembler``) and the Gateway's own guards in ``VoiceService`` (125 s stream clamp, ``sanitize_rx``). Mandatory with
``M17LINK_REQUIRE_REAL=1``. SYNTHETIC; no hardware, no RF, no Telegram.

GW-1/GW-2 were pinned as strict ``xfail`` against edb2cf6; they XPASSed on 03efe8f (the Gateway fix), so the markers were removed.
These two tests now REQUIRE Gateway 03efe8f or newer."""
import json

import pytest

from .test_gateway_vgw_real import GW, ST, Gateway, RxFrame, SignalReport, cfg  # noqa: F401
from m17link_sdr import synth, voice  # noqa: E402

GW_BUG_N_FRAMES = ("Gateway edb2cf6 core/voice.py counts stream frames with the Codec 2 frame size (8 B) instead of the 16 B stream "
                   "frame of 3200 mode: sanitize_rx refuses every genuine receiver count and the 125 s clamp cuts at 62.5 s")


def stream(nfr, mode=3200, eos=True, drop=(), bad=(), start=0, dt=0.04):
    """A VoiceStream built by the real VoiceAssembler from receiver-style events with true airtime; ``drop`` = frame indices not
    heard, ``bad`` = {index: (fn, trusted)} heard with a malformed number."""
    out = []
    a = voice.VoiceAssembler(on_stream=out.append)
    a.event({"event": "lsf", "crc_ok": True, "sample": 0,
             "lsf": synth.lsf(ST, GW, 0, stream_type=2 if mode == 3200 else 3).hex()})
    per = 16 if mode == 3200 else 8
    for i in range(nfr):
        if i in drop:
            continue
        fn, tr = bad.get(i, ((start + i) & 0x7FFF, True)) if isinstance(bad, dict) else ((start + i) & 0x7FFF, True)
        a.event({"event": "stream", "fn": fn, "trusted": tr, "eos": eos and i == nfr - 1, "fec_corrected": 0,
                 "payload": (bytes([i & 255, 7]) * per)[:per].hex(), "sample": int((1 + dt * (i + 1)) * 48000)})
    a.flush()
    return out[0] if out else None


@pytest.fixture
def gw(tmp_path):
    g = Gateway(cfg(tmp_path, voice={"engine": "dv", "codec_mode": 3200}))
    n = [0]

    def inbound(s, mode=3200):
        n[0] += 1
        f = RxFrame("voice", ST, GW, voice_frames=s.codec_bytes()[0], voice_mode=mode, signal=SignalReport(), voice_rx=s.stats(),
                    rx_time=1.0, simulated=True, raw_id=f"r7:{n[0]}")
        r = g.voice.inbound(f)
        ev = json.loads(r["evidence"]) if isinstance(r["evidence"], str) else r["evidence"]
        return r, ev["engine"]["stats"], ev
    yield inbound
    g.db.close()


# ---- both Codec 2 modes (1600: 8 B per stream frame, 3200: 16 B per stream frame): the combined protections -------------------------------
@pytest.mark.parametrize("mode", [1600, 3200])
def test_long_legitimate_calls_pass_both_protections_unchanged(gw, mode):
    for secs in (5, 60, 120, 125):
        s = stream(int(secs / 0.04), mode)
        r, st, _ = gw(s, mode)
        assert r["duration_s"] == pytest.approx(secs, abs=0.1) and st["rx_valid"] and "span_clamped" not in st
        assert st["loss"]["measured"] == 0 and st["loss"]["tail_unknown"] is False


@pytest.mark.parametrize("mode", [1600, 3200])
def test_a_stream_beyond_125_s_is_clamped_by_the_gateway_and_marked_unknown_tail(gw, mode):
    s = stream(int(140 / 0.04), mode)
    r, st, _ = gw(s, mode)
    assert r["duration_s"] <= 125.1 and st["span_clamped"] > 0 and st["loss"]["tail_unknown"] is True


@pytest.mark.parametrize("mode", [1600, 3200])
def test_measured_and_inferred_loss_stay_distinct(gw, mode):
    s = stream(100, mode, drop={30, 31, 60}, eos=True)
    r, st, ev = gw(s, mode)
    assert st["loss"]["measured"] == 3 and st["loss"]["inferred"] == st["engine_lost"] and st["loss"]["basis"] == "receiver frame numbers"
    assert st["lost"] == st["loss"]["measured"] + st["loss"]["inferred"]
    assert ev["receiver"]["frames_missing"] == 3          # the receiver's own record is stored untouched


@pytest.mark.parametrize("mode", [1600, 3200])
def test_missing_eos_is_an_unknown_tail_not_a_zero_loss(gw, mode):
    s = stream(80, mode, eos=False)
    r, st, _ = gw(s, mode)
    assert st["loss"]["tail_unknown"] is True and st["rx"]["tail_unknown"] is True and st["loss"]["measured"] == 0


@pytest.mark.parametrize("mode", [1600, 3200])
def test_missing_first_frames_are_lead_loss_not_measured_loss(gw, mode):
    s = stream(80, mode, start=6)
    r, st, _ = gw(s, mode)
    assert st["loss"]["lead"] == 6 and st["loss"]["measured"] == 0


@pytest.mark.parametrize("bad", [{20: (0x1234, False)}, {20: (0x7FFF, True)}, {20: (9999, True), 21: (4000, False), 22: (123, True)}])
@pytest.mark.parametrize("mode", [1600, 3200])
def test_malformed_numbers_never_lengthen_the_gateway_record(gw, bad, mode):
    s = stream(100, mode, bad=bad)
    r, st, _ = gw(s, mode)
    assert r["duration_s"] <= 4.0 + 0.5 and st["rx_valid"]


@pytest.mark.parametrize("mode", [1600, 3200])
def test_interrupted_stream_and_receiver_restart_give_two_honest_records(gw, mode):
    a = stream(40, mode, eos=False)                           # interrupted: no EOS
    b = stream(40, mode, eos=True)                            # the receiver restarted: numbering starts again
    (r1, s1, _), (r2, s2, _) = gw(a, mode), gw(b, mode)
    assert s1["loss"]["tail_unknown"] is True and s2["loss"]["tail_unknown"] is False
    assert r1["duration_s"] == pytest.approx(1.6, abs=0.1) and r2["duration_s"] == pytest.approx(1.6, abs=0.1)


@pytest.mark.parametrize("mode", [1600, 3200])
def test_wraparound_through_the_gateway(gw, mode):
    s = stream(60, mode, start=0x7FF0)
    r, st, _ = gw(s, mode)
    assert st["loss"]["measured"] == 0 and r["duration_s"] == pytest.approx(2.4, abs=0.1)


# ---- 3200 mode (the production voice mode): GW-1/GW-2 (8 B vs 16 B frame count) were found at edb2cf6 and fixed at 03efe8f; these pass on 03efe8f or newer --------------------------------------
def test_3200_measured_loss_reaches_the_gateway_stats(gw):
    s = stream(100, 3200, drop={30, 31, 60})
    r, st, _ = gw(s)
    assert st["rx_valid"] and st["loss"]["measured"] == 3


def test_3200_legitimate_100_s_call_is_not_truncated(gw):
    s = stream(int(100 / 0.04), 3200)
    r, st, _ = gw(s)
    assert r["duration_s"] == pytest.approx(100.0, abs=0.1) and "span_clamped" not in st


def test_3200_gateway_record_is_never_longer_than_the_call_and_never_longer_than_125_s(gw):
    """The protections that DO work in 3200 mode together: the receiver bounds the span; the Gateway never exceeds 125 s."""
    for n, bad in ((75, {20: (0x1234, False)}), (75, {10: (9999, True), 11: (50, True)}), (4000, {})):
        s = stream(n, 3200, bad=bad)
        assert s.stats()["frames_span"] <= n + voice.AIR_SLACK
        r, st, _ = gw(s)
        assert r["duration_s"] <= min(n * 0.04 + 0.5, 125.1)
