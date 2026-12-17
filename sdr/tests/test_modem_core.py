# SPDX-License-Identifier: MIT
"""SYNTHETIC tests for the SDR modem layer: reference encoder vs core, channel/sweep determinism, ModemReceiver
(AFC, exact UTF-8 recovery, chunk independence, negative corpus), telemetry, activity, voice assembly, TX shaping,
ModemSession events, bench/endurance smoke and the lab CLI. Seeds are fixed; thresholds are the measured behaviour
with margin, never lowered to make a run pass."""
import json
import subprocess
import sys

import numpy as np
import pytest

core = pytest.importorskip("m17link.core")

from m17link_sdr import (activity, bench, channel, endurance, labcli, m17ref, modem, modem_tx, sweep,  # noqa: E402
                         telemetry, testsig, voice)
from m17link_sdr.modem_rx import ModemReceiver  # noqa: E402

RATE, OFF = 250_000.0, 50_000.0


def decode(z, rate=RATE, off=OFF, chunking="variable", seed=1, **kw):
    got = []
    rx = ModemReceiver(rate, off, label="SYNTHETIC", on_message=got.append, **kw)
    for c in channel.chunks(z, chunking, seed=seed):
        rx.feed(c)
    rx.flush()
    rx.close()
    return rx, got


# ---- reference encoder ---------------------------------------------------------------------------------------------
def test_compat_check_reference_encoder_matches_core_bit_for_bit():
    rep = labcli.compat_check()
    assert rep["failed"] == 0, [c for c in rep["checks"] if not c["ok"]]
    assert rep["passed"] >= 20


@pytest.mark.parametrize("data,want", m17ref.CRC_VECTORS)
def test_crc_vectors(data, want):
    assert m17ref.crc16(data) == want


def test_golay_codewords_have_minimum_distance_8():
    words = [m17ref.golay24(d) for d in range(0, 4096, 37)]
    dmin = min(bin(a ^ b).count("1") for i, a in enumerate(words) for b in words[i + 1:])
    assert dmin >= 8


# ---- channel / sweep -------------------------------------------------------------------------------------------------
def test_channel_is_deterministic_per_seed_and_cnr_is_calibrated():
    tr = testsig.build(["HELLO"], rate=RATE, offset_hz=OFF, seed=3)
    imp = channel.Impairments(cnr_db=10, cfo_hz=1234, dc=0.01 + 0j, fading_hz=5)
    a = channel.apply(tr.z, RATE, imp, seed=9, signal_power=tr.signal_power)
    b = channel.apply(tr.z, RATE, imp, seed=9, signal_power=tr.signal_power)
    c = channel.apply(tr.z, RATE, imp, seed=10, signal_power=tr.signal_power)
    assert np.array_equal(a, b) and not np.array_equal(a, c)
    # noise only: variance = P * rate / 12500 / 10^(cnr/10)
    n = channel.apply(np.zeros(200_000, np.complex64), RATE, channel.Impairments(cnr_db=10), seed=1, signal_power=0.09)
    want = 0.09 * RATE / 12500 / 10
    assert abs(np.var(n) / want - 1) < 0.02


def test_chunks_cover_the_signal_exactly():
    z = np.arange(100_003).astype(np.complex64)
    for mode in ("variable", 1, 7, 4096):
        assert np.array_equal(np.concatenate(list(channel.chunks(z, mode, seed=4))), z)


def test_sweep_is_reproducible_and_wilson():
    sw = sweep.Sweep("t", "cnr_db", [20], trials=2, texts=["en_short"])
    r1, s1 = sweep.run([sw], ["modem"], base_seed=5)
    r2, s2 = sweep.run([sw], ["modem"], base_seed=5)
    assert [x.seed for x in r1] == [x.seed for x in r2]
    assert s1[0]["success_rate"] == s2[0]["success_rate"] == 1.0
    lo, hi = sweep.wilson(10, 10)
    assert hi == 1.0 and 0.69 < lo < 0.73


# ---- receiver ------------------------------------------------------------------------------------------------------------
TEXTS = [testsig.CORPUS[k] for k in ("he_short", "he_telegram", "mixed", "en_short", "frame_boundary_24",
                                      "emoji_utf8_4byte")]


