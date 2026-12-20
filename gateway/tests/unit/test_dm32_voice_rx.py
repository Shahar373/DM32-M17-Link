# SPDX-License-Identifier: MIT
"""Path A (field DM32 voice -> Gateway DM32 -> KISS -> Pi -> Codec 2 -> OGG -> mock Telegram), host side.
SIMULATION / SYNTHETIC: real Codec 2, real ffmpeg, real ``Dm32VoiceRx`` and Gateway voice service; the serial link is not
exercised here (see test_dm32_voice_link.py). Nothing keys a transmitter, nothing reaches the real Telegram."""
from __future__ import annotations

import pytest
from dm32_voice_sim import FRAME_S, call_frames, measure, run_rx
from vgw_fakes import FakeRadio

from m17link import kiss as K
from m17link.client import RxLoss, RxLsf, RxStream
from m17link_vgw.audio import Codec
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.telegram.transport import MockTransport

pytestmark = pytest.mark.skipif(not Codec().available, reason="Codec 2 library not available")
pytest.importorskip("m17link_sdr.voice")


@pytest.fixture
def gw(make_cfg):
    api = MockTransport()
    g = Gateway(make_cfg("rx", voice={"engine": "dv"}, telegram={"enabled": True, "mode": "mock", "allowed_users": [1],
                                         "routes": [{"chat_id": 7, "station": "4X1ABC"}]}),
                telegram_transport=api, backend=FakeRadio())
    g.api = api
    assert g.voice.info()["engine"]["active"] == "dv"      # loss accounting is the dv engine's (the builtin path reports none)
    yield g
    g.db.close()


@pytest.mark.parametrize("mode", [3200, 1600])
@pytest.mark.parametrize("seconds", [1, 5, 15, 30, 60])
def test_complete_call_keeps_duration_source_destination_and_reports_no_loss(gw, seconds, mode):
    r = measure(seconds, mode, gw)
    assert r["delivered"] == 1 and r["codec_bytes"] == r["codec_bytes_expected"]
    assert abs(r["audio_s"] - seconds) <= 0.05 and r["has_ogg"]
    assert (r["frames_missing"], r["tail_unknown"], r["eos_seen"]) == (0, False, True)
    assert r["loss"]["measured_frames"] == 0 and r["loss"]["tail_unknown"] is False and r["loss"]["metadata_valid"]
    assert (r["src"], r["dst"]) == ("4X1ABC", "GW1TST")
    assert r["assembly_peak_kb"] < 400                          # 60 s = 1500 frames x 16 B plus bookkeeping


def test_missing_frames_keep_their_slots_and_are_counted_as_measured_loss(gw):
    codec, evs = call_frames(5, 3200)
    del evs[1 + 50:1 + 55]                                      # frames 50..54 never arrive (5 x 40 ms)
    _, out = run_rx(evs)
    f = out[0]
    assert f.voice_rx["frames_missing"] == 5 and f.voice_rx["eos_seen"] and not f.voice_rx["tail_unknown"]
    assert len(f.voice_frames) == len(codec)                    # timing is kept: the gap is filled, not squeezed out
    v = gw.voice.inbound(f)
    assert abs(v["duration_s"] - 5.0) <= 0.05 and v["loss"]["measured_frames"] == 5


def test_duplicates_and_late_frames_are_counted_not_doubled():
    codec, evs = call_frames(2, 3200)
    evs.insert(11, evs[10])                                      # a repeated frame
    evs[20], evs[21] = evs[21], evs[20]                          # two frames swapped
    _, out = run_rx(evs)
    r = out[0].voice_rx
    assert r["duplicates"] == 1 and r["out_of_order"] >= 1 and r["frames_missing"] == 0
    assert out[0].voice_frames == codec                          # the audio is exactly the sent audio


def test_a_frame_that_fails_the_link_crc_is_untrusted_never_played():
    codec, evs = call_frames(2, 3200)
    sf = evs[10].frame
    raw = bytearray(sf.pack())
    raw[-1] ^= 0xFF                                              # corrupt the CRC byte on the cable
    evs[10] = RxStream(K.StreamFrame.parse(bytes(raw)))
    rx, out = run_rx(evs)
    r = out[0].voice_rx
    assert r["frames_untrusted"] == 1 and rx.counters["frames_bad_crc"] == 1 and len(out[0].voice_frames) == len(codec)


def test_interrupted_call_loss_frame_delivers_once_with_unknown_tail():
    codec, evs = call_frames(4, 3200)
    rx, out = run_rx(evs[:60] + [RxLoss()])                      # signal lost before EOS
    r = out[0].voice_rx
    assert len(out) == 1 and r["tail_unknown"] is True and r["eos_seen"] is False and r["end_reason"] == "loss"
    rx.poll()
    assert len(out) == 1                                         # nothing more to deliver


def test_missing_eos_is_closed_by_idle_once_and_marked_tail_unknown():
    codec, evs = call_frames(4, 3200)
    clk_rx, out = run_rx(evs[:60], idle_poll_s=0.5)
    assert out == []                                             # 0.5 s is still inside a normal gap
    clk_rx.clock.t += 0.6
    clk_rx.poll()
    clk_rx.poll()
    assert len(out) == 1 and out[0].voice_rx["end_reason"] == "idle" and out[0].voice_rx["tail_unknown"] is True


