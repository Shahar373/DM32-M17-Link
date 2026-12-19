import numpy as np
import pytest

from m17link_dv import audio, bridge, harness, playout, streamcodec


def pcm(sec, seed=1):
    return harness.fixture_pcm(sec, seed)


@pytest.mark.parametrize("mode", [3200, 1600])
def test_stream_encoder_equals_one_shot_codec(codec2, mode):
    p = pcm(3)
    pays = streamcodec.encode_clip(p, mode)
    assert all(len(x) == 16 for x in pays)
    cat = b"".join(x if mode == 3200 else x[:8] for x in pays)
    assert cat == codec2.encode(p, mode)[:len(cat)]
    assert len(pays) == 75                       # 3 s / 40 ms


def test_chunked_feed_equals_whole(codec2):
    p = pcm(2)
    whole = streamcodec.encode_clip(p, 3200)
    e = streamcodec.StreamEncoder(3200)
    out = []
    for i in range(0, len(p), 137):              # odd chunk size on purpose
        out += e.feed(p[i:i + 137])
    out += e.flush()
    assert out == whole
    assert len(e._buf) == 0                      # bounded: nothing retained


def test_1600_carries_data_bytes(codec2):
    e = streamcodec.StreamEncoder(1600)
    out = e.feed(pcm(1), data=bytes(range(200)))
    assert out[0][8:] == bytes(range(8)) and out[1][8:] == bytes(range(8, 16))


def test_payload_size_and_rate(codec2):
    assert len(streamcodec.encode_clip(pcm(1), 3200)) == 25     # 40 ms frames
    assert len(b"".join(streamcodec.encode_clip(pcm(1), 3200))) == 400    # 3200 bit/s
    assert sum(len(x[:8]) for x in streamcodec.encode_clip(pcm(1), 1600)) == 200   # 1600 bit/s


def test_decoder_conceals_then_mutes(codec2):
    pays = streamcodec.encode_clip(pcm(1), 3200)
    d = streamcodec.StreamDecoder(3200)
    d.decode(pays[0])
    out = [d.decode(None) for _ in range(5)]
    assert d.concealed == 2 and d.muted == 3
    assert not np.any(out[-1])
    assert np.any(out[0])


def test_playout_in_order_duplicates_swap_loss():
    pb = playout.PlayoutBuffer(3)
    order = [0, 1, 2, 3, 3, 5, 4, 6, 8, 9, 10, 11]      # dup 3, swap 5/4, 7 missing
    got = []
    for fn in order:
        pb.push(fn, bytes([fn]) * 16)
        while (r := pb.pop_paced()):
            got.append(r)
    got += list(pb.drain())
    assert [g[0] for g in got] == list(range(12))
    assert [g[0] for g in got if g[1] is None] == [7]
    s = pb.stats
    assert (s.duplicates, s.lost, s.reordered) == (1, 1, 1)
    assert s.max_occupancy <= pb.depth + 1


def test_playout_bounded_for_long_call():
    pb = playout.PlayoutBuffer(3)
    for fn in range(20000):                              # 13 minutes of frames
        pb.push(fn & 0x7FFF, b"x" * 16)
        pb.pop_paced()
    assert pb.stats.max_occupancy <= 4 and len(pb._held) <= 4
    assert pb.capacity_bytes == 96


def test_playout_frame_number_wrap():
    pb = playout.PlayoutBuffer(2)
    got = []
    for fn in (0x7FFE, 0x7FFF, 0, 1, 2):
        pb.push(fn, b"y" * 16)
        while (r := pb.pop_paced()):
            got.append(r[0])
    got += [r[0] for r in pb.drain()]
    assert got == [0x7FFE, 0x7FFF, 0, 1, 2]


def test_playout_late_frame_after_loss_declared():
    pb = playout.PlayoutBuffer(2)
    got = []
    for fn in (0, 1, 3, 4, 5, 2):
        pb.push(fn, b"z" * 16)
        while (r := pb.pop_paced()):
            got.append(r)
    got += list(pb.drain())
    assert pb.stats.late == 1 and any(g == (2, None) for g in got)


def test_playout_new_call_resets():
    pb = playout.PlayoutBuffer(2)
    for fn in range(5):
        pb.push(fn, b"a" * 16)
        pb.pop_paced()
    pb.push(9000, b"b" * 16)
    assert pb.stats.resets == 1