@pytest.mark.parametrize("chunking", ["variable", 1, 7, 4096])
def test_exact_utf8_recovery_any_chunking(chunking):
    tr = testsig.build(TEXTS[:3] if chunking == 1 else TEXTS, rate=RATE, offset_hz=OFF, seed=2)
    z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=25), seed=2, signal_power=tr.signal_power)
    _, got = decode(z, chunking=chunking)
    assert [m.text for m in got] == tr.texts


@pytest.mark.parametrize("cfo", [-7000, -5000, 3600, 5000, 7000])
def test_afc_recovers_large_cfo(cfo):
    # measured: baseline 0 % at |CFO| >= 5 kHz (CNR 8..10); modem 100 % at CNR 10 with +-7.5 kHz
    tr = testsig.build([testsig.CORPUS["he_telegram"]] * 3, rate=RATE, offset_hz=OFF, seed=11)
    z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=12, cfo_hz=cfo), seed=11, signal_power=tr.signal_power)
    rx, got = decode(z)
    assert [m.text for m in got] == tr.texts
    assert abs(rx.m["cfo_total_hz"] - cfo) < 150


def test_no_afc_prior_or_hidden_correction_by_default():
    rx = ModemReceiver(RATE, OFF)
    assert rx.m.get("cfo_estimate_hz", 0) in (0, 0.0, None)


@pytest.mark.parametrize("imp", [
    channel.Impairments(cnr_db=25, truncate_s=0.45),                    # cut mid-transmission
    channel.Impairments(cnr_db=25, dropouts=[(0.30, 0.02)]),            # 20 ms hole in the payload
    channel.Impairments(cnr_db=25, dropouts=[(0.30, 0.02)], remove_dropouts=True),
])
def test_damaged_transmissions_are_never_accepted_as_wrong_text(imp):
    tr = testsig.build([testsig.CORPUS["long_mixed"]], rate=RATE, offset_hz=OFF, seed=5, lead_s=0.2)
    z = channel.apply(tr.z, RATE, imp, seed=5, signal_power=tr.signal_power)
    _, got = decode(z)
    assert all(m.text == tr.texts[0] for m in got)


def test_noise_only_gives_no_messages():
    z = channel.apply(np.zeros(int(RATE * 5), np.complex64), RATE, channel.Impairments(cnr_db=0), seed=3,
                      signal_power=0.09)
    rx, got = decode(z)
    assert got == []


# ---- telemetry / activity -------------------------------------------------------------------------------------------------
def test_telemetry_validates_and_labels_estimates():
    tr = testsig.build(["HELLO"], rate=RATE, offset_hz=OFF, seed=1)
    z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=15), seed=1, signal_power=tr.signal_power)
    rx, got = decode(z)
    doc = telemetry.snapshot(rx, label="SYNTHETIC")
    assert telemetry.validate(doc) == []
    sr = telemetry.signal_report(rx)
    assert sr["rssi_dbm"] is None                  # never a calibrated dBm without a calibration
    assert set(sr) >= {"rssi_dbm", "level_dbfs", "snr_db", "above_floor_db", "fec_corrected"}


def _activity_states(z):
    rx = ModemReceiver(RATE, OFF, label="SYNTHETIC")
    act = activity.ActivityDetector(RATE, clock=lambda: 0.0).attach(rx)
    seen = []
    for c in channel.chunks(z, 12_500):
        rx.feed(c)
        seen.append(act.state)
    return seen


def test_activity_noise_is_idle_m17_is_detected_fm_is_other():
    n = int(RATE * 1.5)
    noise = channel.apply(np.zeros(n, np.complex64), RATE, channel.Impairments(cnr_db=0), seed=1, signal_power=0.09)
    assert _activity_states(noise)[-1] == activity.IDLE
    tr = testsig.build([testsig.CORPUS["long_mixed"]], rate=RATE, offset_hz=OFF, seed=1, lead_s=1.0, tail_s=0.0)
    m17 = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=20), seed=1, signal_power=tr.signal_power)
    assert activity.M17 in _activity_states(m17)
    fm = channel.apply(np.zeros(int(RATE * 2.5), np.complex64), RATE, channel.Impairments(
        cnr_db=0, interferers=[{"kind": "noise_fm", "offset_hz": OFF, "rel_db": 20, "start_s": 1.0}]), seed=1,
        signal_power=0.09)
    st = _activity_states(fm)
    assert activity.OTHER in st and activity.M17 not in st


