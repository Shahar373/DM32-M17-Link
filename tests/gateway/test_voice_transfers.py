# SPDX-License-Identifier: MIT
"""Voice messages (Codec2 3200/1600, VMSG container) and file transfers over the SIMULATED radio network.
Test audio is synthetic. Needs libcodec2 (build/codec2 or the system's); skipped without it."""
import io
import wave

import numpy as np
import pytest

from .conftest import make_cfg
from m17link_gateway import voice as V
from m17link_gateway.app import Gateway
from m17link_gateway.core import wait_until
from m17link_gateway.simworld import SimWorld
from m17link_gateway.transfers import safe_name

C2 = V.Codec2()
pytestmark = pytest.mark.skipif(not C2.available, reason="libcodec2 not available")


def _wav(pcm, rate=8000, ch=1, sw=2):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(sw)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return b.getvalue()


@pytest.mark.parametrize("bitrate", [3200, 1600])
@pytest.mark.parametrize("seconds", V.DURATIONS)
def test_container_sizes_and_roundtrip(bitrate, seconds):
    pcm = V.synthetic_speech(seconds, seed=seconds)
    spf, bpf = C2.geometry(bitrate)
    frames = C2.encode(pcm, bitrate)
    blob = V.pack(frames, bitrate, bpf, spf, synthetic=True)
    m = V.unpack(blob)
    assert m["frames"] == seconds * 8000 // spf and m["duration_ms"] == seconds * 1000
    assert len(blob) == V.HDR_LEN + seconds * (400 if bitrate == 3200 else 200)
    assert m["synthetic"] and m["bitrate"] == bitrate
    out = C2.decode(m["payload"], bitrate)
    assert len(out) == len(pcm) and np.abs(out.astype(int)).max() > 500     # decoded audio, not silence


def test_corruption_is_detected_never_decoded():
    pcm = V.synthetic_speech(3)
    spf, bpf = C2.geometry(3200)
    blob = bytearray(V.pack(C2.encode(pcm, 3200), 3200, bpf, spf))
    for pos in (0, 4, 5, 9, 30, len(blob) - 1):
        bad = bytearray(blob)
        bad[pos] ^= 0x01
        with pytest.raises(V.VoiceError):
            V.unpack(bytes(bad))
    with pytest.raises(V.VoiceError):
        V.unpack(bytes(blob[:-8]))       # truncated
    with pytest.raises(V.VoiceError):
        V.unpack(b"VMSG")


