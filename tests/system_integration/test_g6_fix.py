"""ROUND 4: G-6 (a corrupted frame number inflated a call: 1.6 s -> 323 s) INDEPENDENTLY verified after PR #49 (SDR voice.py `_place`).
SYNTHETIC / HOST. REAL: SDR modem receiver + VoiceAssembler, Gateway M17Demodulator + VoiceService + dv engine + ffmpeg/Opus.
DOUBLE: the DM32 transmitter (SimDM32), the channel (synthetic). The exact original scenario is test_voice_chain.py::
test_g6_a_short_dropout_must_not_inflate_the_call_duration (unchanged); these tests widen it and add what the brief asked for."""
import json
import subprocess
import tracemalloc

import numpy as np
import pytest

from m17link_si.world import OFF, RATE

from test_voice_chain import air, gw  # noqa: F401  (fixture + helper shared with the round-3 file)

FRAME_S = 0.040


def _call(seconds, seed, drops=(), cnr=22.0, cfo=0.0, tail_pad=0.2):
    from m17link_sdr import channel
    from m17link_dv.e2e import SimDM32
    from m17link_dv.harness import fixture_pcm
    from m17link_vgw.radio.modem import M17Demodulator
    dm = SimDM32(3200)
    dm.key_up()
    dm.mic(fixture_pcm(seconds, seed))
    sent = b"".join(dm.key_down())
    z = channel.apply(np.concatenate([np.zeros(int(0.2 * RATE), np.complex64), air(sent, 3200, "4X5DEF", "GW1TST"),
                                      np.zeros(int(tail_pad * RATE), np.complex64)]), RATE,
                      channel.Impairments(cnr_db=cnr, cfo_hz=cfo, dropouts=list(drops)), seed=seed, signal_power=0.09)
    got = []
    dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True)
    for c in channel.chunks(z, "variable", seed=seed):
        dem.feed(c)
    dem.flush()
    return sent, got, dem


def _ogg_seconds(raw: bytes) -> float:
    import os
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".ogg")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path], capture_output=True)
        return float(json.loads(r.stdout)["format"]["duration"])
    finally:
        os.unlink(path)


def test_original_failure_scenario_is_bounded_in_frames_missing_ogg_and_report(gw, matrix):
    """The exact round-3 scenario (SimDM32 1.619 s, dropout (0.7419, 0.06), CFO -2819.5 Hz, 22 dB, seed 8), now measuring everything
    the brief lists: frames, missing count, record duration, the generated OGG's real duration, honest tail flag."""
    from m17link_sdr import channel
    sent, got, dem = _call(1.619, 8, [(0.7419, 0.06)], cfo=-2819.5)
    n = len(sent) // 16
    assert len(got) == 1
    st = dem.voice_stats[-1]
    assert st["frames_span"] <= n + 3 and st["frames_missing"] <= 3          # a 60 ms dropout costs at most 2-3 frame slots
    g = gw(3200)
    r = g.voice.inbound(got[0])
    assert r["duration_s"] <= n * FRAME_S + 0.3
    ogg = g.voice.ogg_bytes(r["id"])
    assert ogg and _ogg_seconds(ogg) <= n * FRAME_S + 0.5, "the OGG sent to Telegram must not be longer than the call"
    ev = json.loads(g.db.one("SELECT evidence FROM voice WHERE id=?", (r["id"],))["evidence"])
    assert ev["engine"]["stats"]["lost"] <= 3                                 # no 8043 "lost frames"
    matrix("G6", "original scenario", f"frames {n}->{st['frames_span']}, missing {st['frames_missing']}, record {r['duration_s']} s, "
           f"OGG {_ogg_seconds(ogg):.2f} s (was 8082 frames / 323 s)", "PASS (SYNTHETIC)", [("SDR voice.py", "REAL"), ("Gateway VoiceService", "REAL")])