def test_activity_stale_measurement_reads_busy():
    t = [0.0]
    a = activity.ActivityDetector(RATE, clock=lambda: t[0])
    for i in range(20):
        a.segment(int((i + 1) * 0.004 * RATE), False, {"segments": i + 1})
    assert a.state == activity.IDLE and not a.busy()
    t[0] = 10.0
    assert a.busy() and a.report()["state"] == activity.UNKNOWN


# ---- voice ---------------------------------------------------------------------------------------------------------------
def _ev_lsf(mode=3200, src="4Z5ABC"):
    lsf = m17ref.lsf(0xFFFFFFFFFFFF, m17ref.callsign_encode(src), 0x0001 | ((2 if mode == 3200 else 3) << 1))
    return {"event": "lsf", "crc_ok": True, "lsf": lsf.hex()}


def _ev_stream(fn, trusted=True, eos=False, pay=None):
    return {"event": "stream", "fn": fn, "trusted": trusted, "eos": eos,
            "payload": (pay or bytes([fn & 0xFF]) * 16).hex()}


def test_voice_assembler_orders_by_fn_counts_missing_duplicates_untrusted():
    t = [0.0]
    a = voice.VoiceAssembler(clock=lambda: t[0])
    a.event(_ev_lsf())
    for fn in (0, 1, 1, 3, 2):
        a.event(_ev_stream(fn))
    a.event(_ev_stream(5, trusted=False))
    a.event(_ev_stream(6, eos=True))
    assert len(a.done) == 1
    s = a.done[0]
    st = s.stats()
    assert st["frames_ok"] == 5 and st["frames_missing"] == 1 and st["frames_untrusted"] == 1
    assert st["duplicates"] == 1 and st["end_reason"] == "eos"
    out, fill = s.codec_bytes("mute")
    assert len(out) == 7 * 16 and out[4 * 16:5 * 16] == bytes(16)      # the missing frame keeps its 40 ms slot


def test_voice_assembler_late_entry_continues_after_lost_sync():
    t = [0.0]
    a = voice.VoiceAssembler(clock=lambda: t[0], gap_s=0.6)
    a.event(_ev_lsf())
    for fn in range(5):
        a.event(_ev_stream(fn))
    a.event({"event": "lost"})
    t[0] = 0.3
    a.event(_ev_lsf())                     # late entry: the same src/dst/mode
    for fn in range(8, 12):
        a.event(_ev_stream(fn))
    a.event(_ev_stream(12, eos=True))
    assert len(a.done) == 1 and a.done[0].stats()["frames_missing"] == 3


def test_voice_golden_bits_loopback_bit_exact():
    bits = voice.golden_codec_bits(3200)
    if bits is None:
        pytest.skip("no audio-lab golden vectors in this checkout")
    r = voice.loopback(bits[: 8 * 2 * 40], 3200, imp=channel.Impairments(cnr_db=20, cfo_hz=2500), seed=3)
    assert r["frames_bit_exact"] == r["frames_sent"] and r["codec_bytes_exact"]


# ---- TX shaping (samples only; nothing is transmitted) ----------------------------------------------------------------
def test_tx_burst_ramp_backoff_and_decodes():
    tx = modem_tx.M17Transmitter(RATE, OFF)
    b = tx.sms("4Z5ABC", "@ALL", "שלום מהטלגרם")
    assert np.max(np.abs(b.iq)) <= 10 ** (-1 / 20) + 1e-4
    nr = int(0.002 * RATE)
    pad = int(0.05 * RATE)
    on = np.abs(b.iq[pad: pad + nr])
    assert on[0] < 0.05 and np.all(np.diff(on) >= -1e-3)          # raised-cosine rise, no step
    _, got = decode(np.concatenate([np.zeros(25_000, np.complex64), b.iq]))
    assert [m.text for m in got] == ["שלום מהטלגרם"]


def test_tx_refusals():
    tx = modem_tx.M17Transmitter(RATE, OFF, max_airtime_s=0.3)
    with pytest.raises(modem_tx.TxRefused):
        tx.sms("4Z5ABC", "@ALL", "")
    with pytest.raises(modem_tx.TxRefused):
        tx.sms("4Z5ABC", "@ALL", "x" * 2000)
    with pytest.raises(modem_tx.TxRefused):
        tx.sms("4Z5ABC", "@ALL", "x" * 400)                         # over the 0.3 s airtime limit