def test_consecutive_calls_are_separate_with_distinct_ids_and_reach_telegram_once_each(gw):
    import asyncio
    _, outs = run_rx([e for i in range(3) for e in call_frames(2, 3200, seed=i + 1)[1]])    # one receiver, three calls
    assert len({f.raw_id for f in outs}) == 3
    for f in outs:
        assert gw.voice.inbound(f) is not None
    assert gw.voice.inbound(outs[0]) is None                     # the same stream delivered twice: one voice message
    assert len(gw.voice.list(direction="in")) == 3

    async def flush():
        for _ in range(6):
            if not await gw.telegram.flush():
                break
    asyncio.run(flush())
    assert len(gw.api.to(7, "sendVoice")) == 3


def test_a_new_lsf_closes_the_unfinished_stream_and_starts_another():
    _, a = call_frames(3, 3200)
    _, b = call_frames(2, 3200, src="4X5DEF")
    _, out = run_rx(a[:40] + b)
    assert [f.src for f in out] == ["4X1ABC", "4X5DEF"] and out[0].voice_rx["end_reason"] == "new_lsf"
    assert out[0].voice_rx["tail_unknown"] and not out[1].voice_rx["tail_unknown"]


def test_a_stream_beyond_125_s_is_bounded_and_the_next_call_is_fine():
    codec, evs = call_frames(130, 3200)
    rx, out = run_rx(evs)
    assert len(out) == 1 and out[0].voice_rx["end_reason"] == "max_duration" and out[0].voice_rx["tail_unknown"]
    assert len(out[0].voice_frames) == 3125 * 16 and rx.counters["frames_beyond_bound"] > 0 and rx.cur is None
    _, out2 = run_rx(call_frames(2, 3200)[1])
    assert len(out2) == 1


def test_cable_disconnect_delivers_incomplete_and_a_resumed_tail_without_lsf_is_not_resurrected():
    codec, evs = call_frames(4, 3200)
    rx, out = run_rx(evs[:50])
    rx.abort("disconnect")
    assert len(out) == 1 and out[0].voice_rx["end_reason"] == "disconnect" and out[0].voice_rx["tail_unknown"]
    for ev in evs[50:]:
        rx.feed(ev)                                              # the radio's tail arrives after the reconnect
    assert len(out) == 1 and rx.counters["frames_without_lsf"] == len(evs) - 50


def test_data_only_and_short_fragments_are_not_voice():
    from m17link.bearer import make_lsf
    rx, out = run_rx([RxLsf(make_lsf("GW1TST", "4X1ABC", stream=True, data_type=1))])
    assert out == [] and rx.counters["non_voice_ignored"] == 1
    _, evs = call_frames(0.08, 3200)                             # 2 frames: a key click
    rx, out = run_rx(evs)
    assert out == [] and rx.counters["fragments_dropped"] == 1


def test_a_long_call_without_eos_on_a_radio_without_session_hold_is_flagged_as_possibly_cut():
    _, evs = call_frames(31, 3200)
    clkrx, out = run_rx(evs[:-1], idle_poll_s=1.2)               # the radio stopped forwarding at its 30 s session limit
    assert out and out[0].voice_rx["session_limit_suspected"] is True and out[0].voice_rx["tail_unknown"]
    clkrx2, out2 = run_rx(evs)                                   # a complete call is never flagged
    assert "session_limit_suspected" not in out2[0].voice_rx


def test_memory_stays_bounded_for_a_never_ending_stream():
    import tracemalloc
    _, evs = call_frames(10, 3200)
    tracemalloc.start()
    from dm32_voice_sim import Clock
    from m17link_vgw.radio.dm32.voice_rx import Dm32VoiceRx
    clk, out = Clock(), []
    rx = Dm32VoiceRx(out.append, clock=clk, wall=clk)
    rx.feed(evs[0])
    for i in range(20000):                                       # 800 s of frames, never an EOS
        clk.t += FRAME_S
        rx.feed(evs[1 + i % 200] if False else RxStream(K.StreamFrame(K.lich_chunk(evs[0].lsf, i % 6), i % 6, i & 0x7FFF, False, bytes(16))))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 1_000_000 and len(out) == 1 and out[0].voice_rx["end_reason"] == "max_duration"


@pytest.mark.parametrize("engine", ["builtin", "dv"])
def test_loss_is_reported_for_both_engines_measured_inferred_and_unknown_tail(make_cfg, engine):
    g = Gateway(make_cfg("eng", voice={"engine": engine}), backend=FakeRadio())
    try:
        codec, evs = call_frames(5, 3200)
        del evs[1 + 50:1 + 55]                                   # 5 frames missing
        _, out = run_rx(evs[:100] + [RxLoss()])                   # and the call is cut: no EOS
        v = g.voice.inbound(out[0])
        assert v["evidence"]["engine"]["name"] == engine
        assert v["loss"]["measured_frames"] == 5 and v["loss"]["tail_unknown"] is True and v["loss"]["metadata_valid"]
        assert isinstance(v["loss"]["inferred_frames"], int)     # builtin: 0 (it cannot infer); dv: what the decoder guessed
    finally:
        g.db.close()