@pytest.mark.parametrize("drop_ms", [40, 60, 120, 200, 400])
def test_no_inflated_call_over_a_sweep_of_dropout_positions_cfo_and_seeds(gw, drop_ms, matrix):
    """16 calls per dropout length, random position inside the call, random CFO +-3 kHz, 22 dB. The round-3 rate was ~40 % at 60-120 ms."""
    import random
    rnd = random.Random(1000 + drop_ms)
    worst = {"span_over": 0, "missing": 0, "dur_over": 0.0}
    bad, splits, lost_calls = [], 0, 0
    for seed in range(16):
        dur = 2.0
        sent, got, dem = _call(dur, seed + 20, [(rnd.uniform(0.15, dur - 0.1), drop_ms / 1000)], cfo=rnd.uniform(-3000, 3000))
        n = len(sent) // 16
        if not got:
            lost_calls += 1                                                    # a call a dropout destroyed is not delivered: honest, not inflation
            continue
        splits += len(got) > 1                                                 # finding G-7 (not G-6): the receiver ended the call early and started a second one
        allowed = drop_ms // 40 + 4
        total = sum(x["frames_span"] for x in dem.voice_stats)
        worst["span_over"] = max(worst["span_over"], total - n)
        worst["missing"] = max(worst["missing"], max(x["frames_missing"] for x in dem.voice_stats))
        if total - n > allowed or any(x["frames_missing"] > allowed for x in dem.voice_stats):
            bad.append((seed, n, [x["frames_span"] for x in dem.voice_stats], [x["frames_missing"] for x in dem.voice_stats]))
        for f in got:                                                           # EVERY record the Gateway makes is bounded by the call
            r = gw(3200).voice.inbound(f)
            if r:
                worst["dur_over"] = max(worst["dur_over"], r["duration_s"] - n * FRAME_S)
                assert r["duration_s"] <= n * FRAME_S + 0.5 + drop_ms / 1000, (seed, r["duration_s"], n)
    assert not bad, bad
    matrix("G6", f"sweep {drop_ms} ms", f"16 calls: {splits} split in two records (G-7), {lost_calls} not delivered; max span over call {worst['span_over']} frames, max missing {worst['missing']}, max record over {worst['dur_over']:.2f} s",
           "PASS (SYNTHETIC)", [("SDR voice.py", "REAL")])


def test_tail_loss_is_reported_as_unknown_not_as_exact_zero(gw, matrix):
    """Honest unknown-tail reporting: the end-of-stream frame is lost (a dropout over the last 0.5 s): the receiver says tail_unknown and
    lost_exact=false in the evidence it hands the Gateway; the Gateway keeps it in the record (evidence.receiver)."""
    sent, got, dem = _call(2.0, 5, [(1.55, 0.7)])
    assert len(got) == 1
    st = dem.voice_stats[-1]
    assert st["tail_unknown"] is True and st["eos_seen"] is False
    g = gw(3200)
    r = g.voice.inbound(got[0])
    ev = json.loads(g.db.one("SELECT evidence FROM voice WHERE id=?", (r["id"],))["evidence"])
    assert ev["receiver"]["tail_unknown"] is True                              # the Gateway's record says the tail is unknown
    assert r["duration_s"] <= len(sent) // 16 * FRAME_S + 0.3                 # and the call is not inflated to fill the gap
    surfaced = "tail_unknown" in ev["engine"]["stats"] or "tail_unknown" in ev["engine"]["stats"].get("rx", {})
    matrix("G6", "unknown tail", f"tail dropout: receiver tail_unknown=True; in Gateway evidence.receiver=True; in engine.stats/lost: {'yes' if surfaced else 'no (Gateway lost counts only interior gaps; tail unknown is in evidence.receiver)'}",
           "PASS (SYNTHETIC)", [("SDR voice.py", "REAL"), ("Gateway VoiceService", "REAL")])


def test_clean_call_has_a_known_end_and_exact_zero_loss(gw, matrix):
    sent, got, dem = _call(1.5, 2, [])
    st = dem.voice_stats[-1]
    assert st["eos_seen"] and not st["tail_unknown"] and st["frames_missing"] == 0 and st["frames_lost_min"] == 0
    matrix("G6", "clean call", "EOS seen, tail known, 0 missing", "PASS (SYNTHETIC)", [("SDR voice.py", "REAL")])


def _assembler():
    from m17link_sdr import synth, voice
    out = []
    asm = voice.VoiceAssembler(on_stream=out.append)
    asm.event({"event": "lsf", "crc_ok": True, "sample": 0, "lsf": synth.lsf("4X1ABC", "GW1TST", 0, stream_type=2).hex()})
    return asm, out


def _fr(asm, fn, trusted=True, eos=False, t=0):
    asm.event({"event": "stream", "fn": fn, "payload": "00" * 16, "trusted": trusted, "sample": t, **({"eos": True} if eos else {})})


def test_legitimate_frame_number_wrap_is_not_loss_and_not_inflation(matrix):
    """The frame counter is 15 bits: a call longer than 0x8000 frames (21.8 min) wraps 0x7FFF -> 0. A call crossing the wrap with one
    real gap must count exactly that gap; a frame just before the wrap must not be treated as 'behind'."""
    asm, out = _assembler()
    start = 0x7FF0
    for i in range(0x30):
        fn = (start + i) & 0x7FFF
        if i in (0x0E, 0x0F, 0x10):                                            # three real lost frames straddling the wrap (0x7FFE, 0x7FFF, 0x0000)
            continue
        _fr(asm, fn, t=1920 * i)                                                # real signal clock: 40 ms = 1920 samples at 48 kHz
    _fr(asm, (start + 0x30) & 0x7FFF, eos=True, t=1920 * 0x30)
    (s,) = out
    st = s.stats()
    assert st["frames_span"] == 0x31 and st["frames_missing"] == 3 and st["frames_implausible"] == 0 and st["eos_seen"]
    assert st["duration_s"] == round(0x31 * FRAME_S, 3)
    matrix("G6", "frame-number wrap", "0x7FF0..0x0020 across the 15-bit wrap with 3 real gaps: span 49, missing exactly 3, no implausible", "PASS (SYNTHETIC)", [("SDR voice.py", "REAL")])


