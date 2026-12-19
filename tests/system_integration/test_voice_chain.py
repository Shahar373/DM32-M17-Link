"""Bidirectional voice over the composite tree: Telegram OGG -> Gateway VoiceService -> Gateway modulator (SDR IQ) ->
receiver; simulated DM32 PTT -> IQ -> Gateway demodulator (SDR modem receiver) -> VoiceService -> OGG.
REAL: Gateway VoiceService + dv engine + M17Modulator/Demodulator, SDR modem receiver, Codec 2, ffmpeg/Opus.
DOUBLE: the DM32 transmitter (SimDM32: datavoice StreamEncoder, not firmware), the channel (synthetic), Telegram (OGG bytes).
Label: SYNTHETIC."""
import numpy as np
import pytest

from m17link_si import world
from m17link_si.world import OFF, RATE


@pytest.fixture
def gw(codec2, need_ffmpeg, tmp_path):
    from m17link_vgw.config import load
    from m17link_vgw.core.gateway import Gateway
    made = []

    def make(mode=3200):
        cfg = load(None, {"gateway": {"data_dir": str(tmp_path / f"g{mode}{len(made)}"), "callsign": "GW1TST",
                                      "latitude": 31.9, "longitude": 35.0}, "radio": {"min_tx_gap_s": 0.1},
                          "simulation": {"time_scale": 100.0}, "telegram": {"enabled": False},
                          "voice": {"engine": "dv", "codec_mode": mode}})
        g = Gateway(cfg)
        g.backend.auto_traffic = False
        made.append(g)
        return g
    yield make
    for g in made:
        if not g.running:
            g.db.close()


def wav(sec, seed=3):
    from m17link_vgw.audio import speech_like_pcm, wav_bytes
    return wav_bytes(speech_like_pcm(sec, seed=seed))


def stored(g, v):
    return open(g.db.one("SELECT c2_path FROM voice WHERE id=?", (v["id"],))["c2_path"], "rb").read()


def air(frames, mode, src="GW1TST", dst="4X1ABC"):
    from m17link_vgw.radio.modem import M17Modulator
    return M17Modulator(RATE, OFF).voice_iq(src, dst, frames, mode)


def hear(z, imp=None, seed=1, lead=0.2):
    from m17link_sdr import channel
    from m17link_vgw.radio.modem import M17Demodulator
    got = []
    dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True)
    pad = np.zeros(int(lead * RATE), np.complex64)
    z = np.concatenate([pad, z, pad])
    if imp is not None:
        z = channel.apply(z, RATE, imp, seed=seed, signal_power=0.09)
    for c in channel.chunks(z, "variable", seed=seed):
        dem.feed(c)
    dem.flush()
    return got, dem


def imp(**kw):
    from m17link_sdr import channel
    return channel.Impairments(cnr_db=kw.pop("cnr_db", 25.0), **kw)


def noisy_gap(sec, cnr=25.0, seed=7):
    """A real gap carries channel noise; a digital-zero gap defeats the PR #34 floor estimator (KNOWN_ISSUES 17)."""
    rng = np.random.default_rng(seed)
    n = int(sec * RATE)
    return (rng.normal(0, 0.3 * 10 ** (-cnr / 20), n) + 1j * rng.normal(0, 0.3 * 10 ** (-cnr / 20), n)).astype(np.complex64)


def ptt_frames(sec, mode, seed=1):
    """Simulated DM32 PTT: key up, mic, key down. Returns the over-the-air codec bytes (nothing stored on the handheld)."""
    from m17link_dv.e2e import SimDM32
    from m17link_dv.harness import fixture_pcm
    dm = SimDM32(mode)
    dm.key_up()
    dm.mic(fixture_pcm(sec, seed))
    pays = dm.key_down()
    assert dm.peak_buffer_bytes <= 64                      # bounded; no stored voice (product decision)
    return b"".join(p if mode == 3200 else p[:8] for p in pays), len(pays)


