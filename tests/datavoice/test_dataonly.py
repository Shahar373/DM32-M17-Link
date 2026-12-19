import time

import pytest

from m17link import apl as A
from m17link import bearer as B
from m17link_dv import cnode
from m17link_dv.dataonly import appmsg, reliability as R, router as RT, standalone as S, throughput as T


# ---- router ----------------------------------------------------------------------------------------------------------
def test_short_text_and_reports_stay_on_packets_not_data_only():
    r = RT.route(RT.Kind.SHORT_TEXT, 20)
    assert r.channel == RT.Channel.M17_PACKET and "SMS" in r.wire
    for k in (RT.Kind.POSITION, RT.Kind.BATTERY, RT.Kind.STATUS, RT.Kind.TELEMETRY):
        assert RT.route(k, 16).channel == RT.Channel.M17_PACKET
    assert RT.route(RT.Kind.POSITION, 16, voice_active=True).channel == RT.Channel.M17_VOICE_DATA


def test_confirmed_short_text_uses_vd_ackreq_and_extended_text_one_packet():
    assert "ACKREQ" in RT.route(RT.Kind.SHORT_TEXT, 30, confirm=True).wire
    r = RT.route(RT.Kind.EXT_TEXT, 600, confirm=True)
    assert r.channel == RT.Channel.M17_PACKET and r.fragments == 1


def test_voice_never_a_data_transfer():
    for k in (RT.Kind.LIVE_VOICE, RT.Kind.VOICE_MESSAGE):
        r = RT.route(k, 50000)
        assert r.channel == RT.Channel.M17_VOICE and not r.confirmed


def test_large_payload_uses_model_and_can_force_data_only():
    r = RT.route(RT.Kind.SMALL_DATA, 3000, confirm=True)
    assert r.fragments > 1 and r.channel == RT.Channel.M17_PACKET
    f = RT.route(RT.Kind.SMALL_DATA, 3000, confirm=True, prefer_stream=True)
    assert f.channel == RT.Channel.M17_DATA_ONLY


def test_crossover_table_is_consistent_with_model():
    rows = RT.crossover_table(sizes=(400, 3836), losses=(0.0, 0.05))
    assert all(r["best"] == "packet" for r in rows)            # documented finding: packets win from 400 B up
    assert all(r["packet_s"] <= r["stream_s"] for r in rows)


# ---- envelope --------------------------------------------------------------------------------------------------------
def test_envelope_round_trips():
    assert appmsg.decode(appmsg.encode(1, "שלום עולם")).value == "שלום עולם"
    assert appmsg.decode(appmsg.encode(2, (32.0853, 34.7818, 25))).value[:3] == pytest.approx((32.0853, 34.7818, 25))
    assert appmsg.decode(appmsg.encode(3, [(1, -5), (2, 70000)])).value == [(1, -5), (2, 70000)]
    assert appmsg.decode(appmsg.encode(4, (1, "available"))).value == (1, "available")
    assert appmsg.decode(appmsg.encode(5, (3900, 80, 0))).value == (3900, 80, 0)


@pytest.mark.parametrize("p,reason", [
    (b"", "not_an_app_message"), (b"\xA1", "not_an_app_message"), (b"\x00\x01abc", "not_an_app_message"),
    (b"\xA1\x63xyz", "unknown_app"), (b"\xA1\x01\xff\xfe", "text_utf8"), (b"\xA1\x02" + bytes(5), "position_length"),
    (b"\xA1\x03" + bytes(7), "telemetry_length"), (b"\xA1\x05" + bytes(3), "battery_length"),
    (b"\xA1\x01" + b"a" * 801, "text_length"), (b"\xA1\x02" + b"\x7f" * 11, "position_range"),
])
def test_envelope_rejects_safely(p, reason):
    with pytest.raises(appmsg.Rejected) as e:
        appmsg.decode(p)
    assert e.value.reason == reason