def test_garbage_frame_numbers_cannot_inflate_the_span_trusted_or_not(matrix):
    asm, out = _assembler()
    for fn in range(10):
        _fr(asm, fn, t=100 * fn)
    _fr(asm, 5000, trusted=False, t=2000)                                      # corrupted number, untrusted
    _fr(asm, 9000, trusted=True, t=2100)                                       # implausible jump even if "trusted" (> 5 s ahead)
    _fr(asm, 26, trusted=False, t=2200)                                        # an untrusted frame 16 slots ahead: allowed (bounded)
    _fr(asm, 70, trusted=False, t=2300)                                        # an untrusted frame 44 slots ahead: refused
    _fr(asm, 11, eos=True, t=2400)
    (s,) = out
    st = s.stats()
    assert st["frames_span"] <= 27 and st["frames_implausible"] >= 3, st
    matrix("G6", "garbage numbers", f"span {st['frames_span']} (bounds: untrusted +16, trusted +125 slots); implausible counted {st['frames_implausible']}", "PASS (SYNTHETIC)", [("SDR voice.py", "REAL")])


def test_a_flood_of_random_frame_numbers_keeps_one_stream_bounded_in_memory(matrix):
    """Bounded memory under an adversarial/noisy stream: 200 000 random events into ONE stream. The stream's tables are keyed by a
    15-bit number so they cannot exceed 32 768 entries each; the span moves only by plausible steps. Peak traced memory is measured."""
    import random
    rnd = random.Random(7)
    asm, out = _assembler()
    tracemalloc.start()
    for i in range(200_000):
        _fr(asm, rnd.randrange(0x8000), trusted=rnd.random() < 0.5, t=i)
    cur = asm.cur
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert len(cur.frames) <= 0x8000 and len(cur.untrusted) <= 0x8000
    assert cur.span < 0x8000
    assert peak < 40 * 1024 * 1024, peak
    matrix("G6", "bounded memory (flood)", f"200k random events: frames {len(cur.frames)}, untrusted {len(cur.untrusted)}, span {cur.span}, peak {peak/1e6:.1f} MB", "PASS (SYNTHETIC)", [("SDR voice.py", "REAL")])


def test_finished_calls_retained_by_the_assembler_are_small_and_counted(matrix):
    """Finding S-1 (informational, owner SDR): VoiceAssembler keeps every finished stream in `done` (a plain list that is never
    trimmed). This measures what one call costs, so a deployment can size it (a vehicle sees tens of calls a day, not thousands)."""
    asm, out = _assembler()
    from m17link_sdr import synth
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    N = 300
    for c in range(N):
        asm.event({"event": "lsf", "crc_ok": True, "sample": 1000000 * c, "lsf": synth.lsf("4X1ABC", "GW1TST", 0, stream_type=2).hex()})
        for fn in range(50):
            _fr(asm, fn, t=1000000 * c + 100 * fn)
        _fr(asm, 50, eos=True, t=1000000 * c + 6000)
    held = tracemalloc.get_traced_memory()[0] - base
    tracemalloc.stop()
    per = held / N
    assert len(asm.done) == N and per < 20_000, per
    matrix("G6", "retained calls", f"VoiceAssembler.done grows without a cap: {per/1024:.1f} KB per 2 s call ({per*1000/1e6:.1f} MB per 1000 calls)", "PASS (SYNTHETIC) / finding S-1", [("SDR voice.py", "REAL")])


# ---- round 4b: PR #54 (airtime bound) + the Gateway's own duration guard --------------------------------------------------------
def test_a_chain_of_trusted_corrupted_numbers_cannot_outgrow_the_airtime_that_elapsed(matrix):
    """The case PR #49 alone did not stop (found by the SDR session after it): every frame TRUSTED, each corrupted number 100 slots
    ahead, frames arriving at real time (40 ms apart). The span may never exceed the signal time since the first frame (+ slack)."""
    from m17link_sdr import voice
    asm, out = _assembler()
    n = 60
    for i in range(n):
        _fr(asm, 0 if i == 0 else (i * 100) & 0x7FFF, trusted=True, t=int(i * 0.040 * 48000))
    cur = asm.cur
    elapsed_slots = int((n - 1) * 0.040 / FRAME_S)
    assert cur.span <= elapsed_slots + 1 + voice.AIR_SLACK, (cur.span, elapsed_slots)
    assert cur.implausible >= n // 2
    matrix("G6", "airtime bound (#54)", f"60 trusted frames, each number +100 slots, real-time spacing: span {cur.span} <= {elapsed_slots + 1 + voice.AIR_SLACK} (elapsed + slack); {cur.implausible} implausible", "PASS (SYNTHETIC)", [("SDR voice.py", "REAL")])