def need_g1_fix(g):
    """G-1 (Gateway voice_engine 1600 airtime) is verified independently here. The Gateway closed it in 0fa6d20 with exactly
    docs/data-only-voice/patches/gateway-voice-engine-1600.patch. Against an older Gateway tree these tests report XFAIL
    (the defect is named), so the suite stays usable on both."""
    if len(stored(g, g.voice.create("4X1ABC", wav(0.6, 9), origin="telegram"))) != 8 * 15:
        pytest.xfail("G-1 open in this Gateway tree: 1600 mode puts 2x the frames on air (owner: Gateway)")


# ---- Telegram -> Gateway -> IQ -> receiver ------------------------------------------------------------------------
def test_telegram_to_iq_to_receiver_3200_airtime(gw):
    g = gw(3200)
    v = g.voice.create("4X1ABC", wav(2.0), origin="telegram")
    fr = stored(g, v)
    assert len(fr) // 16 == 50                                           # 2.0 s / 40 ms
    heard, dem = hear(air(fr, 3200), imp(cfo_hz=3000.0))
    assert len(heard) == 1 and heard[0].voice_frames == fr
    r = g.voice.inbound(heard[0])
    assert r["state"] == "RECEIVED" and r["duration_s"] == pytest.approx(2.0, abs=0.1)
    iq_s = len(air(fr, 3200)) / RATE
    assert 2.0 <= iq_s <= 2.0 + 0.5                                      # airtime = payload + preamble/LSF/EOS


def test_telegram_to_iq_1600_airtime_g1_closed(gw):
    """Independent verification of the G-1 fix: 2 s of speech is 50 frames (2.0 s of voice airtime) on air, not 100, and
    the receiver gives back 2.0 s."""
    g = gw(1600)
    need_g1_fix(g)
    v = g.voice.create("4X1ABC", wav(2.0), origin="telegram")
    fr = stored(g, v)
    assert len(fr) == 8 * 50
    heard, dem = hear(air(fr, 1600))
    assert dem.voice_stats[-1]["frames_span"] == 50
    r = g.voice.inbound(heard[0])
    assert r["state"] == "RECEIVED" and r["duration_s"] == pytest.approx(2.0, abs=0.15)


def test_1600_and_3200_have_equal_voice_airtime(gw):
    """Same 2 s: 3200 sends 16 B per 40 ms frame, 1600 sends 8 B codec per frame; both are 50 frames, so equal voice airtime."""
    g32, g16 = gw(3200), gw(1600)
    need_g1_fix(g16)
    f32 = stored(g32, g32.voice.create("4X1ABC", wav(2.0), origin="telegram"))
    f16 = stored(g16, g16.voice.create("4X1ABC", wav(2.0), origin="telegram"))
    assert len(f32) // 16 == len(f16) // 8 == 50
    _, d32 = hear(air(f32, 3200))
    _, d16 = hear(air(f16, 1600))
    assert d32.voice_stats[-1]["frames_span"] == d16.voice_stats[-1]["frames_span"] == 50


# ---- DM32 PTT -> IQ -> Gateway -> OGG --------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", [3200, 1600])
def test_ptt_to_iq_to_gateway_to_ogg(gw, mode):
    g = gw(mode)
    if mode == 1600:
        need_g1_fix(g)                                      # inbound half: a 2.0 s call used to reach Telegram as 1.0 s
    codec, nframes = ptt_frames(2.0, mode)
    heard, dem = hear(air(codec, mode, "4X1ABC", "GW1TST"), imp())
    assert len(heard) == 1
    r = g.voice.inbound(heard[0])
    assert r["state"] == "RECEIVED"
    assert r["duration_s"] == pytest.approx(0.040 * nframes, abs=0.15)  # duration == frames x 40 ms, whatever the codec mode
    assert g.voice.audio(r["id"])[0][:4] == b"OggS"


