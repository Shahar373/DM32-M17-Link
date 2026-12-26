# SPDX-License-Identifier: MIT
"""CR-001: absolute-deadline stream pacing with a bounded lead. The pacer under test is the SDK's own code
(m17link.pacing), run on the two-peer model's manual clock with a modelled host scheduler. PROTOCOL SIMULATION.

The pre-CR-001 algorithm is kept as LegacyRelativePacer so these tests keep demonstrating that it failed."""
import pathlib
import random
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import kiss as K, pacing as P  # noqa: E402
from m17link.client import KissClient  # noqa: E402
from m17link.peer_sim import ProtocolHarness  # noqa: E402

MAX = bytes(random.Random(5).randrange(256) for _ in range(3836))
WIN = 0.015625


def test_before_legacy_relative_pacing_zero_fills_silently():
    """The old SDK algorithm, real code: 1 ms of overshoot per sleep accumulates (1.2 s over 240 frames), the ring
    runs dry, the radio inserts zero frames, the receiver's CRC rejects the datagram, and nothing KISS-visible
    (underruns, dropped frames) reports it."""
    got, m = ProtocolHarness(seed=1).send_paced(MAX, pacer="legacy", overshoot_s=0.001)
    assert got is None and not m["ok"]
    assert m["radio_zero_fill"] > 0 and m["radio_underruns"] == 0 and m["radio_dropped"] == 0
    assert m["final_drift_s"] > 1.0


def test_after_absolute_pacing_same_conditions_delivers():
    got, m = ProtocolHarness(seed=1).send_paced(MAX, pacer="sdk", lead=3, overshoot_s=0.001)
    assert got == MAX
    assert m["radio_zero_fill"] == 0 and m["radio_dropped"] == 0 and m["radio_underruns"] == 0
    assert m["final_drift_s"] < P.FRAME_S          # lateness never accumulates
    assert m["radio_ring_min"] >= 1


@pytest.mark.parametrize("model", [{"jitter_s": 0.030}, {"granularity_s": WIN}, {"granularity_s": WIN,
                                                                                  "jitter_s": 0.010}])
@pytest.mark.parametrize("lead", [1, 2, 3, 4, 5])
def test_leads_1_to_5_survive_jitter_and_coarse_timers(lead, model):
    for seed in (1, 2):
        got, m = ProtocolHarness(seed=seed).send_paced(MAX, lead=lead, **model)
        assert got == MAX, (lead, model, seed, m)
        assert m["radio_ring_max"] <= 8 and m["radio_dropped"] == 0


def test_legacy_fails_under_the_same_coarse_timer():
    got, m = ProtocolHarness(seed=1).send_paced(MAX, pacer="legacy", granularity_s=WIN)
    assert got is None and m["radio_zero_fill"] > 0


def test_lead_too_large_is_rejected():
    for bad in (6, 7, 8):
        with pytest.raises(ValueError):
            P.StreamPacer(lambda f: None, lead=bad)
    with pytest.raises(ValueError):
        P.StreamPacer(lambda f: None, lead=-1)


def test_catch_up_after_a_stall_is_bounded_and_does_not_overflow():
    got, m = ProtocolHarness(seed=3).send_paced(MAX, lead=3, stalls={60: 0.050})
    assert got == MAX
    assert m["max_catchup"] <= 3 + 1 and m["max_depth"] <= 7 and m["radio_dropped"] == 0


def test_a_stall_beyond_the_firmware_watchdog_is_visible_not_silent():
    """Any host silence over 80 ms stops the burst (m17_tnc.c M17_TNC_UNDERRUN_MS). With a lead the radio still
    holds frames, so the failure shows up in the KISS-visible underruns counter instead of as silent zero-fill."""
    got, m = ProtocolHarness(seed=3).send_paced(MAX, lead=3, stalls={60: 0.120})
    assert got is None
    assert m["radio_underruns"] == 1 and m["radio_zero_fill"] == 0