def test_envelope_fuzz_never_raises_anything_else():
    import random
    r = random.Random(1)
    for _ in range(5000):
        p = bytes(r.getrandbits(8) for _ in range(r.randrange(0, 40)))
        if p and r.random() < .8:
            p = b"\xA1" + p[1:]
        try:
            appmsg.decode(p)
        except appmsg.Rejected:
            pass


# ---- operator screen -------------------------------------------------------------------------------------------------
def test_screen_routes_rejects_and_cancels():
    s = S.TransferScreen(max_incoming_bytes=100, lang="he")
    assert s.on_incoming(b"hi", 1, "X")[0] == "messenger"
    assert s.on_incoming(appmsg.encode(2, (1.0, 2.0, 3)), 2, "X")[0] == "position"
    t, msg = s.on_incoming(b"\xA1\x63junk", 2, "X")
    assert t is None and msg == S.REJECT_TEXT["he"]["unknown_app"]
    assert s.on_incoming(bytes(500), 2, "X")[0] is None and s.rejected["too_large"] == 1
    assert s.on_incoming(b"abc", 3, "X")[0] is None                  # a file: not offered on the handheld
    assert s.start_out("r1", "4Z1ABC", "pos", 4)
    assert not s.start_out("r2", "4Z1ABC", "pos", 4) and s.rejected["busy"] == 1
    s.update_out(R.State.SENDING, 2)
    assert "50%" in s.status_lines()[0]
    assert s.cancel() and s.out.state == R.State.CANCELLED and not s.cancel()
    assert s.start_out("r3", "4Z1ABC", "x", 1)                        # free again after a final state
    assert len(s.history) == 1


# ---- reliability contract ----------------------------------------------------------------------------------------------
def test_apl_reliability_adapter_delivers_cancels_and_reports_states():
    x, y = B.SimBearer.pair("N0CALL", "AB1CD", B.SimChannel(), mtu=200)
    x.open(), y.open()
    ea, eb = A.Endpoint(x, "N0CALL", seed=1, ack_timeout=0.3), A.Endpoint(y, "AB1CD", seed=2, ack_timeout=0.3)
    try:
        port = R.AplReliability(ea)
        ref = port.send("AB1CD", appmsg.encode(1, "hello"), kind=2, confirmed=True)
        for _ in range(100):
            if port.state(ref) in R.FINAL:
                break
            time.sleep(0.05)
        assert port.state(ref) == R.State.DELIVERED and port.progress(ref) == 1.0
        assert appmsg.decode(eb.receive(1).data).value == "hello"
        assert port.cancel(ref) is False                              # already final
    finally:
        ea.close(), eb.close(), x.close(), y.close()


def test_voice_never_claims_playback():
    assert R.voice_levels_reached({"received": 1}) == R.Delivery.GATEWAY_RECEIVED
    assert R.voice_levels_reached({"received": 1, "submitted": 1}) == R.Delivery.SUBMITTED_TO_RADIO
    assert R.voice_levels_reached({"received": 1, "submitted": 1, "transmitted": 1}) == R.Delivery.TRANSMITTED
    assert R.voice_levels_reached({}) is None
    assert R.voice_levels_reached({"played": 1}) is None


# ---- simulated throughput ---------------------------------------------------------------------------------------------
def test_c_layer_matches_model_when_lossless():
    for size, b, mtu in ((20, "packet", 512), (400, "packet", 512), (1000, "packet", 822), (400, "stream", 512)):
        r = T.measure(size, b, mtu, 0.0, runs=3)
        assert r["delivered_pct"] == 100.0
        assert r["mean_s"] == pytest.approx(r["model_expected_s"], rel=0.05), r


def test_lossy_runs_always_deliver_intact():
    r = T.measure(1000, "packet", 256, 0.05, runs=25)
    assert r["delivered_pct"] == 100.0 and r["goodput_bps"] > 0
