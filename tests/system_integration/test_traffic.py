"""Several stations, concurrent GPS + voice + text, delayed and lost acknowledgements, Gateway restart, consecutive
bidirectional voice, long-running mixed traffic with memory/queue stability. REAL: firmware messenger per station (host shim),
Gateway, modem path. DOUBLES as in world.py/fleet.py (scripted radios, simulator backend + spy, synthetic channel, virtual
firmware clock, D7 ack glue). SIMULATION / SYNTHETIC. The soak length is SI_SOAK_S (default 40 s wall)."""
import asyncio
import gc
import os
import resource
import time

import numpy as np
import pytest

from m17link_si import world
from m17link_si.fleet import CALLS, Fleet
from m17link_si.world import GW_CALL, addr

import test_voice_chain as tv

pytestmark = pytest.mark.usefixtures("need_fw")


async def until(pred, timeout=15.0, step=0.05):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        if pred():
            return True
        await asyncio.sleep(step)
    return pred()


def st(f, mid):
    return f.gw.messages.get(mid)


def copies(f, call):
    return len([x for x in f.gw_tx if x.kind == "text" and x.dst == call and x.vd_id is not None])


def settled(f, mid):
    return lambda: st(f, mid)["state"] == "ACKNOWLEDGED" or st(f, mid)["evidence"].get("delivery") == "receipt_missing"


# ---- multiple stations ---------------------------------------------------------------------------------------------------
async def test_four_stations_text_both_ways_no_cross_delivery(tmp_path):
    f = Fleet(tmp_path)
    await f.start()
    try:
        ids = {c: f.gw.messages.create(c, "to " + c, origin="web")["id"] for c in f.calls}
        for c, n in f.nodes.items():
            n.set_now(f.vnow())
            n.send_text(addr(GW_CALL), "from " + c)
        assert await until(lambda: all(st(f, i)["state"] == "ACKNOWLEDGED" for i in ids.values())
                           and all(n.last_sent()["state"] == "DELIVERED" for n in f.nodes.values()), 30)
        for c, n in f.nodes.items():
            assert [t for t, _ in n.inbox()] == ["to " + c]                       # only its own text, once
            assert n.last_sent()["tries"] == 1 and copies(f, c) == 1
        got = {(m["station_id"], m["text"]) for m in f.gw.messages.list(direction="in")}
        assert got == {(c, "from " + c) for c in f.calls}
    finally:
        await f.stop()


async def test_station_to_station_reliable_text_without_the_gateway(tmp_path):
    f = Fleet(tmp_path, calls=CALLS[:2])
    await f.start()
    try:
        a, b = f.nodes[CALLS[0]], f.nodes[CALLS[1]]
        a.set_now(f.vnow())
        a.send_text(addr(CALLS[1]), "peer to peer")
        assert await until(lambda: a.last_sent()["state"] == "DELIVERED", 20)
        assert [t for t, _ in b.inbox()] == ["peer to peer"] and a.last_sent()["tries"] == 1
    finally:
        await f.stop()


def test_radio_with_an_attached_gateway_host_does_not_acknowledge_PR45():
    """Firmware half of 'one acknowledger per message' (PR #45, RELIABLE_MESSAGING 8.4): the radio shows the text but leaves the
    receipt to the Gateway. The host half (declared role over KISS) is firmware/Gateway code outside this suite."""
    from m17link import vdata
    from m17link_si import fw
    a, b = fw.Node(0xA1, reliable=True), fw.Node(0xB2, reliable=True)
    if not b.set_host_owner(True):
        pytest.skip("this firmware tree predates the host-owned receipt (PR #45)")
    a.set_now(1000)
    a.send_text(0xB2, "via a gateway radio")
    dst, typ, data, tok = a.pop_tx()
    a.tx_result(tok, True)
    b.set_now(1000)
    assert b.rx_packet(0xA1, dst, data)
    for t in range(1000, 5000, 100):
        b.set_now(t)
        b.poll()
    assert b.pop_tx() is None and b.counter("acks_tx") == 0 and b.counter("ack_host_owned") == 1
    assert [t for t, _ in b.inbox()] == ["via a gateway radio"]
    b.set_host_owner(False)                                                            # host gone: the radio acknowledges again
    b.set_now(9000)
    b.rx_packet(0xA1, dst, data)                                                      # a repeat of the same text
    sent_ack = None
    for t in range(9000, 12000, 100):
        b.set_now(t)
        b.poll()
        sent_ack = sent_ack or b.pop_tx()
    assert sent_ack is not None and len(b.inbox()) == 1                                # acknowledged again, shown once
    a.close(); b.close()


