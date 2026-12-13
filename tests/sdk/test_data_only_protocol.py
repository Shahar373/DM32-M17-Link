# SPDX-License-Identifier: MIT
"""DATA ONLY at the protocol level: the unchanged SDK receiver (KissClient parser + DataOnly) behind two virtual
radios that follow the firmware's stream rules. PROTOCOL SIMULATION, deterministic (manual clock, fixed seeds).
Nothing here is an RF or hardware result."""
import pathlib
import random
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import bearer as B, kiss as K  # noqa: E402
from m17link.peer_sim import ChannelModel, ProtocolHarness  # noqa: E402

SIZES_OK = [1, 12, 13, 15, 16, 17, 100, 255, 256, 512, 1024, 2048, 3835, 3836]


def payload(n, seed=0):
    r = random.Random(seed)
    return bytes(r.randrange(256) for _ in range(n))


@pytest.mark.parametrize("n", SIZES_OK)
def test_size_boundaries_round_trip(n):
    h = ProtocolHarness(seed=n)
    data = payload(n, n)
    assert h.send(data) == data
    assert h.a.c.zero_fill == 0 and h.a.c.dropped_host_frames == 0
    # frame count follows the framing rule: 2-byte length + data + CRC-16, padded to 16
    assert h.a.c.frames_aired == -(-(n + 4) // 16)


def test_zero_and_oversize_are_rejected_by_framing():
    assert B.stream_frame_payloads(b"") and B.stream_unframe(b"".join(B.stream_frame_payloads(b""))) == b""
    # the bearer frames 0 bytes; the application layer (data_session) refuses it (covered in test_data_session)
    with pytest.raises(B.BearerError):
        B.stream_frame_payloads(bytes(3837))
    assert B.STREAM_MTU == 3836


def test_binary_with_zero_bytes_and_hebrew_text():
    h = ProtocolHarness()
    for data in (bytes(100), b"\x00\xff" * 50, "שלום עולם".encode(), "בדיקה ABC 123 שלום".encode()):
        assert h.send(data) == data


def _frames(h, data, dst=None):
    lsf = B.make_lsf(dst or h.peer, h.own, stream=True, data_type=1, can=h.can)
    return lsf, K.stream_frames(lsf, B.stream_frame_payloads(data))


@pytest.mark.parametrize("which", ["first", "middle", "last"])
def test_missing_frame_rejects_the_datagram(which):
    # the loss is on the air: the receiving radio never hears that frame
    h = ProtocolHarness()
    data = payload(200)
    n = -(-(200 + 4) // 16)
    idx = {"first": 0, "middle": n // 2, "last": n - 1}[which]
    orig = h.medium._to

    def lossy(r, kind, now, kw):
        if kind == "frame" and kw["fn"] == idx:
            return
        orig(r, kind, now, kw)
    h.medium._to = lossy
    assert h.send(data) is None
    assert h.rx.stats.rx_rejected >= 1
    # the next datagram is unaffected
    h.medium._to = orig
    assert h.send(b"next") == b"next"


def test_corrupted_payload_fails_the_end_to_end_crc():
    h = ProtocolHarness(channel=ChannelModel(corrupt=1.0))
    assert h.send(payload(64)) is None
    assert h.rx.stats.rx_rejected >= 1


def test_exact_duplicate_frames_are_dropped_and_the_datagram_kept():
    # Fault campaign finding: one repeated frame used to throw the whole datagram away. An exact copy (same frame
    # number, same bytes) carries nothing new; the datagram's CRC still covers every byte that is kept.
    h = ProtocolHarness(channel=ChannelModel(duplicate=1.0))
    assert h.send(payload(64)) == payload(64)
    assert h.rx.stats.rx_duplicates >= 1 and h.rx.stats.rx_rejected == 0


def test_a_repeated_frame_number_with_other_content_is_still_rejected():
    from m17link import kiss as K
    from m17link.bearer import make_lsf, stream_frame_payloads
    h = ProtocolHarness()
    lsf = make_lsf("N0BBB", "N0AAA", stream=True)
    raw = K.stream_frames(lsf, stream_frame_payloads(payload(64)))
    other = bytearray(payload(64))
    other[20] ^= 0xFF                               # inside frame 1
    fake = K.stream_frames(lsf, stream_frame_payloads(bytes(other)))
    assert fake[1] != raw[1]
    assert h.send(b"", frames=[raw[0], raw[1], fake[1]] + raw[2:]) is None
    assert h.rx.stats.rx_rejected >= 1


def test_wrong_callsign_wrong_can_and_wrong_stream_type_are_ignored():
    h = ProtocolHarness()
    assert h.send(b"for someone else", dst="N0ZZZ") is None
    h2 = ProtocolHarness(can=3, rx_can=4)
    assert h2.send(b"other CAN") is None
    h3 = ProtocolHarness()
    for dt in (2, 3):                                 # voice and voice+data streams
        assert h3.send(b"x" * 16, data_type=dt) is None
    assert h3.send(b"after voice") == b"after voice"


def test_broadcast_destination_is_accepted():
    h = ProtocolHarness()
    assert h.send(b"to all", dst="@ALL") == b"to all"


def test_radio_uses_channel_can_not_host_can():
    # the host asks for CAN 5; radio A transmits with its channel CAN 0; a receiver filtering on 5 hears nothing
    h = ProtocolHarness(can=0, rx_can=5)
    lsf = B.make_lsf(h.peer, h.own, stream=True, data_type=1, can=5)
    assert h.send(b"x", host_lsf=lsf) is None


def test_voice_frame_during_data_only_aborts_the_partial_datagram():
    h = ProtocolHarness()
    lsf, frames = _frames(h, payload(160))
    h.write(K.PORT_STREAM, lsf)
    for f in frames[:3]:
        h.write(K.PORT_STREAM, f)
    h.run(h.clock() + 0.1)
    h.b.air_stream("N0BBB", [bytes(16)] * 3, data_type=2)   # radio B's own operator keys voice meanwhile
    h.run(h.clock() + 1.0)
    assert h.rx.receive(0) is None


def test_unexpected_eos_and_wrong_length_field():
    h = ProtocolHarness()
    data = payload(100)
    lsf, frames = _frames(h, data)
    # unexpected EOS: rebuild the first half with EOS on its last frame
    half = K.stream_frames(lsf, B.stream_frame_payloads(data)[:3])
    assert h.send(b"", frames=half) is None
    # length field larger than what follows
    body = bytearray(b"".join(B.stream_frame_payloads(data)))
    body[0:2] = (4000).to_bytes(2, "big")
    bad = K.stream_frames(lsf, [bytes(body[i:i + 16]) for i in range(0, len(body), 16)])
    assert h.send(b"", frames=bad) is None
    # length field smaller: the CRC no longer lines up
    body[0:2] = (10).to_bytes(2, "big")
    bad = K.stream_frames(lsf, [bytes(body[i:i + 16]) for i in range(0, len(body), 16)])
    assert h.send(b"", frames=bad) is None
    assert h.send(b"ok") == b"ok"


def test_host_pacing_drift_zero_fills_on_the_radio_cr001():
    """CR-001 evidence: a host that falls behind (cumulative drift, like the SDK's relative 40 ms sleep) lets the
    firmware's 8-frame ring run dry; the radio inserts zero frames and the datagram fails its CRC. Absolute
    pacing with a 3-frame lead does not."""
    data = payload(3836)
    bad = ProtocolHarness(lead=0, drift_s=0.001)     # 1 ms per frame: 240 ms over 240 frames
    assert bad.send(data) is None and bad.a.c.zero_fill > 0
    assert bad.a.c.underruns == 0                     # the KISS-visible watchdog did NOT see it (CR-003)
    good = ProtocolHarness(lead=3, jitter_s=0.010)    # 10 ms random jitter per frame, absolute schedule
    assert good.send(data) == data and good.a.c.zero_fill == 0


def test_host_too_fast_overflows_the_ring():
    h = ProtocolHarness(lead=1000)                    # everything written at once (pace=False)
    assert h.send(payload(400)) is None
    assert h.a.c.dropped_host_frames > 0


def test_empty_frame_is_not_a_stop_but_abort_is():
    h = ProtocolHarness()
    lsf, frames = _frames(h, payload(300))
    h.write(K.PORT_STREAM, lsf)
    for f in frames[:4]:
        h.write(K.PORT_STREAM, f)
    h.write(K.PORT_STREAM, b"")                       # what M17StreamBearer sends on cancel
    assert h.a.c.protocol_violations == 1 and h.a.burst is not None
    h.a.write(K.Control(K.OP_ABORT, 1).frame())
    assert h.a.burst is None and h.a.c.aborts == 1
    h.run(h.clock() + 0.5)
    assert h.rx.receive(0) is None


def test_max_transmission_duration_is_enforced():
    h = ProtocolHarness(max_tx_seconds=2.0)
    assert h.send(payload(1000)) is None              # 63 frames = 2.5 s > 2 s
    assert h.a.c.max_duration_stops == 1


def test_seeded_loss_is_reproducible():
    def run(seed):
        h = ProtocolHarness(seed=seed, channel=ChannelModel(loss=0.02))
        return [h.send(payload(300, i)) is not None for i in range(20)], list(h.medium.log)
    a, la = run(42)
    b, lb = run(42)
    assert a == b and la == lb
    c, _ = run(43)
    assert 0 < sum(a) < 20 and a != c


def test_long_run_1000_transfers_random_sizes_and_losses():
    """1000 synthetic transfers with random sizes, random binary content and seeded loss/corruption. Every delivered
    datagram must be byte-exact (no false accept); the delivery ratio must follow the loss model."""
    rng = random.Random(20261213)
    h = ProtocolHarness(seed=7, channel=ChannelModel(loss=0.002, corrupt=0.002), step_s=0.02)
    delivered = wrong = 0
    for i in range(1000):
        n = rng.choice([rng.randint(1, 64), rng.randint(65, 600), rng.randint(601, 3836)]) if i % 10 else \
            rng.randint(1, 3836)
        data = bytes(rng.randrange(256) for _ in range(n))
        got = h.send(data, settle_s=0.2)
        if got is not None:
            delivered += 1
            wrong += got != data
    assert wrong == 0, "a corrupted datagram passed the end-to-end CRC"
    assert 500 < delivered < 1000
    assert h.a.c.zero_fill == 0
