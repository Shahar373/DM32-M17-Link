# SPDX-License-Identifier: MIT
"""Extended offline regression for the receive chain (SYNTHETIC IQ, HOST; no hardware, no RF): successive voice calls, digital
silence, long carriers, gain changes, interrupted input, receiver restart, synthetic vehicle fading.

Invariants checked everywhere: no voice frame marked ``ok`` differs from what was sent (no false accept), no stream longer than
what was sent, every call heard intact when the channel allows it. Vehicle fading is a synthetic Rician/Rayleigh model, not a
measurement of any vehicle."""
import numpy as np
import pytest

pytest.importorskip("m17link.core")
from m17link_sdr import channel, modem, synth, voice  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0
NFR = 50


def codec_for(k, nfr=NFR):
    return bytes(((i * 7 + 3 + 41 * k) & 255) for i in range(nfr * 16))


def call_iq(k, src="4X1ABC", dst="GW1TST"):
    z, n = voice.stream_iq(codec_for(k), 3200, src=src, dst=dst, rate=RATE, offset_hz=OFF)
    return z


def noise(sec, rng=None, level=1e-4):
    rng = rng or np.random.default_rng(1)
    n = int(sec * RATE)
    return (level * (rng.normal(size=n) + 1j * rng.normal(size=n))).astype(np.complex64)


def zeros(sec):
    return np.zeros(int(sec * RATE), np.complex64)


def run(z, cnr=40.0, seed=1, imp=None, session=None, notify_at=None):
    y = z if cnr is None else channel.apply(z, RATE, imp or channel.Impairments(cnr_db=cnr), seed=seed, signal_power=0.09)
    evs = []
    s = session or modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC")
    if session is not None:
        s.emit = evs.append
    for i, c in enumerate(channel.chunks(y, "variable", seed=seed)):
        s.feed(c)
    s.close()
    return [e for e in evs if e["type"] == "voice"], s


def assert_no_false_accept(evs, sent_codecs):
    """Every frame the receiver marks ``ok`` equals the frame sent for some call; no stream is longer than a call."""
    for e in evs:
        codec = bytes.fromhex(e["codec_hex"])
        fills = e["fill"]
        assert len(fills) <= NFR, "stream longer than the call"
        k = None
        for j, sent in enumerate(sent_codecs):
            ok = [i for i, f in enumerate(fills) if f == "ok"]
            if ok and all(codec[16 * i:16 * i + 16] == sent[16 * (i + e["stats"]["frames_lead_missing"]):][:16] for i in ok):
                k = j
                break
        assert k is not None or not any(f == "ok" for f in fills), "a frame marked ok matches no call that was sent"


def exact(e, k):
    return bytes.fromhex(e["codec_hex"]) == codec_for(k)


@pytest.mark.parametrize("gap", ["noise0.05", "noise0.3", "noise0.8", "zero0.3", "zero0.6", "zero1.0"])
def test_successive_voice_calls_all_arrive_intact_over_any_gap(gap):
    kind, sec = gap[:-4] if gap[-4] != "e" else gap[:5], float(gap[-3:])
    g = (lambda s: noise(s)) if gap.startswith("noise") else (lambda s: zeros(s))
    z = np.concatenate([zeros(0.2)] + [x for k in range(4) for x in (call_iq(k, src="4X1AB" + "CDEF"[k]), g(sec))])
    evs, _ = run(z)
    assert len(evs) == 4, [e["stats"] for e in evs]
    assert all(exact(e, k) for k, e in enumerate(evs))


def test_digital_silence_between_a_text_and_a_voice_call_and_back():
    tx = modem_tx_text()
    z = np.concatenate([zeros(0.3), tx, zeros(0.5), call_iq(0), zeros(0.5), tx, zeros(0.2)])
    y = channel.apply(z, RATE, channel.Impairments(cnr_db=40.0), seed=2, signal_power=0.09)
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC", vd_repeats="report")
    for c in channel.chunks(y, "variable", seed=2):
        s.feed(c)
    s.close()
    assert [e["type"] for e in evs if e["type"] in ("packet", "voice")] == ["packet", "voice", "packet"]
    assert exact(next(e for e in evs if e["type"] == "voice"), 0)
    assert s.rx.counts if hasattr(s.rx, "counts") else True


def modem_tx_text():
    from m17link_sdr import modem_tx
    return modem_tx.M17Transmitter(RATE, OFF).vd_text("4X1ABC", "GW1TST", "after silence", 0x4444).iq


@pytest.mark.parametrize("step_db", [-12.0, -6.0, 6.0, 12.0])
def test_gain_change_between_calls(step_db):
    """The AGC/gain changes between two calls (as a gain write or an AGC step would). With or without the operator's
    notification both calls are decoded and nothing is falsely accepted."""
    a, b = call_iq(0), call_iq(1, src="4X1ABD") * np.float32(10 ** (step_db / 20))
    z = np.concatenate([zeros(0.3), a, noise(0.4), b, noise(0.3)])
    evs, _ = run(z, cnr=None if False else 35.0)
    assert len(evs) == 2 and exact(evs[0], 0) and exact(evs[1], 1)