def test_firmware_tables_wrap_without_losing_the_latest_delivery():
    """60 acknowledged messages through one pair: the sent table (8) and inbox (12) wrap, the newest message is still tracked to
    DELIVERED, nothing is shown twice, and the receiver's duplicate memory (16 entries) does not suppress NEW texts."""
    from m17link_si import fw
    a, b = fw.Node(0xA1, reliable=True), fw.Node(0xB2, reliable=True)
    t = 1000
    for i in range(60):
        a.set_now(t)
        assert a.send_text(0xB2, f"msg {i}") != 0
        for _ in range(60):
            t += 100
            a.set_now(t); b.set_now(t); a.poll(); b.poll()
            while (p := a.pop_tx()) is not None:
                a.tx_result(p[3], True); b.rx_packet(0xA1, p[0], p[2])
            while (p := b.pop_tx()) is not None:
                b.tx_result(p[3], True); a.rx_packet(0xB2, p[0], p[2])
            if a.last_sent()["state"] == "DELIVERED":
                break
        assert a.last_sent()["state"] == "DELIVERED" and a.last_sent()["tries"] == 1, i
    assert len(a.sent()) <= 8 and len(b.inbox()) <= 12
    assert {x for x, _ in b.inbox()} == {f"msg {i}" for i in range(48, 60)}                 # the newest 12, each once
    assert b.counter("rx_dup") == 0
    a.close(); b.close()


# ---- delayed and lost acknowledgements ------------------------------------------------------------------------------------
async def test_gateway_text_ack_delayed_into_the_second_window(tmp_path):
    f = Fleet(tmp_path)
    f.delay_node_ack_s = 1.3                       # the ack reaches the Gateway after its first repeat (window 0.35 s + 1.0 s backoff)
    await f.start()
    try:
        c = CALLS[0]
        m = f.gw.messages.create(c, "slow ack", origin="web")
        assert await until(lambda: st(f, m["id"])["state"] == "ACKNOWLEDGED", 30)
        assert 2 <= copies(f, c) <= 3 and [t for t, _ in f.nodes[c].inbox()] == ["slow ack"]    # repeats were suppressed on the handheld
        assert st(f, m["id"])["evidence"]["ack_after_transmissions"] <= 3
        await asyncio.sleep(1.5)
        assert copies(f, c) <= 3
    finally:
        await f.stop()


async def test_gateway_text_ack_arrives_after_every_window_is_spent(tmp_path):
    """The ack comes after the third window: the record says receipt_missing first, and a LATER verified ack still promotes it to
    ACKNOWLEDGED (TRANSMITTED -> ACKNOWLEDGED is a legal edge); it is never promoted by anything else."""
    f = Fleet(tmp_path)
    f.delay_node_ack_s = 5.0
    await f.start()
    try:
        c = CALLS[1]
        m = f.gw.messages.create(c, "very slow ack", origin="web")
        assert await until(settled(f, m["id"]), 30)
        assert st(f, m["id"])["state"] == "TRANSMITTED" and st(f, m["id"])["evidence"]["delivery"] == "receipt_missing"
        assert copies(f, c) == 3
        assert await until(lambda: st(f, m["id"])["state"] == "ACKNOWLEDGED", 20)
        assert copies(f, c) == 3 and [t for t, _ in f.nodes[c].inbox()] == ["very slow ack"]
    finally:
        await f.stop()


async def test_station_text_gateway_ack_delayed_past_the_firmware_window(tmp_path):
    f = Fleet(tmp_path)
    f.delay_gw_ack_s = 2.0                          # = 8 s of firmware time: later than the 6 s first window
    await f.start()
    try:
        n = f.nodes[CALLS[0]]
        n.set_now(f.vnow())
        n.send_text(addr(GW_CALL), "gateway is slow")
        assert await until(lambda: n.last_sent()["state"] == "DELIVERED", 60)
        assert n.last_sent()["tries"] <= 3
        await asyncio.sleep(1.0)
        assert [m["text"] for m in f.gw.messages.list(direction="in")] == ["gateway is slow"]   # shown once whatever the repeats
    finally:
        await f.stop()