# ---- half duplex, consecutive, interrupted, lost, duplicated ---------------------------------------------------------
def test_half_duplex_turnaround_own_tx_not_heard_reply_heard_once(gw):
    from m17link_sdr import channel
    from m17link_vgw.radio.modem import M17Demodulator
    g = gw(3200)
    out = stored(g, g.voice.create("4X1ABC", wav(1.5, 1), origin="telegram"))
    back, _ = ptt_frames(1.5, 3200, seed=2)
    z_own = air(out, 3200)
    z_rep = air(back, 3200, "4X1ABC", "GW1TST")
    got = []
    dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True)
    seq = np.concatenate([noisy_gap(0.2), noisy_gap(0.4), z_rep, noisy_gap(0.3)])
    seq = channel.apply(seq, RATE, imp(), seed=1, signal_power=0.09)
    dem.blank(len(z_own))
    for c in channel.chunks(seq, "variable", seed=1):
        dem.feed(c)
    dem.flush()
    assert [f.src for f in got] == ["4X1ABC"] and got[0].voice_frames == back


@pytest.mark.parametrize("gap", [0.3, 0.6, 1.0])
def test_consecutive_calls_are_separate_streams(gw, gap):
    a, _ = ptt_frames(1.2, 3200, 1)
    b, _ = ptt_frames(1.2, 3200, 2)
    z = np.concatenate([air(a, 3200, "4X1ABC", "GW1TST"), noisy_gap(gap), air(b, 3200, "4X9XYZ", "GW1TST")])
    heard, _ = hear(z, imp())
    assert [f.voice_frames for f in heard] == [a, b]
    g = gw(3200)
    assert [g.voice.inbound(f)["state"] for f in heard] == ["RECEIVED", "RECEIVED"]


def test_interrupted_call_is_delivered_short_and_marked_not_complete(gw):
    """The transmitter vanishes mid-call (no EOS). The receiver must close the call by timeout, deliver what it has and
    never invent the missing seconds."""
    g = gw(3200)
    codec, n = ptt_frames(3.0, 3200)
    z = air(codec, 3200, "4X1ABC", "GW1TST")
    cut = z[: int(len(z) * 0.55)]
    heard, _ = hear(cut, imp(), lead=0.2)
    assert len(heard) == 1
    r = g.voice.inbound(heard[0])
    assert r["state"] == "RECEIVED" and r["duration_s"] < 0.040 * n - 0.5
    assert r["duration_s"] > 0.5


def test_lost_frames_keep_duration_and_the_receiver_counts_them(gw):
    g = gw(3200)
    codec, n = ptt_frames(3.0, 3200)
    heard, dem = hear(air(codec, 3200, "4X1ABC", "GW1TST"), imp(dropouts=[(1.0, 0.12)]))
    assert len(heard) == 1
    st = dem.voice_stats[-1]
    assert st["frames_missing"] == 3 and st["frames_ok"] == n - 3 and st["frames_untrusted"] == 0   # SDR receiver counts
    r = g.voice.inbound(heard[0])
    assert r["duration_s"] == pytest.approx(0.040 * n, abs=0.3)          # concealed in place, timing kept


@pytest.mark.xfail(strict=True, reason="DEFECT G-3 (owner: Gateway, radio/modem.py + core/voice.py): the receiver knows "
                                       "frames_missing=3 but the voice record says stats.lost=0, so loss is invisible")
def test_lost_frames_are_visible_in_the_gateway_voice_record(gw):
    g = gw(3200)
    codec, n = ptt_frames(3.0, 3200)
    heard, _ = hear(air(codec, 3200, "4X1ABC", "GW1TST"), imp(dropouts=[(1.0, 0.12)]))
    assert g.voice.inbound(heard[0])["evidence"]["engine"]["stats"]["lost"] >= 1


def test_replayed_burst_is_two_calls_not_one_merged_call(gw):
    """A repeater/echo replays the same burst. VoiceService must not merge them or lose either: two RECEIVED records."""
    codec, _ = ptt_frames(1.0, 3200)
    z = air(codec, 3200, "4X1ABC", "GW1TST")
    heard, _ = hear(np.concatenate([z, noisy_gap(0.5), z]), imp())
    assert len(heard) == 2 and heard[0].voice_frames == heard[1].voice_frames == codec
