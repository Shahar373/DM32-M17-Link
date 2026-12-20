# SPDX-License-Identifier: MIT
"""G-6 (PR #44): one corrupted frame number must not inflate a call. Event-level adversarial tests of VoiceAssembler (SYNTHETIC,
HOST, deterministic): fades 20-500 ms, consecutive corrupted numbers, duplicated/reordered frames, wraparound, missing first/last
frames, missing EOS, receiver reset, very short/long calls. Invariants: span never exceeds the airtime actually elapsed (+slack),
memory is bounded by the frames received, generated concealment silence is bounded by the span, loss is reported honestly."""
import random

import pytest

pytest.importorskip("m17link.core")
from m17link_sdr import modem, synth, voice  # noqa: E402

FS = 0.040
SLACK = voice.AIR_SLACK + 2


def lsf_ev(t):
    return {"event": "lsf", "crc_ok": True, "sample": int(t * 48000), "lsf": synth.lsf("4X1ABC", "GW1TST", 0, stream_type=2).hex()}


def fr_ev(fn, t, trusted=True, eos=False):
    return {"event": "stream", "fn": fn, "trusted": trusted, "eos": eos, "payload": bytes([fn & 255]).hex() * 16,
            "sample": int(t * 48000), "fec_corrected": 0}


def run(frames, start_fn=0, t0=1.0, eos=True, close="flush"):
    """frames: list of (fn_as_heard, trusted[, slot]) in arrival order; slot = elapsed 40 ms periods (default: one per frame)."""
    out = []
    a = voice.VoiceAssembler(on_stream=out.append)
    a.event(lsf_ev(t0))
    t = t0
    for i, f in enumerate(frames):
        fn, tr = f[0], f[1]
        t = t0 + ((f[2] if len(f) > 2 else i) + 1) * FS
        a.event(fr_ev(fn, t, tr, eos and i == len(frames) - 1 and tr))
    if close == "flush":
        a.flush()
    return out, t - t0


def bounded(s, air):
    st = s.stats()
    assert st["frames_span"] <= air / FS + SLACK, st
    cb, _ = s.codec_bytes()
    assert len(cb) <= st["frames_span"] * 16
    assert len(s.frames) + len(s.untrusted) <= st["frames_span"] + 1
    return st


@pytest.mark.parametrize("fade_ms", [20, 40, 60, 120, 250, 500])
@pytest.mark.parametrize("bad", [0x1234, 0x7FFF, 0x4000, 9999, 3])
def test_fade_with_one_corrupted_number(fade_ms, bad):
    n, k = 60, 30
    lost = max(1, round(fade_ms / 40))
    fr = [(i, True, i) for i in range(n) if not (k <= i < k + lost)]
    fr.insert(k, (bad, False, k + lost))             # the doubtful frame after the fade carries garbage
    (s,), air = run(fr)
    st = bounded(s, (n + 1) * FS)
    assert st["frames_span"] <= n + 1 and st["frames_lost_min"] <= lost + 2


def test_consecutive_corrupted_numbers_cannot_chain():
    """Trusted AND untrusted garbage in a row: every jump needs elapsed airtime, so the span stays bounded by the real call."""
    rnd = random.Random(6)
    n = 80
    fr = [(i if i % 3 else rnd.randrange(0x8000), i % 6 != 0) for i in range(n)]
    for seed in range(20):
        rnd.seed(seed)
        fr = [(i if rnd.random() > .3 else rnd.randrange(0x8000), rnd.random() > .5) for i in range(n)]
        fr[0] = (0, True)
        out, air = run(fr)
        for s in out:
            bounded(s, air)


def test_duplicated_and_reordered_frames():
    fr = [(0, True), (1, True), (1, True), (3, True), (2, True), (4, True), (4, True), (6, True), (5, True), (7, True)]
    (s,), air = run(fr)
    st = bounded(s, air)
    assert st["duplicates"] >= 2 and st["frames_span"] == 8 and st["frames_missing"] == 0


@pytest.mark.parametrize("first", [0x7FF0, 0x7FFB, 0x7FFF])
def test_wraparound_is_valid(first):
    n = 30
    fr = [((first + i) & 0x7FFF, True) for i in range(n)]
    (s,), air = run(fr)
    st = bounded(s, air)
    assert st["frames_span"] == n and st["frames_missing"] == 0


def test_missing_first_frames_are_reported_not_invented():
    fr = [(i, True) for i in range(5, 40)]
    (s,), air = run(fr)
    st = bounded(s, air)
    assert st["frames_lead_missing"] == 5 and st["frames_lost_min"] == 5 and st["frames_span"] == 35


def test_missing_last_frames_and_eos_means_tail_unknown():
    fr = [(i, True) for i in range(30)]
    (s,), air = run(fr, eos=False)
    st = bounded(s, air)
    assert st["tail_unknown"] is True and st["eos_seen"] is False
    (s2,), _ = run(fr, eos=True)
    assert s2.stats()["tail_unknown"] is False


