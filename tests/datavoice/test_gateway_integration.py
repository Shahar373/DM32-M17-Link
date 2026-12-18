"""Integration with the ACTUAL Gateway (PR #23, `gateway/vgw/m17link_vgw`): `VoiceService` with `voice.engine = "dv"`,
`M17Modulator` / `M17Demodulator` (the Gateway's own radio adapter) and synthetic IQ. SYNTHETIC / SIMULATION: no radio,
no RF, no Telegram, nothing stored on a handheld.

Needs a checkout of the Gateway tree: set DV_GATEWAY_TREE=/path/to/checkout (any checkout that has `gateway/vgw`). CI
checks out `feature/gateway` for this. Without it every test here is skipped (and says so).

Defects that exist TODAY in the Gateway tree are asserted as `xfail(strict=True)`: the day the Gateway fixes one, the
test XPASSes, strict mode fails the run, and the marker must be removed. Nothing here edits the Gateway tree.
"""
import os
import sys
import time

import numpy as np
import pytest

TREE = os.environ.get("DV_GATEWAY_TREE", "")
VGW = os.path.join(TREE, "gateway", "vgw")
pytestmark = pytest.mark.skipif(not os.path.isdir(os.path.join(VGW, "m17link_vgw")),
                                reason="DV_GATEWAY_TREE does not point to a checkout with gateway/vgw (PR #23)")
RATE, OFF = 250_000.0, 50_000.0


@pytest.fixture(scope="module")
def vgw(codec2, need_ffmpeg):
    sys.path.insert(0, VGW)
    import m17link_vgw  # noqa: F401
    return True


@pytest.fixture
def gw(vgw, tmp_path):
    from m17link_vgw.config import load
    from m17link_vgw.core.gateway import Gateway

    def make(mode=3200, **extra):
        cfg = load(None, {"gateway": {"data_dir": str(tmp_path / f"gw{mode}"), "callsign": "GW1TST",
                                      "latitude": 31.9, "longitude": 35.0},
                          "radio": {"min_tx_gap_s": 0.1}, "simulation": {"time_scale": 100.0},
                          "telegram": {"enabled": False}, "voice": {"engine": "dv", "codec_mode": mode, **extra}})
        g = Gateway(cfg)
        g.backend.auto_traffic = False
        return g
    made = []

    def f(*a, **k):
        g = make(*a, **k)
        made.append(g)
        return g
    yield f
    for g in made:
        if not g.running:
            g.db.close()


def _wav(sec, seed=3):
    from m17link_vgw.audio import speech_like_pcm, wav_bytes
    return wav_bytes(speech_like_pcm(sec, seed=seed))


def _stored(g, v):
    return open(g.db.one("SELECT c2_path FROM voice WHERE id=?", (v["id"],))["c2_path"], "rb").read()


def _air(frames, mode, src="GW1TST", dst="4X1ABC"):
    from m17link_vgw.radio.modem import M17Modulator
    return M17Modulator(RATE, OFF).voice_iq(src, dst, frames, mode)


def _hear(z, imp=None, seed=1, lead=0.2, receiver="modem"):
    """Gateway's own demodulator; returns (RxFrames, demodulator)."""
    from m17link_sdr import channel
    from m17link_vgw.radio.modem import M17Demodulator
    got = []
    dem = M17Demodulator(RATE, OFF, got.append, receiver=receiver, simulated=True)
    pad = np.zeros(int(lead * RATE), np.complex64)
    z = np.concatenate([pad, z, pad])
    if imp is not None:
        z = channel.apply(z, RATE, imp, seed=seed, signal_power=0.09)
    for c in channel.chunks(z, "variable", seed=seed):
        dem.feed(c)
    dem.flush()
    return got, dem


def _imp(**kw):
    from m17link_sdr import channel
    return channel.Impairments(cnr_db=kw.pop("cnr_db", 25.0), **kw)


def test_engine_is_the_dv_engine(gw):
    i = gw().voice.info()["engine"]
    assert (i["requested"], i["active"], i["note"]) == ("dv", "dv", "")