def test_wav_import_conversion_and_refusals():
    x = (np.sin(np.arange(44100 * 2) * 2 * np.pi * 440 / 44100) * 12000).astype("<i2")
    st = np.repeat(x, 2)
    pcm = V.read_wav(_wav(st, 44100, ch=2))
    assert abs(len(pcm) - 16000) <= 2
    pcm8 = V.read_wav(_wav((x[:16000] // 256 + 128).astype(np.uint8), 8000, sw=1))
    assert len(pcm8) == 16000
    with pytest.raises(V.VoiceError, match="at most"):
        V.read_wav(_wav(np.zeros(8000 * 62, dtype="<i2")))
    with pytest.raises(V.VoiceError, match="WAV"):
        V.read_wav(b"RIFF....not a wav")
    with pytest.raises(V.VoiceError, match="sample rate"):
        V.read_wav(_wav(np.zeros(4000, dtype="<i2"), 4000))
    with pytest.raises(V.VoiceError, match="shorter"):
        V.read_wav(_wav(np.zeros(800, dtype="<i2")))


def test_safe_names():
    assert safe_name("../../etc/passwd") == "passwd"
    assert safe_name("..\\..\\x.bin") == "x.bin"
    assert safe_name(".hidden") == "hidden"
    assert safe_name("שלום.txt") == "txt"
    assert safe_name("") == "file"
    assert len(safe_name("a" * 300)) == 64


def _gw(tmp_path, mode="simulated-auto", world=None):
    cfg = make_cfg(tmp_path, authorization={"mode": mode})
    gw = Gateway(cfg, sim_world=world, start=False)
    assert wait_until(lambda: gw.core.radio.connected and gw.transfers.ep is not None, 8, step=gw.core.step)
    return gw


def pump(gw, fn, t=30):
    return wait_until(fn, t, step=gw.core.step, interval=0.002)


def test_voice_out_byte_equal_and_decoded_at_the_far_end(tmp_path):
    gw = _gw(tmp_path)
    try:
        st = gw.core.sim.station("4X1AAA")
        with gw.core.lock:
            st.files()
        r = gw.voice.create(V.synthetic_speech(10, seed=3), 1600, "4X1AAA", "test", synthetic=True)
        tid = r["transfer"]["id"]
        assert pump(gw, lambda: gw.transfers.get(tid)["state"] in ("delivered", "failed"))
        t = gw.transfers.get(tid)
        assert t["state"] == "delivered", t["detail"]
        got = st.log.files[-1]["data"]
        assert got == gw.voice.blob(r["id"])                     # byte-equal
        pcm, meta = gw.voice.decode(got)
        assert meta["duration_ms"] == 10000 and len(pcm) == 80000
        assert r["ratio"] > 60 and r["estimate"]["fragments"] >= 1
    finally:
        gw.stop()


def test_voice_in_from_a_station_and_rejection_of_a_bad_one(tmp_path):
    gw = _gw(tmp_path)
    try:
        st = gw.core.sim.station("4X1BBB")
        spf, bpf = C2.geometry(3200)
        good = V.pack(C2.encode(V.synthetic_speech(3), 3200), 3200, bpf, spf, True)
        bad = bytearray(good)
        bad[100] ^= 0xFF
        bad = bytes(bad[:20]) + bytes(4) + bytes(bad[24:])        # a wrong CRC that the APL CRC still carries intact
        with gw.core.lock:
            st.send_file("4X1GW", good, "a.vmsg")
        assert pump(gw, lambda: gw.core.db.scalar("SELECT COUNT(*) FROM voice_messages WHERE direction='in'") == 1)
        with gw.core.lock:
            st.send_file("4X1GW", bad, "b.vmsg")
        assert pump(gw, lambda: gw.core.db.scalar("SELECT COUNT(*) FROM file_transfers WHERE detail LIKE "
                                                  "'voice rejected%'") == 1)
        assert gw.core.db.scalar("SELECT COUNT(*) FROM voice_messages WHERE direction='in'") == 1
        row = gw.core.db.one("SELECT * FROM voice_messages WHERE direction='in'")
        assert gw.voice.wav(row["id"])[:4] == b"RIFF"
    finally:
        gw.stop()


def test_manual_authorization_for_transfers_and_acks(tmp_path):
    gw = _gw(tmp_path, mode="manual")
    try:
        core = gw.core
        tr = gw.transfers.queue_send("4X1AAA", b"x" * 3000, "data.bin", actor="t")
        for _ in range(50):
            core.step()
        assert gw.transfers.get(tr["id"])["state"] == "waiting_authorization"
        gw.transfers.authorize(tr["id"], "t")
        assert pump(gw, lambda: "confirm Host TX" in gw.transfers.get(tr["id"])["detail"], 5)
        with core.lock:
            core.sim.station("4X1AAA").files()
            core.request_arm("t")
        pump(gw, lambda: core.sim.gateway_radio.arm_pending, 5)
        with core.lock:
            core.sim.confirm_gateway_tx()
        assert pump(gw, lambda: gw.transfers.get(tr["id"])["state"] == "delivered")
        # incoming: the gateway owes acknowledgements; in manual mode a person sends them
        with core.lock:
            m = core.sim.station("4X1BBB").send_file("4X1GW", b"y" * 2000, "in.bin")
        assert pump(gw, lambda: gw.transfers.pending_acks(), 10)
        assert pump(gw, lambda: core.db.scalar("SELECT COUNT(*) FROM file_transfers WHERE direction='in'") == 1, 10)
        assert not m.done
        assert gw.transfers.send_acks("t") >= 1
        assert wait_until(lambda: m.done, 15, step=core.step) and m.state.value == "delivered"
    finally:
        gw.stop()


def test_loss_recovery(tmp_path):
    """25 % of all packets lost (fragments and acknowledgements). The APL resends what is missing; if its retries run
    out, one manual retry (resume) continues from the last bitmap. At most two resumes, recorded, never more."""
    from m17link.peer_sim import ChannelModel
    world = SimWorld("4X1GW", ["4X1AAA"], seed=11, channel=ChannelModel(loss=0.25, seed=11),
                     gateway_operator_auto=True)
    gw = _gw(tmp_path, world=world)
    try:
        st = world.station("4X1AAA")
        with gw.core.lock:
            st.files()
        r = gw.voice.create(V.synthetic_speech(30, seed=9), 3200, "4X1AAA", "test", synthetic=True)
        tid = r["transfer"]["id"]
        resumes = 0
        while True:
            assert pump(gw, lambda: gw.transfers.get(tid)["state"] in ("delivered", "failed"), 120)
            t = gw.transfers.get(tid)
            if t["state"] == "delivered" or resumes == 2:
                break
            resumes += 1
            assert "continues from the last" in gw.transfers.retry(tid, "test")["detail"]
        assert t["state"] == "delivered", t["detail"]
        lost = sum(1 for e in world.medium.log if e[1].startswith("lost"))
        assert lost > 0 and " 0 resent" not in t["detail"], "nothing was lost: the test would prove no recovery"
        assert st.log.files[-1]["data"] == gw.voice.blob(r["id"])
        print(f"loss recovery: {lost} packets lost, {resumes} resume(s), {t['detail']}")
    finally:
        gw.stop()


def test_transfer_interrupted_by_restart_is_failed_not_resent(tmp_path):
    gw = _gw(tmp_path)
    tr = gw.transfers.queue_send("4X1AAA", b"z" * 100, "z.bin", actor="t")
    gw.core.db.execute("UPDATE file_transfers SET state = 'sending' WHERE id = ?", (tr["id"],))
    gw.stop()
    gw2 = Gateway(make_cfg(tmp_path), start=False)
    try:
        t = gw2.transfers.get(tr["id"])
        assert t["state"] == "failed" and "restart" in t["detail"]
    finally:
        gw2.stop()