def test_receiver_reset_mid_stream_starts_a_clean_stream():
    out = []
    a = voice.VoiceAssembler(on_stream=out.append)
    a.event(lsf_ev(1.0))
    for i in range(20):
        a.event(fr_ev(i, 1.0 + (i + 1) * FS))
    a.flush()                                        # reset
    a.event(lsf_ev(5.0))
    for i in range(20):
        a.event(fr_ev(i, 5.0 + (i + 1) * FS))
    a.flush()
    assert [s.stats()["frames_span"] for s in out] == [20, 20]
    assert all(s.stats()["frames_lost_min"] == 0 for s in out)


@pytest.mark.parametrize("n", [3, 4, 25, 1500, 30000])     # 30000 frames = 20 min, past the 15-bit wrap at 32768 in a longer call
def test_short_and_long_calls_are_exact(n):
    fr = [(i & 0x7FFF, True) for i in range(n)]
    (s,), air = run(fr)
    st = bounded(s, air)
    assert st["frames_span"] == n and st["frames_missing"] == 0


def test_a_trusted_garbage_number_within_the_jump_limit_cannot_exceed_elapsed_airtime():
    """Before the airtime bound a *trusted* corrupted number up to 125 slots ahead (5 s) was accepted at once."""
    fr = [(i, True) for i in range(10)] + [(100, True)] + [(i, True) for i in range(11, 30)]
    (s,), air = run(fr)
    st = bounded(s, air)
    assert st["frames_span"] <= 30 + 1 and st["frames_implausible"] >= 1
    assert st["frames_missing"] <= 2


def test_real_outage_longer_than_the_slack_is_still_bridged():
    """Honest loss reporting: a genuine 2 s dropout (the time really elapsed) is counted as 50 missing frames, not hidden."""
    fr = list(range(10))
    out = []
    a = voice.VoiceAssembler(on_stream=out.append)
    a.event(lsf_ev(1.0))
    for i, fn in enumerate(fr):
        a.event(fr_ev(fn, 1.0 + (i + 1) * FS))
    t = 1.0 + 10 * FS + 2.0
    for j in range(10, 20):
        a.event(fr_ev(j + 50, t + (j - 9) * FS))
    a.flush()
    (s,) = out
    st = s.stats()
    assert st["frames_missing"] == 50 and st["frames_span"] == 70


# ---- IQ level: the same invariants through the real receiver (SYNTHETIC) ---------------------------------------------------
@pytest.mark.parametrize("dur", [0.02, 0.06, 0.12, 0.25, 0.5])
@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_iq_fade_never_inflates_the_call(dur, seed):
    from m17link_sdr import channel
    import numpy as np
    rate, off, nfr = 250_000.0, 50_000.0, 75
    codec = bytes((i * 7 + 3) & 255 for i in range(nfr * 16))
    z, n = voice.stream_iq(codec, 3200, src="4X1ABC", dst="GW1TST", rate=rate, offset_hz=off)
    pad = np.zeros(int(0.3 * rate), np.complex64)
    rnd = random.Random(seed)
    y = channel.apply(np.concatenate([pad, z, pad]), rate,
                      channel.Impairments(cnr_db=22.0, cfo_hz=rnd.uniform(-2500, 2500), dropouts=[(rnd.uniform(0.5, 2.3), dur)]),
                      seed=seed, signal_power=0.09)
    evs = []
    s = modem.ModemSession(rate, off, evs.append, label="SYNTHETIC")
    for c in channel.chunks(y, "variable", seed=seed):
        s.feed(c)
    s.close()
    for e in (x for x in evs if x["type"] == "voice"):
        st = e["stats"]
        assert st["frames_span"] <= n + 2, (dur, seed, st)
        v = modem.voice_loss_evidence(e)
        # honest loss: counted losses never exceed the frames that were actually not heard (head/tail losses included)
        assert v["lost"] <= n - st["frames_ok"] + 2, (dur, seed, st, v)
        assert st["frames_span"] + st["frames_lead_missing"] <= n + 2


def test_a_first_number_beyond_the_plausible_head_makes_no_lead_claim():
    """INFERRED vs MEASURED: the head loss is inferred from 'a call starts at 0'. A first heard number of 0x7FF0 (wrapped or garbage) must not
    report 32752 lost frames."""
    (s,), air = run([((0x7FF0 + i) & 0x7FFF, True) for i in range(30)])
    st = s.stats()
    assert st["lead_unknown"] is True and st["frames_lead_missing"] == 0 and st["frames_lost_min"] == st["frames_missing"] == 0
    (s2,), _ = run([(i, True) for i in range(5, 40)])
    assert s2.stats()["lead_unknown"] is False and s2.stats()["frames_lead_missing"] == 5


def test_a_trusted_garbage_number_just_before_zero_cannot_become_the_start_of_the_call():
    fr = [(i, True) for i in range(20)] + [(0x7FFF, True)] + [(i, True) for i in range(20, 40)]
    (s,), air = run(fr)
    st = bounded(s, air)
    assert s.first_fn == 0 and st["frames_lead_missing"] == 0 and st["frames_implausible"] >= 1