def test_telegram_to_radio_to_iq_to_gateway_3200(gw):
    """Telegram voice -> VoiceService.create -> stored codec frames -> Gateway modulator -> impaired IQ -> Gateway
    demodulator (modem receiver) -> VoiceService.inbound -> OGG for Telegram."""
    g = gw(3200)
    v = g.voice.create("4X1ABC", _wav(2.0), origin="telegram")
    assert v["state"] == "QUEUED"
    frames = _stored(g, v)
    heard, dem = _hear(_air(frames, 3200), _imp(cfo_hz=3000.0))
    assert len(heard) == 1 and heard[0].voice_frames == frames          # every byte survived the air
    r = g.voice.inbound(heard[0])
    assert r["state"] == "RECEIVED" and r["duration_s"] == pytest.approx(2.0, abs=0.1)
    assert r["evidence"]["engine"]["stats"]["lost"] == 0
    assert g.voice.audio(r["id"])[0][:4] == b"OggS"


def test_burst_loss_keeps_timing_through_the_gateway_adapter(gw):
    g = gw(3200)
    v = g.voice.create("4X1ABC", _wav(3.0), origin="telegram")
    heard, _ = _hear(_air(_stored(g, v), 3200), _imp(dropouts=[(1.0, 0.12)]))
    assert len(heard) == 1
    r = g.voice.inbound(heard[0])
    assert r["state"] == "RECEIVED" and r["duration_s"] == pytest.approx(3.0, abs=0.3)    # slots concealed, not dropped


def test_half_duplex_own_transmission_is_not_heard_and_the_reply_is(gw):
    """The Gateway transmits (its receiver is blanked, `blank(n)`), then the handheld answers after a turnaround gap."""
    from m17link_sdr import channel
    from m17link_vgw.radio.modem import M17Demodulator
    g = gw(3200)
    out = _stored(g, g.voice.create("4X1ABC", _wav(1.5, 1), origin="telegram"))
    back = _stored(g, g.voice.create("4X1ABC", _wav(1.5, 2), origin="telegram"))
    z_own, z_reply = _air(out, 3200), _air(back, 3200, src="4X1ABC", dst="GW1TST")
    got = []
    dem = M17Demodulator(RATE, OFF, got.append, receiver="modem", simulated=True)
    gap = np.zeros(int(0.4 * RATE), np.complex64)                        # turnaround
    seq = np.concatenate([np.zeros(int(0.2 * RATE), np.complex64), gap, z_reply, gap])
    seq = channel.apply(seq, RATE, _imp(), seed=1, signal_power=0.09)
    dem.blank(len(z_own))                                                # own TX: receiver gets silence, hears nothing
    for c in channel.chunks(seq, "variable", seed=1):
        dem.feed(c)
    dem.flush()
    assert [f.src for f in got] == ["4X1ABC"]                            # no self-echo, the reply is heard once
    assert got[0].voice_frames == back
    assert g.voice.inbound(got[0])["state"] == "RECEIVED"


def test_both_directions_back_to_back(gw):
    """handheld -> gateway, then gateway -> handheld, over separate bursts: two calls, two streams, no mixing."""
    g = gw(3200)
    a = _stored(g, g.voice.create("4X1ABC", _wav(1.2, 4), origin="telegram"))
    b = _stored(g, g.voice.create("4X1ABC", _wav(1.2, 5), origin="telegram"))
    z = np.concatenate([_air(a, 3200, "4X1ABC", "GW1TST"), np.zeros(int(0.3 * RATE), np.complex64),
                        _air(b, 3200, "4X9XYZ", "GW1TST")])
    heard, _ = _hear(z, _imp(cfo_hz=-2000.0))
    assert [f.voice_frames for f in heard] == [a, b]


# ---- known Gateway-side defects (asserted so they stay visible) -------------------------------------------------
@pytest.mark.xfail(strict=True, reason="DEFECT G-1 (Gateway core/voice_engine.py): 1600 mode puts 2x the frames on air")
def test_mode_1600_airtime_is_one_frame_per_40_ms(gw):
    """In 1600 mode `DvEngine.to_radio` hands 16-byte payloads to a modulator that wants 8-byte codec frames, so a 2 s
    message goes on air as 100 frames (4 s) with a zero frame between codec frames. The receiver side undoes it, so the
    audio is still right; the airtime and a handheld's playback are not. Fix: docs/data-only-voice/patches/
    gateway-voice-engine-1600.patch (XPASSes once applied: then delete this marker)."""
    g = gw(1600)
    v = g.voice.create("4X1ABC", _wav(2.0), origin="telegram")
    heard, dem = _hear(_air(_stored(g, v), 1600))
    assert dem.voice_stats[-1]["frames_span"] == 50
    assert g.voice.inbound(heard[0])["duration_s"] == pytest.approx(2.0, abs=0.15)