# ---- Gateway restart during pending delivery -----------------------------------------------------------------------------
async def test_gateway_restart_with_a_delivery_pending(tmp_path):
    """Contract (Gateway RELIABLE_GATEWAY_SIDE.md 7): a restart never repeats. A text that was awaiting its receipt survives as
    TRANSMITTED with `delivery = receipt_unknown`: no retry (so no 4th-copy risk, no duplicate), no claim of delivery, the wire
    id and text intact; a verified ack that arrives afterwards still promotes it."""
    from m17link_vgw.radio.base import RxFrame
    f = Fleet(tmp_path)
    await f.start()
    try:
        c = CALLS[2]
        f.air.drop_next = ["ack"]
        m = f.gw.messages.create(c, "restart me", origin="web")
        assert await until(lambda: copies(f, c) >= 1, 10)
        await asyncio.sleep(0.1)
        mid, wire = m["id"], [x for x in f.gw_tx if x.kind == "text"][0].vd_id
        assert st(f, mid)["evidence"]["reliable"]["awaiting"] is True
        await f.restart_gateway()
        row = st(f, mid)
        assert row["text"] == "restart me" and row["state"] == "TRANSMITTED"
        assert row["evidence"]["delivery"] == "receipt_unknown" and row["evidence"]["reliable"]["wire_id"] == wire
        await asyncio.sleep(3.0)                                                     # well past every window: nothing is repeated
        assert copies(f, c) == 1 and st(f, mid)["state"] == "TRANSMITTED"
        assert [t for t, _ in f.nodes[c].inbox()] == ["restart me"]
        await f.gw._dispatch(RxFrame("ack", c, GW_CALL, ack_for=wire, ack_result=0, vd_id=wire, simulated=True))
        assert st(f, mid)["state"] == "ACKNOWLEDGED"                                 # a verified late ack still promotes it
        assert copies(f, c) == 1
    finally:
        await f.stop()


# ---- consecutive bidirectional voice --------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", [3200, 1600])
def test_eight_consecutive_bidirectional_calls(codec2, need_ffmpeg, tmp_path, mode):
    """gateway -> handheld, handheld -> gateway, alternating, back to back with realistic noisy turnaround gaps. Every call is a
    separate stream with exact bytes; the Gateway records stay one RECEIVED per inbound call."""
    from m17link_vgw.config import load
    from m17link_vgw.core.gateway import Gateway
    cfg = load(None, {"gateway": {"data_dir": str(tmp_path), "callsign": GW_CALL}, "radio": {"min_tx_gap_s": 0.1},
                      "simulation": {"time_scale": 100.0}, "telegram": {"enabled": False},
                      "voice": {"engine": "dv", "codec_mode": mode}})
    g = Gateway(cfg)
    g.backend.auto_traffic = False
    try:
        if mode == 1600 and len(tv.stored(g, g.voice.create("4X1ABC", tv.wav(0.6, 9), origin="telegram"))) != 8 * 15:
            pytest.xfail("G-1 open in this Gateway tree")
        seq, expect_in, expect_out = [], [], []
        for i in range(8):
            if i % 2 == 0:                                   # Gateway -> handheld (heard by the handheld's receiver)
                fr = tv.stored(g, g.voice.create("4X1ABC", tv.wav(1.0, 20 + i), origin="telegram"))
                seq.append(tv.air(fr, mode, GW_CALL, "4X1ABC"))
                expect_out.append(fr)
            else:                                            # handheld -> Gateway
                codec, _ = tv.ptt_frames(1.0, mode, seed=i)
                seq.append(tv.air(codec, mode, "4X1ABC", GW_CALL))
                expect_in.append(codec)
            seq.append(tv.noisy_gap(0.4, seed=i))
        heard, _ = tv.hear(np.concatenate(seq), tv.imp())
        assert [h.voice_frames for h in heard] == [x for pair in zip(expect_out, expect_in) for x in pair]
        inbound = [h for h in heard if h.voice_frames in expect_in]
        recs = [g.voice.inbound(h) for h in inbound]
        assert [r["state"] for r in recs] == ["RECEIVED"] * 4
        assert all(r["duration_s"] == pytest.approx(1.0, abs=0.15) for r in recs)
    finally:
        if not g.running:
            g.db.close()