@pytest.mark.parametrize("size", [1, 12, 13, 15, 16, 17, 100])
def test_short_transfers_with_lead_longer_than_the_datagram(size):
    data = bytes(range(size))
    got, m = ProtocolHarness(seed=size).send_paced(data, lead=3, jitter_s=0.010)
    assert got == data and m["frames"] == -(-(size + 4) // 16)


def test_serial_latency_and_cpu_contention():
    h = ProtocolHarness(seed=9, serial_latency_s=0.008)
    got, m = h.send_paced(MAX, lead=3, jitter_s=0.020, overshoot_s=0.002)
    assert got == MAX and m["radio_dropped"] == 0


def test_cancel_stops_the_pacer_between_frames():
    h = ProtocolHarness(seed=4)
    got, m = h.send_paced(MAX, lead=3, cancel_at=20)
    assert got is None and m["cancelled"] and m["frames"] == 20


def test_pacer_metrics_with_an_injected_clock():
    """Unit level: each write takes 3 ms; the schedule stays absolute and the metrics describe it."""
    t = {"now": 0.0}
    writes = []

    def write(f):
        t["now"] += 0.003
        writes.append(t["now"])

    def sleep(s):
        t["now"] += s + 0.002

    p = P.StreamPacer(write, lead=2, clock=lambda: t["now"], sleep=sleep, max_wait_slice=0)
    p.start()
    assert p.run([bytes(K.STREAM_FRAME_LEN if hasattr(K, "STREAM_FRAME_LEN") else 26)] * 50) == 50
    st = p.stats
    assert st.frames == 50 and len(st.write_times) == 50
    assert st.final_drift_s < 0.010 and st.max_lateness_s < 0.010
    assert writes[-1] == pytest.approx((50 - 1 - 2) * P.FRAME_S, abs=0.010)
    assert st.min_depth >= 1 and st.max_depth <= 5
    assert st.est_air_end > writes[-1]


def test_client_send_stream_uses_the_pacer():
    class Sink:
        def __init__(self):
            self.frames = []

        def open(self):
            pass

        def close(self):
            pass

        def read(self, timeout):
            return b""

        def write(self, data):
            self.frames.append(data)

    sink = Sink()
    c = KissClient(sink, keepalive=None)          # not started: send_stream only writes
    from m17link.bearer import make_lsf, stream_frame_payloads
    lsf = make_lsf("N0BBB", "N0AAA", stream=True)
    n = c.send_stream(lsf, stream_frame_payloads(bytes(40)), interval=0.010, lead=3)
    assert n == 3 and len(sink.frames) == 4      # LSF + 3 frames
    assert c.last_pacing["frames"] == 3 and c.last_pacing["lead"] == 3


def test_send_stream_stops_writing_when_the_radio_stops_the_stream():
    class Sink:
        def __init__(self):
            self.frames = []

        def write(self, data):
            self.frames.append(data)
            if len(self.frames) == 6:             # the radio's empty port 2 frame: it stopped the stream
                c._dispatch(K.Frame(K.PORT_STREAM, K.CMD_DATA, b""))

    sink = Sink()
    c = KissClient(sink, keepalive=None)
    from m17link.bearer import make_lsf, stream_frame_payloads
    lsf = make_lsf("N0BBB", "N0AAA", stream=True)
    payloads = stream_frame_payloads(bytes(400))
    n = c.send_stream(lsf, payloads, interval=0.001, lead=3)
    assert n == 5 and len(sink.frames) == 6 and c.stream_stopped_by_radio       # LSF + 5 frames, then nothing
    c._dispatch(K.Frame(K.PORT_STREAM, K.CMD_DATA, b""))                          # later, with no stream of ours: a lost reception
    sink.write = sink.frames.append
    assert c.send_stream(lsf, payloads, interval=0.001, lead=3) == len(payloads) and not c.stream_stopped_by_radio


def test_status_parser_is_backward_compatible():
    v1 = bytes([1, 0, 1]) + b"".join(i.to_bytes(4, "big") for i in range(6))
    d = K.parse_status(v1)
    assert d["armed"] and d["stream_active"] and d["tx_refused"] == 1 and "on_air" not in d
    ext = K.pack_status_ext(True, False, True, False, 7, 9, 3, 2)
    d = K.parse_status(v1 + ext + b"future")
    assert d["on_air"] and d["channel_busy"] and d["zero_fill"] == 7 and d["tx_completed"] == 9
    assert d["channel_can"] == 3 and d["last_refusal"] == "TX inhibit"
    assert "on_air" not in K.parse_status(v1 + ext[:5])      # truncated extension: ignored
    with pytest.raises(ValueError):
        K.parse_status(v1[:20])


def test_info_extension_round_trip_and_legacy():
    old = K.TncInfo(1, "fw", 7, "daily", 10)
    assert K.TncInfo.unpack(old.pack()).channel_can is None
    new = K.TncInfo(1, "fw", 7, "daily", 10, channel_can=5, own_src=12345)
    u = K.TncInfo.unpack(new.pack())
    assert (u.channel_can, u.own_src, u.firmware, u.profile) == (5, 12345, "fw", "daily")