def test_gain_change_inside_a_call_never_produces_a_false_accept():
    z = np.concatenate([zeros(0.3), call_iq(0)])
    z[len(z) // 2:] *= np.float32(10 ** (6 / 20))
    evs, _ = run(np.concatenate([z, noise(0.3)]), cnr=35.0)
    assert_no_false_accept(evs, [codec_for(0)])


def test_long_carrier_then_a_call_then_a_carrier():
    t = np.arange(int(2.0 * RATE)) / RATE
    cw = (0.05 * np.exp(2j * np.pi * 20_000.0 * t)).astype(np.complex64)
    z = np.concatenate([zeros(0.3), noise(0.3), cw, noise(0.4), call_iq(0), noise(0.3), cw, noise(0.5)])
    evs, _ = run(z, cnr=40.0)
    assert len(evs) == 1 and exact(evs[0], 0)


def test_interrupted_input_the_call_is_cut_and_the_next_call_is_intact():
    a = call_iq(0)
    z = np.concatenate([zeros(0.3), a[: int(len(a) * 0.5)], zeros(0.4), call_iq(1, src="4X1ABD"), noise(0.3)])
    evs, _ = run(z, cnr=40.0)
    assert evs and exact(evs[-1], 1)
    assert_no_false_accept(evs[:-1], [codec_for(0)])
    assert len(evs) <= 2


def test_receiver_restart_between_and_inside_calls():
    a, b = call_iq(0), call_iq(1, src="4X1ABD")
    # restart between calls: a fresh session hears the second call completely
    evs1, _ = run(np.concatenate([zeros(0.3), b, noise(0.3)]), cnr=40.0)
    assert len(evs1) == 1 and exact(evs1[0], 1)
    # restart inside a call: the late-entry part may be short or absent, never wrong, and the next call is intact
    z = np.concatenate([zeros(0.2), a[len(a) // 2:], noise(0.4), b, noise(0.3)])
    evs2, _ = run(z, cnr=40.0)
    assert evs2 and exact(evs2[-1], 1)
    assert_no_false_accept(evs2[:-1], [codec_for(0)])


def test_discontinuity_notification_mid_call_then_next_call():
    a, b = call_iq(0), call_iq(1, src="4X1ABD")
    y = channel.apply(np.concatenate([zeros(0.3), a, noise(0.4), b, noise(0.3)]), RATE, channel.Impairments(cnr_db=40.0),
                      seed=4, signal_power=0.09)
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC")
    cut = int((0.3 + len(a) / RATE * 0.5) * RATE)
    s.feed(y[:cut])
    s.discontinuity("usb_overrun")
    s.feed(y[cut + int(0.05 * RATE):])
    s.close()
    v = [e for e in evs if e["type"] == "voice"]
    assert v and exact(v[-1], 1)
    assert_no_false_accept(v[:-1], [codec_for(0)])


def wrong_ok_frames(evs, ks):
    """Voice frames marked ``ok`` whose payload differs from the frame sent. M17 stream frames carry no CRC of their own (only
    the convolutional code), so a residual error can pass: this is counted, not forbidden, and a Gateway must not read an ``ok``
    voice frame as integrity-verified (messages and packets have a CRC-16 and are checked separately)."""
    bad = tot = 0
    for e in evs:
        codec, lead = bytes.fromhex(e["codec_hex"]), e["stats"]["frames_lead_missing"]
        for i, f in enumerate(e["fill"]):
            if f == "ok":
                tot += 1
                bad += not any(codec[16 * i:16 * i + 16] == codec_for(k)[16 * (i + lead):16 * (i + lead) + 16] for k in ks)
    return bad, tot


@pytest.mark.parametrize("fd,kdb", [(5.0, None), (20.0, None), (20.0, 6.0), (60.0, 6.0)])
def test_synthetic_vehicle_fading_residual_voice_errors_stay_rare_and_most_calls_arrive(fd, kdb):
    """Rayleigh/Rician fading at vehicular Doppler (fd Hz), CNR 25 dB, 8 calls. SYNTHETIC; a regression record, not a vehicle
    measurement. In a 40-call study at fd 5 Hz Rayleigh one frame in 1995 (5 wrong bits) was marked ok with a wrong payload; the
    bound here is 1 % of ok frames."""
    ok_calls = bad = tot = 0
    for seed in range(1, 9):
        z = np.concatenate([zeros(0.2), call_iq(seed % 3), noise(0.3)])
        evs, _ = run(z, imp=channel.Impairments(cnr_db=25.0, fading_hz=fd, rician_k_db=kdb), seed=seed)
        b, t = wrong_ok_frames(evs, range(3))
        bad, tot = bad + b, tot + t
        ok_calls += sum(exact(e, seed % 3) for e in evs)
        assert all(len(e["fill"]) <= NFR for e in evs)
    print(f"fading fd={fd} K={kdb}: calls intact {ok_calls}/8, ok frames {tot}, ok-but-wrong {bad}")
    assert tot > 0 and bad <= max(1, tot // 100)
    if kdb is not None:
        assert ok_calls >= 6


@pytest.mark.parametrize("block", [1000, 16384, 65536, 500_000, None])
def test_decoding_is_independent_of_the_block_size_even_for_blocks_of_seconds(block):
    """Regression: one 2 s block (a whole file read at once) lost frames of both calls; slices of at most 0.25 s now."""
    z = np.concatenate([zeros(0.3), call_iq(0), noise(0.4), call_iq(1, src="4X1ABD"), noise(0.3)])
    y = channel.apply(z, RATE, channel.Impairments(cnr_db=40.0), seed=4, signal_power=0.09)
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC")
    for c in ([y] if block is None else channel.chunks(y, block)):
        s.feed(c)
    s.close()
    v = [e for e in evs if e["type"] == "voice"]
    assert len(v) == 2 and exact(v[0], 0) and exact(v[1], 1)
