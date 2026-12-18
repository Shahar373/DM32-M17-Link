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


def test_multipath_200us_is_a_documented_limitation(clip, codec2):
    """Measured: a 200 us echo at 0.7 amplitude prevents any stream from being decoded. Asserted so a change is noticed."""
    r = e2e.impaired(clip, 3200, _imp(multipath=[(200e-6, 0.7 + 0j)]))
    assert r["wrong"] == 0                       # whatever happens, no wrong frame is delivered
    assert r["exact"] < r["sent"] // 2           # KNOWN LIMITATION (see KNOWN_ISSUES)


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


# ---- DATA ONLY reliability vs the F7 contract ------------------------------------------------------------------
def test_f7_clean_one_transmission():
    rep = f7.send_text("hi", 5, f7.VD_ACK, f7.F7Radio())
    assert (rep.transmissions, rep.delivered, rep.displayed_once) == (1, True, True)


@pytest.mark.parametrize("seed", range(20))
def test_f7_lossy_is_exactly_once_and_bounded(seed):
    r = f7.F7Radio()
    rep = f7.send_text("hello", 9, f7.VD_ACK, r, p_data=0.4, p_ack=0.4, max_attempts=4, seed=seed)
    assert rep.transmissions <= 4
    assert r.displayed.count("hello") <= 1                       # a lost ack never shows the text twice
    if rep.delivered:
        assert rep.displayed_once


def test_f7_duplicate_gets_result_1_and_no_second_display():
    r = f7.F7Radio()
    raw = vdata.Message.text("x", id=3, ack=True).encode()
    a1, _ = r.rx(raw, 1)
    a2, _ = r.rx(raw, 1)
    assert vdata.decode(a1).as_ack() == (3, vdata.ACK_OK) and vdata.decode(a2).as_ack() == (3, vdata.ACK_DUP)
    assert r.displayed == ["x"]


def test_no_retry_without_ack_mechanism():
    r = f7.F7Radio()
    rep = f7.send_text("sms", 1, f7.NONE, r, p_data=1.0, max_attempts=9)
    assert rep.transmissions == 1 and not rep.delivered and rep.final == "SENT_UNCONFIRMED"


def test_receipts_off_gives_up_bounded_never_claims_delivery():
    rep = f7.send_text("a", 2, f7.VD_ACK, f7.F7Radio(send_receipts=False), max_attempts=3)
    assert rep.transmissions == 3 and not rep.delivered and rep.final == "GAVE_UP" and rep.displayed_once


def test_one_owner_per_message():
    o = f7.Owner()
    o.claim(7, f7.VD_ACK)
    with pytest.raises(RuntimeError):
        o.claim(7, f7.APL_ACK)
    with pytest.raises(ValueError):
        f7.send_text("x", 8, f7.APL_ACK, f7.F7Radio())