# ---- session / events --------------------------------------------------------------------------------------------------
def test_modem_session_events_and_gateway_mapping():
    evs = []
    s = modem.ModemSession(RATE, OFF, evs.append, label="SYNTHETIC", telemetry_every_s=1.0)
    tr = testsig.build(["הכול תקין", "HELLO FROM PLUTO"], rate=RATE, offset_hz=OFF, seed=4)
    z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=20, cfo_hz=3600), seed=4, signal_power=tr.signal_power)
    for c in channel.chunks(z, "variable", seed=4):
        s.feed(c)
    s.close()
    pk = [e for e in evs if e["type"] == "packet"]
    assert [e["text"] for e in pk] == tr.texts
    assert all(e["schema"] == modem.SCHEMA and e["label"] == "SYNTHETIC" for e in evs)
    assert any(e["type"] == "telemetry" for e in evs) and any(e["type"] == "activity" for e in evs)
    kw = modem.to_rx_frame_kwargs(pk[0])
    assert kw["kind"] == "text" and kw["text"] == "הכול תקין" and kw["simulated"] is True
    assert kw["signal"]["rssi_dbm"] is None
    json.dumps(evs, ensure_ascii=False)                                 # events are JSON-serialisable


# ---- performance smoke ------------------------------------------------------------------------------------------------------
def test_bench_and_endurance_smoke():
    m = bench.machine()
    assert "label" in m
    doc = bench.run([RATE], 1.0, ["modem"])
    assert doc["results"][0]["x_realtime"] > 1
    rep = endurance.run(20.0, RATE, OFF, seed=3, report_every_s=10)
    assert rep["false_detections"] == 0 and rep["accepted_damaged_count"] == 0
    assert rep["texts_decoded_exact"] == rep["texts_sent_clean"]


# ---- CLI --------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("args", [["doctor", "--json"], ["compat-check", "--json"], ["hw-inspect", "--fake", "--json"],
                                  ["loopback", "--json", "--text", "he_short"]])
def test_cli_smoke(args):
    import os
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(root / "sdr"), str(root / "host" / "sdk" / "python")]))
    p = subprocess.run([sys.executable, "-m", "m17link_sdr", *args], capture_output=True, text=True, env=env,
                       timeout=300)
    assert p.returncode == 0, p.stderr[-2000:]
    json.loads(p.stdout)


# ---- live runner, opt-in modem receiver (synthetic source) --------------------------------------------------------------
def test_runner_with_modem_receiver(tmp_path):
    import pathlib as _p

    from m17link_sdr import config as C
    from m17link_sdr.runner import ReceiverRun, make_source
    cfg = C.Config()
    cfg.receiver.source = "synthetic"
    cfg.filters.allowed_sources = ["SIM1"]
    cfg.logs.dir = str(tmp_path / "logs")
    cfg.location.jsonl = str(tmp_path / "loc.jsonl")
    src = make_source(cfg, items=[{"kind": "location", "text": "31.5,34.5", "src": "SIM1", "msg_id": 1},
                                  {"kind": "sms", "text": "שלום מהטלגרם", "src": "SIM1"}], realtime=False)
    run_ = ReceiverRun(cfg, src, None, receiver="modem")
    run_.open()
    assert type(run_.decoder).__name__ == "ModemReceiver"
    summary = run_.run(seconds=20)
    ev = [json.loads(x) for x in (_p.Path(summary["log_dir"]) / "events.jsonl").read_text().splitlines()]
    assert [e["text"] for e in ev if e["event"] == "MESSAGE_DECODED"] == ["שלום מהטלגרם"]
    assert len([e for e in ev if e["event"] == "LOCATION"]) == 1
    with pytest.raises(ValueError):
        ReceiverRun(cfg, src, None, receiver="other")


def test_afc_is_not_pulled_by_a_strong_adjacent_channel():
    # regression (found by the campaign): a +40 dB FM signal at +12.5 kHz leaked into the AFC search window and
    # pulled the estimate (modem 0.72 vs baseline 0.97). The AFC now works on the excess over a per-bin background.
    sw = sweep.Sweep("aci40", "interferers", [[{"kind": "noise_fm", "offset_hz": 12_500, "rel_db": 40}]], trials=20,
                     base={"cnr_db": 15}, texts=["mixed"])
    _, summ = sweep.run([sw], ["baseline", "modem"], base_seed=2026)
    rate = {s["receiver"]: s["success_rate"] for s in summ}
    assert rate["modem"] >= rate["baseline"] and rate["modem"] >= 0.85, rate
    assert all(s["wrong_payload"] == 0 for s in summ)