def test_audio_analyze_clipping_and_normalize():
    x = np.full(8000, 32767, "<i2")
    assert audio.analyze(x)["clipped"] == 8000
    q = (pcm(1) // 8).astype("<i2")
    y, info = audio.normalize(q)
    assert info["applied"] and audio.analyze(y)["peak_dbfs"] > audio.analyze(q)["peak_dbfs"]
    assert audio.analyze(y)["peak_dbfs"] <= -2.5
    z, info = audio.normalize(np.zeros(800, "<i2"))
    assert not info["applied"] and not z.any()
    n, info = audio.normalize((np.random.default_rng(0).normal(0, 3, 8000)).astype("<i2"))
    assert info["gain_db"] <= 12.0 or not info["applied"]      # noise is never boosted past the cap


def test_trim_silence():
    x = np.concatenate([np.zeros(8000, "<i2"), pcm(1), np.zeros(8000, "<i2")])
    y = audio.trim_silence(x)
    assert len(pcm(1)) <= len(y) < len(x) - 8000


@pytest.mark.parametrize("secs", [1, 5, 10, 15, 30])
def test_to_radio_and_back_all_durations(codec2, need_ffmpeg, secs):
    ogg = audio.pcm_to_ogg_opus(pcm(secs))
    plan = bridge.to_radio(ogg, 3200, max_seconds=30)
    assert abs(plan.seconds - secs) <= 0.04 and not plan.truncated
    call = bridge.to_telegram(list(enumerate(plan.payloads)))
    assert abs(call.seconds - secs) <= 0.04
    assert call.stats["lost"] == 0 and call.stats["max_occupancy"] <= 3
    back = audio.decode_to_pcm(call.ogg)
    assert abs(len(back) / 8000 - secs) < 0.1


def test_limit_rejects_and_truncates(codec2, need_ffmpeg):
    ogg = audio.pcm_to_ogg_opus(pcm(12))
    with pytest.raises(bridge.VoiceRejected) as e:
        bridge.to_radio(ogg, max_seconds=10)
    assert e.value.reason == "too_long"
    plan = bridge.to_radio(ogg, max_seconds=10, truncate=True)
    assert plan.truncated and plan.seconds <= 10.04


def test_rejects_garbage_silence_empty(codec2, need_ffmpeg):
    with pytest.raises(bridge.VoiceRejected) as e:
        bridge.to_radio(b"not audio at all")
    assert e.value.reason in ("undecodable", "empty")
    with pytest.raises(bridge.VoiceRejected) as e:
        bridge.to_radio(audio.pcm_to_wav(np.zeros(16000, "<i2")))
    assert e.value.reason == "silent"


def test_clipped_input_is_reported(codec2, need_ffmpeg):
    loud = np.clip(pcm(2).astype(np.int32) * 6, -32768, 32767).astype("<i2")
    plan = bridge.to_radio(audio.pcm_to_wav(loud))
    assert plan.clipped_input > 0


def test_too_short_call_rejected(codec2, need_ffmpeg):
    pays = streamcodec.encode_clip(pcm(1), 3200)[:3]
    with pytest.raises(bridge.VoiceRejected) as e:
        bridge.to_telegram(pays)
    assert e.value.reason == "too_short"


def test_loss_scenarios_keep_duration(codec2, need_ffmpeg):
    r = harness.path_b(2)
    assert r["bits_equal_one_shot_encoder"]
    for name, s in r["scenarios"].items():
        if name != "interrupted_half":
            assert abs(s["seconds"] - 2.0) <= 0.04, name
    assert r["scenarios"]["two_missing"]["stats"]["lost"] == 2
    assert r["scenarios"]["one_duplicate"]["stats"]["duplicates"] == 1
    assert r["scenarios"]["interrupted_half"]["seconds"] == pytest.approx(1.0, abs=0.04)


def test_golden_vectors_bit_exact_over_iq(codec2, need_core):
    r = harness.path_e()
    for k, row in r["rows"].items():
        assert row.get("vector_sha256_ok") and row["bit_exact_all"], (k, row)


def test_iq_loopback_exact_at_good_cnr(codec2, need_core, need_ffmpeg):
    r = harness.path_c(2, cnrs=(None, 14))
    for k, row in r["rows"].items():
        assert row["frames"]["bit_exact"] == row["frames"]["sent"], k


def test_full_gateway_path_d(codec2, need_core, need_ffmpeg):
    r = harness.path_d(3)
    assert r["frames"]["frame_loss_pct"] == 0.0
    assert abs(r["duration_delta_ms"]) <= 40 and r["ogg_decodes_cleanly"]


def test_radio_fixed_point_decoder_path_f(codec2, need_ffmpeg):
    r = harness.path_f(2)
    if "blocked" in r:
        pytest.skip(r["blocked"])
    for m, v in r["modes"].items():
        assert v["fx_decode_seconds"] == pytest.approx(2.0, abs=0.05)
        assert v["pcm_fx_vs_reference_decoder"]["lsd_db"] < 8.0
        assert -30 < v["levels_fx"]["rms_dbfs"] < -5


def test_fixtures_are_deterministic(tmp_path, need_ffmpeg):
    a = harness.make_fixtures(tmp_path / "a", (1, 5))
    b = harness.make_fixtures(tmp_path / "b", (1, 5))
    assert {k: v["pcm_sha256"] for k, v in a.items()} == {k: v["pcm_sha256"] for k, v in b.items()}