# ---- concurrent GPS + voice + text from several stations ------------------------------------------------------------------
async def test_concurrent_gps_voice_text_from_all_stations(tmp_path, codec2, need_ffmpeg):
    from m17link_vgw.radio.base import RxFrame
    f = Fleet(tmp_path)
    await f.start()
    from m17link_si.world import keep_positions
    keep_positions(f.gw)
    try:
        ids = {c: f.gw.messages.create(c, "mixed " + c, origin="web")["id"] for c in f.calls}
        for c, n in f.nodes.items():
            n.set_now(f.vnow())
            n.send_text(addr(GW_CALL), "mixed from " + c)
        calls = []
        for k, c in enumerate(f.calls[:2]):
            codec, nf = tv.ptt_frames(1.0, 3200, seed=k + 1)
            heard, _ = tv.hear(tv.air(codec, 3200, c, GW_CALL), tv.imp(), seed=k + 1)
            calls.append((heard[0], codec))
        now = time.time()
        for i in range(8):
            for k, c in enumerate(f.calls):
                await f.gw._dispatch(RxFrame("location", c, location={"lat": 31.9 + k * 1e-3 + i * 1e-5, "lon": 35.0, "fix_valid": True,
                                                                      "fix_time": now + i, "protocol": "test"},
                                             rx_time=now + i, simulated=True, raw_id=f"gps{k}-{i}"))
            await asyncio.sleep(0.05)
        recs = [f.gw.voice.inbound(h) for h, _ in calls]
        assert [r["state"] for r in recs] == ["RECEIVED", "RECEIVED"] and all(h.voice_frames == c for h, c in calls)
        assert await until(lambda: all(st(f, i)["state"] == "ACKNOWLEDGED" for i in ids.values())
                           and all(n.last_sent()["state"] == "DELIVERED" for n in f.nodes.values()), 30)
        for c in f.calls:
            assert f.gw.db.one("SELECT COUNT(*) AS n FROM positions WHERE station_id=?", (c,))["n"] >= 1
            assert copies(f, c) == 1 and f.nodes[c].last_sent()["tries"] == 1
    finally:
        await f.stop()


async def test_hourly_tx_budget_holds_messages_queued_and_never_drops_them(tmp_path):
    """The Gateway's safety gate (radio.max_tx_per_hour): when the budget is spent, further messages stay QUEUED with a stated
    reason; none is transmitted past the cap, none is lost or marked delivered."""
    f = Fleet(tmp_path, radio={"max_tx_per_hour": 10})
    await f.start()
    try:
        ids = [f.gw.messages.create(CALLS[k % 4], f"budget {k}", origin="web")["id"] for k in range(25)]
        await asyncio.sleep(12)
        states = [st(f, i)["state"] for i in ids]
        sent_now = f.gw_tx_total
        assert sent_now <= 10                                                      # never past the cap (acks count too)
        assert states.count("QUEUED") >= 10 and "FAILED" not in states and "EXPIRED" not in states
        waiting = [st(f, i) for i, s in zip(ids, states) if s == "QUEUED"]
        assert "budget" in f.gw.messages.wait_reason and any("budget" in (w["error"] or "") for w in waiting)   # the reason is stated
        await asyncio.sleep(2)
        assert f.gw_tx_total == sent_now                                           # and it stays that way
    finally:
        await f.stop()


# ---- long-running mixed traffic, memory growth and queue stability --------------------------------------------------------
def _rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


