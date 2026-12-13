# SPDX-License-Identifier: MIT
"""Transport model (m17link.transport_model) and the adaptive research tool. MODEL level."""
import math
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/benchmark"), str(ROOT / "host/sdk/python")]
import adaptive_transport as AT  # noqa: E402
from m17link import apl as A, peer_sim as S, transport_model as TM  # noqa: E402
from m17link.client import KissClient  # noqa: E402
from m17link.data_only import DataOnly  # noqa: E402
from m17link.file_session import fragment_plan  # noqa: E402


def test_fragment_sizes_match_the_session_plan_and_air_time_matches_m17_framing():
    for size in (1, 500, 3000, 25600):
        for mtu in (256, 1024, 3836):
            assert TM.fragment_sizes(size, "stream", mtu) == fragment_plan(size, mtu, "f.bin")
    assert TM.air("stream", 3836) == pytest.approx(0.080 + 240 * 0.040)
    from m17link.bearer import packet_air_time
    assert TM.air("packet", 800) == pytest.approx(packet_air_time(800))


@pytest.mark.parametrize("bearer,mtu", [("stream", 3836), ("stream", 1024), ("packet", 822)])
@pytest.mark.parametrize("p", [0.0, 1e-3, 5e-3])
def test_closed_form_agrees_with_the_monte_carlo(bearer, mtu, p):
    mc = AT.monte_carlo(25600, bearer, mtu, AT.Channel(loss=p), runs=150, max_retries=60)
    an = TM.expected_time(25600, bearer, mtu, p)
    assert mc["success"] == 1.0
    assert mc["mean_s"] == pytest.approx(an, rel=0.06)


def test_clean_channel_time_is_the_sum_of_air_and_overhead():
    sizes = TM.fragment_sizes(10000, "packet", 822)
    want = sum(0.15 + TM.air("packet", s) for s in sizes) + 0.15 + TM.air("packet", TM.ACK_BYTES)
    assert TM.expected_time(10000, "packet", 822, 0.0) == pytest.approx(want)


def test_policy_shrinks_fragments_as_loss_grows():
    clean = TM.choose(102400, 0.0, bearers=("stream",))
    lossy = TM.choose(102400, 0.01, bearers=("stream",))
    assert clean["mtu"] == 3836 and lossy["mtu"] <= 512
    assert TM.expected_time(102400, "stream", 3836, 0.01) > 5 * lossy["expected_s"]


def test_overhead_decides_packet_vs_stream():
    # Packets carry 25 B per frame, the stream 16 B; streams win only by needing fewer transmissions
    assert TM.choose(102400, 0.0, overhead_s=0.15)["bearer"] == "packet"
    assert TM.choose(102400, 0.0, overhead_s=2.0)["bearer"] == "stream"
    x = AT.overhead_crossover(102400, 0.0)
    assert 0.5 < x < 1.2
    assert AT.overhead_crossover(102400, 1e-3) > x                   # loss favours small packets


def test_burst_loss_hurts_long_fragments_less_than_independent_loss_at_the_same_mean():
    iid = AT.Channel(loss=0.01)
    burst = AT.Channel(loss=0.0, p_gb=0.02 * 0.04 / 0.98, p_bg=0.04, loss_bad=0.5)
    assert burst.mean_loss == pytest.approx(0.01, rel=0.01)
    a = AT.monte_carlo(25600, "stream", 3836, iid, runs=60, max_retries=30)
    b = AT.monte_carlo(25600, "stream", 3836, burst, runs=60, max_retries=30)
    assert b["success"] > a["success"] or b["mean_s"] < a["mean_s"]


def test_loss_estimator_converges():
    e = TM.LossEstimator(prior_loss=0.001, prior_weight=20)
    q = (1 - 0.005) ** 65
    for _ in range(40):
        e.update(100, round(100 * (1 - q)), 65)
    assert e.frame_loss == pytest.approx(0.005, rel=0.15)
    assert math.isfinite(TM.choose(4096, e.frame_loss)["expected_s"])


def test_report_runs_quickly():
    t0 = time.monotonic()
    md, data = AT.report(sizes=(4096,), runs=20)
    assert "crossover" in md and data["overhead_crossover"] and time.monotonic() - t0 < 60


def test_apl_fragment_mtu_is_respected_end_to_end():
    medium, ra, rb = S.pair("N0AAA", "N0BBB")
    ra.armed = rb.armed = True
    ca, cb = KissClient(S.PeerTransport(ra)).start(), KissClient(S.PeerTransport(rb)).start()
    la, lb = DataOnly(ca, "N0AAA").open(), DataOnly(cb, "N0BBB").open()
    ea = A.Endpoint(la, "N0AAA", ack_timeout=8.0, fragment_mtu=512)
    eb = A.Endpoint(lb, "N0BBB")
    try:
        data = bytes(range(256)) * 6
        m = ea.send("N0BBB", data, kind=A.KIND_FILE, name="x.bin")
        assert m.count == len(fragment_plan(len(data), 512, "x.bin")) == 4
        assert m.wait(40) and m.state == A.MsgState.DELIVERED
        assert eb.receive(1).data == data
    finally:
        for x in (ea, eb, la, lb, ca, cb):
            x.close()
    with pytest.raises(Exception, match="too small"):
        A.Endpoint(la, "N0AAA", fragment_mtu=64)