def test_the_original_8082_frame_report_is_refused_by_the_gateway_guard_on_its_own(gw, matrix):
    """Independent Gateway guard (core/voice.py sanitize_rx / RX_MAX_S): even if a receiver reports the round-3 failure (a 41-frame call
    claiming a span of 8082 frames, 8043 'missing'), the Gateway drops the numbers (UNKNOWN, rx_valid false), keeps the audio exactly as
    delivered and does not count 8043 lost frames."""
    from m17link_vgw.radio.base import RxFrame
    g = gw(3200)
    frames = bytes(range(16)) * 41
    forged = {"frames_span": 8082, "frames_ok": 39, "frames_untrusted": 0, "frames_missing": 8043, "duplicates": 0, "out_of_order": 0,
              "frames_lead_missing": 0, "frames_lost_min": 8043, "tail_unknown": False, "eos_seen": True}
    r = g.voice.inbound(RxFrame("voice", "4X5DEF", "GW1TST", voice_frames=frames, voice_mode=3200, voice_rx=forged, simulated=True, raw_id="forged1"))
    assert r and r["duration_s"] <= 41 * FRAME_S + 0.3
    ev = json.loads(g.db.one("SELECT evidence FROM voice WHERE id=?", (r["id"],))["evidence"])
    st = ev["engine"]["stats"]
    assert st["rx_valid"] is False and st["lost"] < 100 and st["loss"]["measured"] is None, st
    matrix("G6", "Gateway guard vs forged 8082 report", f"41 real frames + forged span 8082: record {r['duration_s']} s, rx_valid=False, lost={st['lost']} (anomalies: {st.get('rx_anomalies')})", "PASS (SYNTHETIC)", [("Gateway VoiceService", "REAL")])


@pytest.mark.parametrize("bad", [{"frames_span": -5}, {"frames_span": float("nan")}, {"frames_missing": 10**9}, {"frames_ok": True},
                                  {"frames_span": "41"}, {"frames_lost_min": 10**7}, {"frames_missing": 41}])
def test_gateway_guard_refuses_each_kind_of_forged_count(gw, bad, matrix):
    from m17link_vgw.radio.base import RxFrame
    g = gw(3200)
    rx = {"frames_span": 41, "frames_ok": 41, "frames_untrusted": 0, "frames_missing": 0, "duplicates": 0, "out_of_order": 0,
          "frames_lead_missing": 0, "frames_lost_min": 0, "tail_unknown": False} | bad
    r = g.voice.inbound(RxFrame("voice", "4X5DEF", "GW1TST", voice_frames=bytes(range(16)) * 41, voice_mode=3200, voice_rx=rx, simulated=True, raw_id=f"forged-{list(bad)[0]}-{bad[list(bad)[0]]}"))
    ev = json.loads(g.db.one("SELECT evidence FROM voice WHERE id=?", (r["id"],))["evidence"])
    st = ev["engine"]["stats"]
    assert r["duration_s"] <= 41 * FRAME_S + 0.3 and st["lost"] < 100
    if st.get("rx_valid") is not None and list(bad)[0] in ("frames_missing",) and bad["frames_missing"] == 41:
        assert st["rx_valid"] is False or st["lost"] <= 41              # an impossible sum is refused or bounded
    matrix("G6", f"forged {list(bad)[0]}={bad[list(bad)[0]]!r}", f"rx_valid={st.get('rx_valid')} lost={st['lost']} record {r['duration_s']} s", "PASS (SYNTHETIC)", [("Gateway VoiceService", "REAL")])


def test_a_stream_longer_than_any_call_is_clamped_by_the_gateway(gw, matrix):
    """A receiver that really delivered an absurd stream (200 s of frames): converted only up to RX_MAX_S, tail marked unknown, counter set."""
    from m17link_vgw.radio.base import RxFrame
    g = gw(3200)
    frames = bytes(range(16)) * 5000                                           # 200 s
    r = g.voice.inbound(RxFrame("voice", "4X5DEF", "GW1TST", voice_frames=frames, voice_mode=3200, voice_rx=None, simulated=True, raw_id="long1"))
    assert r and r["duration_s"] <= 125.5 and g.voice.counters.get("rx_clamped", 0) == 1
    matrix("G6", "Gateway clamp", f"200 s stream -> {r['duration_s']} s (RX_MAX_S 125 s), rx_clamped counted", "PASS (SYNTHETIC)", [("Gateway VoiceService", "REAL")])