def test_mode_1600_with_the_proposed_fix_is_correct(gw):
    """The same path with the patch's logic applied in the test (the Gateway tree is not modified)."""
    from m17link_vgw.core import voice_engine as ve
    g = gw(1600)
    eng = g.voice.engine
    orig_to_radio, orig_to_tg = eng.to_radio, eng.to_telegram

    def to_radio(data, mode, max_seconds):
        o = orig_to_radio(data, mode, max_seconds)
        if mode == 1600:
            pays = [o.frames[i:i + 16] for i in range(0, len(o.frames), 16)]
            o = ve.Outbound(b"".join(p[:8] for p in pays), o.pcm, o.ogg, o.seconds, o.report)
        return o

    def to_telegram(frames, mode, *, min_seconds=0.3):
        if mode == 1600:
            frames = b"".join(frames[i:i + 8] + bytes(8) for i in range(0, len(frames), 8))
        return orig_to_tg(frames, mode, min_seconds=min_seconds)
    probe = g.voice.create("4X1ABC", _wav(0.6, 9), origin="telegram")
    if len(_stored(g, probe)) == 8 * 15:
        pytest.skip("the Gateway tree already has the 1600 fix")
    eng.to_radio, eng.to_telegram = to_radio, to_telegram
    v = g.voice.create("4X1ABC", _wav(2.0), origin="telegram")
    heard, dem = _hear(_air(_stored(g, v), 1600))
    assert dem.voice_stats[-1]["frames_span"] == 50
    r = g.voice.inbound(heard[0])
    assert r["state"] == "RECEIVED" and r["duration_s"] == pytest.approx(2.0, abs=0.15)


@pytest.mark.xfail(strict=True, reason="DEFECT G-2: gateway inbound dedup key `in:vd:<src>:<id>` is permanent and ignores "
                   "the message CRC; a restarted DM32 reusing an id loses the new text (PR #40 contract section 4)")
def test_restarted_handheld_reusing_a_vd_id_is_not_dropped(gw):
    from m17link_vgw.radio.base import RxFrame
    g = gw()
    mk = lambda t, rt: RxFrame("text", "4X1AAA", "GW1TST", text=t, vd_id=1, rx_time=rt)   # noqa: E731
    assert g.messages.inbound(mk("first", time.time()))
    assert g.messages.inbound(mk("a different text after a restart", time.time() + 5 * 3600))


def test_gateway_delivery_policy_agrees_with_the_contract_constants(vgw):
    """`core/delivery.py` vs PR #40: same attempt bound; the Gateway waits a fixed 30 s (the radio 6/12/18 s)."""
    from m17link_dv.dataonly import f7
    from m17link_vgw.core import delivery as D
    pol = D.Policy(enabled=True, ack_capable=frozenset({"4X1BBB"}))
    assert pol.max_attempts == f7.MAX_TRIES
    p = D.plan(pol, dst="4X1BBB", text="hi", backend_can_ack=True)
    assert p.mode == D.VD_ACK
    for dst, text in (("@ALL", "x"), ("4X1CCC", "x"), ("4X1BBB", "é" * 41)):      # broadcast, unknown station, > 80 B
        assert D.plan(pol, dst=dst, text=text, backend_can_ack=True).mode == D.PLAIN_SMS
    assert D.next_step(pol, p, attempts=3, transmitted_at=0.0, now=40.0, expires_at=None)[0] == D.Delivery.RECEIPT_MISSING
    assert D.next_step(pol, p, attempts=1, transmitted_at=0.0, now=10.0, expires_at=None)[0] == D.Delivery.AWAITING_RECEIPT
    assert D.next_step(pol, p, attempts=1, transmitted_at=0.0, now=40.0, expires_at=None)[0] == D.Delivery.RETRY_DUE
    assert pol.ack_timeout_s >= f7.MAX_TRIES * f7.ACK_WAIT_MS / 1000 / 3                   # never shorter than one window