async def test_mixed_traffic_soak_memory_and_queues_stay_bounded(tmp_path):
    """Texts both ways from 4 stations every ~2 s, GPS every second, with ~10 % of acks lost, for SI_SOAK_S seconds of wall time
    (x4 virtual firmware time). Checks: no growth of the process beyond a margin once warmed up, the Gateway's QUEUED backlog and
    the firmware's fixed tables stay bounded, every message is either acknowledged or honestly 'receipt_missing', never more than
    three copies of one wire id, no duplicate shown, and the firmware keeps working after its tables wrapped."""
    import random
    from m17link_vgw.radio.base import RxFrame
    soak = float(os.environ.get("SI_SOAK_S", "40"))
    rnd = random.Random(7)
    # time is compressed (one soak second is many real ones): lift the hourly TX budget so the soak measures stability, not the
    # budget; the budget itself is tested below
    f = Fleet(tmp_path, radio={"max_tx_per_hour": 3600, "max_airtime_s_per_hour": 3600})
    await f.start()
    try:
        t0, n_out, n_in, q_max, sent_max, gps = time.monotonic(), 0, 0, 0, 0, 0
        warm_rss = None
        mids = []
        while time.monotonic() - t0 < soak:
            tick = time.monotonic() - t0
            c = f.calls[(n_out + n_in) % len(f.calls)]
            if rnd.random() < 0.1:
                f.air.drop_next = ["ack"]
            if int(tick * 0.5) > n_out:
                mids.append((c, f.gw.messages.create(c, f"out {n_out}", origin="web")["id"]))
                n_out += 1
            if int(tick * 0.5) > n_in:
                n = f.nodes[c]
                n.set_now(f.vnow())
                n.send_text(addr(GW_CALL), f"in {n_in}")
                n_in += 1
            await f.gw._dispatch(RxFrame("location", c, location={"lat": 31.9, "lon": 35.0 + gps * 1e-6, "fix_valid": True,
                                                                  "fix_time": time.time(), "protocol": "test"},
                                         rx_time=time.time(), simulated=True, raw_id=f"gps{gps}"))
            gps += 1
            q_max = max(q_max, f.gw.db.one("SELECT COUNT(*) AS n FROM messages WHERE state IN ('QUEUED','TRANSMITTING')")["n"])
            sent_max = max(sent_max, max(len(n.sent()) for n in f.nodes.values()))
            if warm_rss is None and tick > soak * 0.3:
                gc.collect()
                warm_rss = _rss_mb()
            await asyncio.sleep(1.0)
        await asyncio.sleep(12)
        gc.collect()
        end_rss = _rss_mb()
        states = [st(f, m)["state"] for _, m in mids]
        ok = sum(1 for s in states if s == "ACKNOWLEDGED")
        missed = sum(1 for _, m in mids if st(f, m)["evidence"].get("delivery") == "receipt_missing")
        import collections
        diag = f"states={dict(collections.Counter(states))} wait_reason={f.gw.messages.wait_reason!r}"
        assert ok + missed >= len(mids) - 1, diag                                   # at most the very last one still in flight
        assert ok >= 0.8 * len(mids), diag
        per_wire = {}
        for x in f.gw_tx:
            if x.kind == "text" and x.vd_id is not None:
                per_wire.setdefault((x.dst, x.vd_id), 0)
                per_wire[(x.dst, x.vd_id)] += 1
        assert max(per_wire.values()) <= 3
        ins = [m["text"] for m in f.gw.messages.list(direction="in", limit=100000)] if "limit" in f.gw.messages.list.__code__.co_varnames else \
              [m["text"] for m in f.gw.messages.list(direction="in")]
        assert len(ins) == len(set(ins)) <= n_in                                    # nothing shown twice
        assert q_max <= 6                                                           # the Gateway backlog never builds up
        assert sent_max <= 8 and all(len(n.inbox()) <= 12 for n in f.nodes.values())   # M17L_MSGR_SENT / _INBOX: fixed rings
        for n in f.nodes.values():                                                  # still alive after wrapping its tables
            n.set_now(f.vnow())
            assert n.send_text(addr(GW_CALL), "after the soak") != 0
        growth = end_rss - (warm_rss or end_rss)
        assert growth < 40.0, f"RSS grew {growth:.1f} MB between warm-up and the end (max RSS {end_rss:.0f} MB)"
        print(f"SOAK out={n_out} in={n_in} gps={gps} acked={ok}/{len(mids)} receipt_missing={missed} q_max={q_max} "
              f"sent_max={sent_max} rss_warm={warm_rss:.0f}MB rss_end={end_rss:.0f}MB")
    finally:
        await f.stop()
