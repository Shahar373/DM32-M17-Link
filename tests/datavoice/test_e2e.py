"""Offline end-to-end voice chains and the impairment matrix (SYNTHETIC IQ; no RF, no Telegram, no hardware).
Thresholds are the measured behaviour with margin; the known failing case is asserted as a limitation, not hidden."""
import numpy as np
import pytest

from m17link_dv import audio, bridge, e2e
from m17link_dv.dataonly import f7
from m17link import vdata


@pytest.fixture(scope="module")
def clip():
    return e2e.clip_payloads(4.0, 3200)       # 100 frames


def _imp(**kw):
    from m17link_sdr import channel
    return channel.Impairments(cnr_db=kw.pop("cnr_db", 25.0), **kw)


# ---- chains ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", [3200, 1600])
def test_telegram_ogg_to_decoded_audio(need_ffmpeg, codec2, mode):
    r = e2e.telegram_to_decoded(2.0, mode, 25.0)
    assert r["exact"] == r["sent"] and r["wrong"] == 0 and r["eos"]
    assert abs(r["decoded_seconds"] - 0.040 * r["sent"]) < 1e-6


@pytest.mark.parametrize("mode", [3200, 1600])
def test_ptt_to_telegram_ogg(need_ffmpeg, codec2, mode):
    r = e2e.ptt_to_telegram(2.0, mode, 25.0)
    assert r["exact"] == r["sent"] and r["ogg_decodes"] and r["duration_error_ms"] == 0
    assert r["stored_voice_bytes_on_dm32"] == 0 and r["dm32_peak_buffer_bytes"] <= 64   # bounded, nothing stored


def test_simdm32_refuses_audio_while_not_keyed(codec2):
    dm = e2e.SimDM32()
    with pytest.raises(AssertionError):
        dm.mic(np.zeros(320, "<i2"))


# ---- impairments ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("cfo", [-5000.0, -500.0, 1500.0, 5000.0])
def test_frequency_offset(clip, codec2, cfo):
    r = e2e.impaired(clip, 3200, _imp(cfo_hz=cfo))
    assert r["exact"] == r["sent"] and r["wrong"] == 0


@pytest.mark.parametrize("ppm", [5.0, 20.0])
def test_sample_rate_offset(clip, codec2, ppm):
    r = e2e.impaired(clip, 3200, _imp(sro_ppm=ppm))
    assert r["exact"] == r["sent"]


@pytest.mark.parametrize("mp", [[(20e-6, 0.5 + 0j)], [(100e-6, 0.5 + 0j)]])
def test_multipath_within_symbol_scale(clip, codec2, mp):
    r = e2e.impaired(clip, 3200, _imp(multipath=mp))
    assert r["exact"] >= r["sent"] - 1 and r["wrong"] == 0


def _mp(clip, delay_us, amp, phase_deg, cnr=35.0):
    import cmath
    import math
    return e2e.impaired(clip, 3200, _imp(cnr_db=cnr, multipath=[(delay_us * 1e-6, amp * cmath.exp(1j * math.radians(phase_deg)))]))


def test_multipath_200us_is_phase_dependent_isi_not_noise(clip, codec2):
    """KNOWN_ISSUES 14, diagnosed (SYNTHETIC): a 200 us echo (0.96 symbol at 4800 sym/s) at 0.7 amplitude is inter-symbol
    interference that the receiver has no equaliser for. It depends on the echo PHASE (135 deg: perfect; 0 deg: nothing is
    decoded) and not on noise (45 dB CNR is no better than 30 dB). 0.3 amplitude keeps at least 88 % of the frames at every delay tried."""
    c = clip[:50]
    good, bad = _mp(c, 200, 0.7, 135), _mp(c, 200, 0.7, 0)
    assert good["exact"] == good["sent"] and bad["exact"] < bad["sent"] // 2
    assert _mp(c, 200, 0.7, 0, cnr=45.0)["exact"] < bad["sent"] // 2            # more CNR does not help
    for d in (50, 150, 200, 300, 416):
        assert _mp(c, d, 0.3, 0)["exact"] >= 0.88 * bad["sent"]


