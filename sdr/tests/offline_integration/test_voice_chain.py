# SPDX-License-Identifier: MIT
"""[REAL Gateway VoiceService + REAL SDR modem] OFFLINE integration: Gateway voice engine -> SDR modem -> Gateway voice engine. The sender side is the REAL Gateway
``VoiceService`` (encode/pack/unpack/decode, over the SDK Codec 2 wrapper) with a minimal core stand-in (only
``cfg.gateway.data_dir`` is needed; no transfers, no database, no network). The air path is the SDR transmit synthesiser,
a SYNTHETIC channel and the real ModemReceiver + VoiceAssembler. SYNTHETIC audio and IQ only: nothing here is a
hardware measurement. Skipped when the gateway package or libcodec2 is not importable."""
import types

import numpy as np
import pytest

pytest.importorskip("m17link.core")
voice_msg = pytest.importorskip("m17link.voice_msg")
gwvoice = pytest.importorskip("m17link_gateway.voice")

from m17link_sdr import channel, voice  # noqa: E402


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    core = types.SimpleNamespace(cfg=types.SimpleNamespace(gateway=types.SimpleNamespace(
        data_dir=str(tmp_path_factory.mktemp("gwdata")))), simulated=True)
    s = gwvoice.VoiceService(core, None)
    if not s.available:
        pytest.skip(f"Codec 2 unavailable: {s.codec.problem}")
    return s


def over_the_air(svc, seconds, bitrate, cnr_db, seed=1):
    pcm = voice_msg.synthetic_speech(seconds, seed=seed)
    blob, _ = svc.encode(pcm, bitrate, synthetic=True)
    sent = gwvoice.unpack(blob)
    r = voice.loopback(sent["payload"], bitrate, imp=channel.Impairments(cnr_db=cnr_db), seed=seed)
    return sent, r


@pytest.mark.parametrize("bitrate", [3200, 1600])
def test_real_gateway_voice_blob_survives_the_modem_bit_exact_and_decodes(svc, bitrate):
    sent, r = over_the_air(svc, 1.0, bitrate, 30.0)
    assert r["codec_bytes_exact"], r
    assert r["frames_trusted_but_wrong"] == 0
    got = r["codec_out"][:sent["payload_len"]]
    assert got == sent["payload"]
    # the receive side rebuilds the container exactly as the Gateway sender made it, and decodes it
    spf, bpf = svc.codec.geometry(bitrate)
    blob2 = gwvoice.pack(got, bitrate, bpf, spf, True)
    pcm, meta = svc.decode(blob2)
    assert meta["frames"] == sent["frames"] and meta["duration_ms"] == sent["duration_ms"] and len(pcm) > 0


def test_real_low_cnr_loses_frames_gracefully_and_never_delivers_a_wrong_trusted_frame(svc):
    sent, r = over_the_air(svc, 1.0, 3200, 4.0)
    assert r["frames_trusted_but_wrong"] == 0                 # corrupted frames are dropped/concealed, not trusted
    assert r["frames_bit_exact"] <= r["frames_sent"]


def test_real_corrupted_container_is_rejected_by_the_gateway_check(svc):
    pcm = voice_msg.synthetic_speech(0.5, seed=3)
    blob, _ = svc.encode(pcm, 3200, synthetic=True)
    bad = bytearray(blob)
    bad[-3] ^= 0x55
    with pytest.raises(gwvoice.VoiceError):
        svc.decode(bytes(bad))


def test_real_voice_stream_frames_attribute_stays_public():
    """IR-S4-4: the data-only-voice bridge reads ``VoiceStream.frames`` (frame index -> 16-byte payload). A rename or a
    move to a private name breaks it: this test pins the public name, type and content."""
    import dataclasses

    from m17link_sdr.modem_rx import ModemReceiver

    assert "frames" in {f.name for f in dataclasses.fields(voice.VoiceStream)}
    codec = (bytes(range(256)) * 3)[:160]                      # 10 frames
    rate, off = 250_000.0, 50_000.0
    z, _ = voice.stream_iq(codec, 3200, rate=rate, offset_hz=off)
    z = np.concatenate([np.zeros(int(0.2 * rate), np.complex64), z, np.zeros(int(0.2 * rate), np.complex64)])
    z = channel.apply(z, rate, channel.Impairments(cnr_db=35.0), seed=2, signal_power=0.09)
    asm = voice.VoiceAssembler()
    rx = ModemReceiver(rate, off, label="SYNTHETIC", on_event=asm.event)
    rx.feed(z)
    rx.flush()
    asm.flush()
    rx.close()
    assert len(asm.done) == 1
    st = asm.done[0]
    assert isinstance(st.frames, dict) and all(isinstance(v, bytes) and len(v) == 16 for v in st.frames.values())
    assert b"".join(st.frames[k] for k in sorted(st.frames)) == codec