def test_cfo_total_reported_at_message_time():
    # regression: when one released chunk held the end of a burst and the AFC's return to the prior, the decoder's
    # events ran after the return, so cfo_total_hz lost the AFC part (-47 Hz reported for a 3600 Hz offset in this
    # case). Decoding was unaffected. Case found by sdr/benchmarks/estimators.py.
    seed = 15011
    tr = testsig.build([testsig.CORPUS["mixed"]], rate=RATE, offset_hz=OFF, seed=seed, jitter_s=0.05)
    z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=15, cfo_hz=3600), seed=seed, signal_power=tr.signal_power)
    seen = []
    rx = ModemReceiver(RATE, OFF, on_message=lambda m: seen.append(rx.m["cfo_total_hz"]))
    for c in channel.chunks(z, "variable", seed=seed):
        rx.feed(c)
    rx.close()
    assert len(seen) == 1 and abs(seen[0] - 3600) < 150, seen


def test_waveform_reads_ci16_recordings(tmp_path):
    # regression: read_fixture assumed cf32, while 'run --record' writes ci16_le (half the samples, garbage values)
    from m17link_sdr import replay, waveform
    tr = testsig.build(["HELLO"], rate=RATE, offset_hz=OFF, seed=2)
    p = replay.write_sigmf(tmp_path / "rec", tr.z, RATE, 433.425e6, label="SYNTHETIC", datatype="ci16_le")
    z, meta = waveform.read_fixture(p)
    assert len(z) == len(tr.z) and np.max(np.abs(z - tr.z)) < 2e-4


def test_psd_report_on_noise():
    rng = np.random.default_rng(1)
    z = ((rng.standard_normal(2_500_000) + 1j * rng.standard_normal(2_500_000)) * 0.01).astype(np.complex64)
    r = labcli.psd_report(z, RATE, OFF, "SYNTHETIC")
    assert abs(r["channel_minus_surroundings_db"]) < 0.5 and r["channel_flatness_db"] < 1.0


def test_afc_does_not_reestimate_during_a_long_transmission():
    # regression: only 'sync' events counted as sync, so during a long packet (packet_frame events) or a voice
    # stream (stream events) the AFC re-estimated every 200 ms and finally adopted the signal itself as background,
    # then applied a garbage estimate to the last frames (long_mixed failed at CNR 15 in the campaign).
    # seed 581647300 is the campaign case: the previous code re-estimated 6 times, adopted the signal as background
    # and lost the message; with locked frames counted as sync evidence it decodes with no adoption.
    seed = 581647300
    for key in ("long_mixed", "max_hebrew"):
        tr = testsig.build([testsig.CORPUS[key]], rate=RATE, offset_hz=OFF, seed=seed, jitter_s=0.05)
        z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=15), seed=seed, signal_power=tr.signal_power)
        rx, got = decode(z, seed=seed)
        assert [m.text for m in got] == tr.texts, key
        assert not rx.m.get("afc_background_adopted"), key
        assert rx.m["afc_estimates"] <= 3, key
    bits = voice.golden_codec_bits(3200)
    if bits is None:
        pytest.skip("no golden vectors")
    r = voice.loopback(bits, 3200, imp=channel.Impairments(cnr_db=20, cfo_hz=3000), seed=3)   # 6 s stream
    assert r["frames_bit_exact"] == r["frames_sent"] and r["streams"] == 1


def test_events_carry_the_total_carrier_offset():
    # the gateway's M17Demodulator keeps a median of event 'offset' values as the received station's carrier offset.
    # Behind the AFC 'offset' is only the residual, so events also carry offset_total_hz (and afc_hz).
    tr = testsig.build([testsig.CORPUS["mixed"]], rate=RATE, offset_hz=OFF, seed=4)
    z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=20, cfo_hz=5000), seed=4, signal_power=tr.signal_power)
    evs = []
    rx, got = decode(z, on_event=lambda d: evs.append(dict(d)))
    assert [m.text for m in got] == tr.texts
    tot = [d["offset_total_hz"] for d in evs if d.get("event") in ("lsf", "packet_frame") and "offset_total_hz" in d]
    assert tot and all(abs(t - 5000) < 300 for t in tot), tot
    assert all(abs(d["offset"]) < 1500 for d in evs if d.get("event") == "lsf" and d.get("offset") is not None)