def test_multipath_map_is_the_stored_data(codec2):
    """The stored map (data/multipath_map.json) is the evidence behind KNOWN_ISSUES 14."""
    import json
    import pathlib
    rows = json.loads((pathlib.Path(__file__).resolve().parents[2] / "docs/data-only-voice/data/multipath_map.json")
                      .read_text())["rows"]
    assert all(r["exact"] >= 0.88 * r["sent"] for r in rows if r["amp"] <= 0.3)
    assert all(r["exact"] >= 0.6 * r["sent"] for r in rows if r["amp"] <= 0.5)
    assert any(r["exact"] < r["sent"] // 2 for r in rows if r["amp"] == 0.7)     # the failing region is real
    assert sum(r["wrong"] for r in rows) <= 1                                    # 1 wrong frame in 4800 (no frame CRC)


@pytest.mark.parametrize("fd", [20.0, 100.0])
def test_fading(clip, codec2, fd):
    r = e2e.impaired(clip, 3200, _imp(fading_hz=fd))
    assert r["exact"] >= r["sent"] - 2 and r["wrong"] == 0


@pytest.mark.parametrize("dur,min_exact", [(0.04, 97), (0.12, 94), (0.3, 88)])
def test_burst_loss_keeps_slot_timing(clip, codec2, need_ffmpeg, dur, min_exact):
    sent = e2e.sent_payloads(clip, 3200)
    z = e2e.burst_iq(clip, 3200)
    from m17link_sdr import channel
    z = np.concatenate([np.zeros(int(0.2 * e2e.RATE), np.complex64), z])
    z = channel.apply(z, e2e.RATE, channel.Impairments(cnr_db=25.0, dropouts=[(1.0, dur)]), seed=1, signal_power=0.09)
    streams = e2e.receive(z, None)
    r = e2e.RxResult(streams, sent).score()
    assert r["exact"] >= min_exact and r["wrong"] == 0
    s = e2e.RxResult(streams, sent).best
    call = bridge.to_telegram(sorted(s.frames.items()), 3200)
    # lost slots are concealed, so the audio is no shorter than what the receiver spanned
    assert call.seconds >= 0.040 * (r["exact"] - 1)


def test_interrupted_transmission_no_eot(clip, codec2, need_ffmpeg):
    z = e2e.receive(e2e.burst_iq(clip, 3200), _imp(truncate_s=2.2))
    assert len(z) == 1 and not z[0].eos_seen
    assert 40 <= len(z[0].frames) <= 60          # measured 48; the part that was on the air is still usable
    call = bridge.to_telegram(sorted(z[0].frames.items()), 3200)
    assert call.seconds >= 1.5


def test_noiseless_gap_is_a_documented_limitation_of_the_floor_estimator(codec2):
    """Digital-zero gaps (no noise at all) defeat the passband floor estimator of PR #34 for some gap lengths: the second
    call comes out untrusted. Real receivers always have noise. No wrong frame, and the first call is intact."""
    for gap in (0.3, 0.6):
        r = e2e.turnaround(gap, 1.0, cnr_db=None)
        assert r["frames_per_stream"][0] == 25 and all(n in (0, 17, 25) for n in r["frames_per_stream"])


def test_one_second_dropout_splits_into_two_streams(clip, codec2):
    from m17link_sdr import channel
    z = np.concatenate([np.zeros(int(0.2 * e2e.RATE), np.complex64), e2e.burst_iq(clip, 3200)])
    z = channel.apply(z, e2e.RATE, channel.Impairments(cnr_db=25.0, dropouts=[(1.0, 1.0)]), seed=1, signal_power=0.09)
    r = e2e.RxResult(e2e.receive(z, None), e2e.sent_payloads(clip, 3200)).score()
    assert r["wrong"] == 0 and r["exact"] < r["sent"]


# ---- missing / duplicated / reordered frames at the gateway ---------------------------------------------------
def test_missing_duplicated_reordered_frames(clip, codec2, need_ffmpeg):
    pairs = list(enumerate(clip))
    pairs = pairs[:20] + [pairs[19]] + pairs[20:40] + [pairs[41], pairs[40]] + pairs[42:60] + pairs[64:]   # dup, swap, gap
    call = bridge.to_telegram(pairs, 3200)
    assert call.stats["duplicates"] >= 1 and call.stats["lost"] >= 4
    assert abs(call.seconds - 0.040 * len(clip)) < 0.2     # timing kept by frame number
    assert len(audio.decode_to_pcm(call.ogg)) > 0


# ---- half-duplex turnaround --------------------------------------------------------------------------------------
@pytest.mark.parametrize("gap", [0.02, 0.1, 0.3, 1.0])
def test_turnaround_two_calls_stay_two_calls(codec2, gap):
    r = e2e.turnaround(gap, 1.0)
    assert r["streams"] == 2 and r["frames_per_stream"] == [25, 25]


# ---- DATA ONLY reliability vs the PR #40 contract (RELIABLE_MESSAGING.md 1.0) -----------------------------------
ME, PEER = 0xA1, 0xB2


def _run(**kw):
    rx = kw.pop("rx", None) or f7.Receiver(PEER)
    link = f7.Link(**{k: kw.pop(k) for k in ("p_data", "p_ack", "busy", "seed") if k in kw})
    return f7.run(kw.pop("text", "hello"), kw.pop("msg_id", 9), kw.pop("mode", f7.VD_ACK), rx, link, src=ME, **kw), rx


def test_contract_clean_one_transmission_no_ptt_delay():
    rep, rx = _run()
    assert (rep.state, rep.transmissions, rep.displayed) == (f7.DELIVERED, 1, 1)
    assert 400 <= rep.finished_ms <= 700                       # the receiver's turnaround, not a 6 s wait


def test_contract_lost_ack_retries_same_id_and_shows_once():
    rep, rx = _run(p_ack=1.0)
    assert rep.state == f7.UNKNOWN and rep.transmissions == f7.MAX_TRIES and rep.displayed == 1
    assert rep.acks_sent == f7.MAX_TRIES                     # re-acknowledged once per copy, never shown twice
    assert [t for t, e in rep.timeline if e.startswith("tx")] == [0, 6000, 18000]      # 6 s, then 12 s windows


def test_contract_duplicate_is_acked_with_result_1():
    rx = f7.Receiver(PEER)
    raw = vdata.Message.text("x", id=3, ack=True, dst=PEER).encode()
    a1, _, _ = rx.rx(raw, ME, 0)
    a2, _, _ = rx.rx(raw, ME, 5000)
    assert vdata.decode(a1).as_ack() == (3, vdata.ACK_OK) and vdata.decode(a2).as_ack() == (3, vdata.ACK_DUP)
    assert rx.displayed == ["x"]


def test_contract_late_ack_after_unknown_turns_delivered_and_nothing_resent():
    rep, rx = _run(late_ack_ms=30_000)
    assert rep.state == f7.DELIVERED and rep.transmissions <= f7.MAX_TRIES and rep.displayed == 1
    rep2, _ = _run(p_ack=1.0)
    assert rep2.transmissions == f7.MAX_TRIES                 # UNKNOWN never resends by itself


@pytest.mark.parametrize("seed", range(30))
def test_contract_lossy_is_bounded_and_exactly_once(seed):
    rep, rx = _run(p_data=0.4, p_ack=0.4, seed=seed)
    assert rep.transmissions <= f7.MAX_TRIES and rep.displayed <= 1
    assert rep.state in (f7.DELIVERED, f7.UNKNOWN) and (rep.state != f7.DELIVERED or rep.displayed == 1)
    assert rep.acks_sent <= rep.transmissions


def test_contract_broadcast_and_plain_sms_never_acked_or_retried():
    rx = f7.Receiver(PEER)
    bc = vdata.Message.text("all", id=4, ack=True).encode()        # ACKREQ on a broadcast (no DST): shown, never acked
    assert rx.rx(bc, ME, 0) is None and rx.displayed == ["all"]
    rep, _ = _run(mode=f7.NONE, p_data=1.0)
    assert (rep.state, rep.transmissions) == (f7.SENT, 1)


def test_contract_message_for_someone_else_is_ignored():
    rx = f7.Receiver(PEER)
    assert rx.rx(vdata.Message.text("no", id=5, ack=True, dst=0xC3).encode(), ME, 0) is None and rx.displayed == []


def test_contract_receipts_off_ends_unknown_after_three():
    rep, _ = _run(rx=f7.Receiver(PEER, send_receipts=False))
    assert (rep.state, rep.transmissions, rep.displayed) == (f7.UNKNOWN, 3, 1)


def test_contract_busy_channel_is_a_deferral_not_an_attempt():
    rep, _ = _run(busy=[(0, 7000)])
    assert rep.state == f7.DELIVERED and rep.transmissions == 1 and rep.deferrals >= 3
    rep, _ = _run(busy=[(0, 10**9)])
    assert rep.state == f7.EXPIRED and rep.transmissions == 0 and rep.deferrals <= f7.MAX_DEFERS + 1


def test_contract_radio_refusal_does_not_consume_a_try():
    rep, _ = _run(radio_refusals=5, p_ack=1.0)
    assert rep.transmissions == f7.MAX_TRIES                  # the 5 refusals were deferrals; tries are on-air copies only


def test_contract_rejected_is_never_retried():
    class Rej(f7.Receiver):
        def rx(self, raw, src, now):
            m = vdata.decode(raw)
            return vdata.Message.ack(m.id, vdata.ACK_REJECT, id=1, dst=src).encode(), now + 400, src
    rep, _ = _run(rx=Rej(PEER))
    assert rep.state == f7.REJECTED and rep.transmissions == 1


def test_contract_restarted_sender_reusing_id_with_a_different_text_is_shown():
    rx = f7.Receiver(PEER)
    f7.run("first", 1, f7.VD_ACK, rx, f7.Link(), src=ME)
    f7.run("second", 1, f7.VD_ACK, rx, f7.Link(), src=ME, owner=f7.Owner())      # new CRC: not a repeat
    assert rx.displayed == ["first", "second"]


def test_contract_filter_not_flushed_by_reports():
    rx = f7.Receiver(PEER)
    rx.rx(vdata.Message.text("keep", id=1, ack=True, dst=PEER).encode(), ME, 0)
    for i in range(40):
        rx.rx(vdata.Message.location(32.0, 34.8, id=100 + i).encode(), ME, 1000 * i)
    a, _, _ = rx.rx(vdata.Message.text("keep", id=1, ack=True, dst=PEER).encode(), ME, 50_000)
    assert vdata.decode(a).as_ack()[1] == vdata.ACK_DUP and rx.displayed == ["keep"]


def test_one_owner_per_message():
    o = f7.Owner()
    o.claim((ME, 7), f7.VD_ACK)
    with pytest.raises(RuntimeError):
        o.claim((ME, 7), f7.APL_ACK)
    with pytest.raises(ValueError):
        f7.run("x", 8, f7.APL_ACK, f7.Receiver(PEER), f7.Link(), src=ME)
